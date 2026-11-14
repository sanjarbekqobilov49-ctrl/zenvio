import json
import logging
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

import requests
from django.conf import settings
from django.utils import timezone

from apps.billing.services import can_use_ai, warn_if_near_ai_limit
from apps.core.services import audit_log, notify_once
from apps.usage.models import UsageRecord

logger = logging.getLogger("zenvio")

GREETINGS = ("salom", "assalom", "assalomu", "privet", "hello", "hi", "здравств", "привет")
PRICE_WORDS = ("narx", "narxi", "qancha", "necha pul", "nechpul", "price", "cost", "сколько", "цена")
AVAILABILITY_WORDS = ("bor mi", "bormi", "mavjud", "mavjudmi", "available", "есть", "наличие")
ORDER_WORDS = (
    "buyurtma",
    "zakaz",
    "sotib ol",
    "olmoqchiman",
    "buy",
    "order",
    "заказ",
    "оформить",
    "купить",
)
HANDOFF_MESSAGE = (
    "Bu savolga aniq javob berish uchun ma'lumotni tekshirishim kerak. "
    "Mutaxassisimiz tez orada siz bilan bog'lanadi."
)
WORD_SUFFIXES = (
    "laridan",
    "lariga",
    "larida",
    "larning",
    "larini",
    "lari",
    "lar",
    "ning",
    "niki",
    "imiz",
    "ingiz",
    "dan",
    "tan",
    "ga",
    "ka",
    "da",
    "ta",
    "ni",
    "si",
    "mi",
    "chi",
    "ku",
    "i",
)


@dataclass
class AIResult:
    text: str
    confidence: float = 0.0
    handoff: bool = False
    reason: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    cost: Decimal = Decimal("0")
    provider: str = "mock"
    simulated: bool = False


def normalize(text):
    return re.sub(r"\s+", " ", (text or "").lower()).strip()


def stem(word):
    for suffix in WORD_SUFFIXES:
        if len(word) - len(suffix) >= 3 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


def words(text):
    return {stem(w) for w in re.findall(r"[\w'’-]+", normalize(text)) if len(w) > 2}


def relevance_score(query, target):
    q = words(query)
    t = words(target)
    if not q or not t:
        return 0
    score = len(q & t)
    target_stems = " ".join(t)
    score += sum(0.5 for word in q - t if word and word in target_stems)
    return score


def estimate_tokens(text):
    """Juda qo'pol, lekin limitlarni oldindan tekshirish uchun yetarli baho."""
    return max(1, int(len(text or "") / 4))


def model_pricing(model):
    pricing = settings.AI_MODEL_PRICING or {}
    entry = pricing.get(model) or pricing.get(settings.AI_MODEL) or pricing.get("default") or {}
    try:
        return Decimal(str(entry.get("input", "0"))), Decimal(str(entry.get("output", "0")))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal("0"), Decimal("0")


def estimate_cost(model, tokens_in, tokens_out):
    if not model or str(model).startswith("mock"):
        return Decimal("0.00")
    input_price, output_price = model_pricing(model)
    unit = Decimal(settings.AI_PRICE_UNIT or 1_000_000)
    usd = (Decimal(tokens_in) / unit) * input_price + (
        Decimal(tokens_out) / unit
    ) * output_price
    if settings.AI_PRICING_CURRENCY.upper() == settings.AI_COST_CURRENCY.upper():
        return usd.quantize(Decimal("0.01"))
    if (
        settings.AI_PRICING_CURRENCY.upper() == "USD"
        and settings.AI_COST_CURRENCY.upper() == "UZS"
    ):
        return (usd * settings.USD_TO_UZS).quantize(Decimal("0.01"))
    return usd.quantize(Decimal("0.01"))


def business_context(workspace, ai_settings=None):
    parts = [f"Biznes nomi: {workspace.name}"]
    if workspace.activity_type:
        parts.append(f"Faoliyat turi: {workspace.activity_type}")
    description = workspace.description or (
        getattr(ai_settings, "business_info", "") if ai_settings else ""
    )
    if description:
        parts.append(f"Biznes tavsifi: {description}")
    if ai_settings and ai_settings.business_info and ai_settings.business_info != description:
        parts.append(f"Qo'shimcha biznes ma'lumotlari: {ai_settings.business_info}")
    if workspace.working_hours:
        parts.append(f"Ish vaqti: {workspace.working_hours}")
    if workspace.address:
        parts.append(f"Manzil: {workspace.address}")
    if workspace.phone:
        parts.append(f"Telefon: {workspace.phone}")
    if workspace.email:
        parts.append(f"Email: {workspace.email}")
    parts.append(f"Vaqt zonasi: {workspace.timezone}")
    return "\n".join(parts)


def gather_context(workspace, query):
    from apps.catalog.models import Product
    from apps.knowledge.models import KnowledgeDocument

    active_docs = list(
        KnowledgeDocument.objects.filter(workspace=workspace, is_active=True).only(
            "id",
            "kind",
            "title",
            "question",
            "answer",
            "content",
        )
    )
    docs = []
    for doc in active_docs:
        score = relevance_score(query, doc.search_text)
        if score:
            docs.append((score, doc))
    docs.sort(key=lambda item: item[0], reverse=True)
    selected_docs = [doc for _, doc in docs[:5]]
    always_kinds = (
        KnowledgeDocument.Kind.BUSINESS,
        KnowledgeDocument.Kind.POLICY,
        KnowledgeDocument.Kind.FAQ,
    )
    for doc in active_docs:
        if len(selected_docs) >= 5:
            break
        if doc.kind in always_kinds and doc not in selected_docs:
            selected_docs.append(doc)

    products = []
    for product in Product.objects.filter(workspace=workspace):
        text = " ".join(
            filter(None, [product.name, product.category, product.description, product.sku])
        )
        score = relevance_score(query, text)
        if score:
            products.append((score, product))
    products.sort(key=lambda item: item[0], reverse=True)
    return selected_docs, [p for _, p in products[:5]]


def _wants_order(text):
    normalized = normalize(text)
    return any(word in normalized for word in ORDER_WORDS)


def _best_product(products, query):
    if not products:
        return None
    q = words(query)
    for product in products:
        name_words = words(product.name)
        if name_words and (name_words & q or normalize(product.name) in normalize(query)):
            return product
    return products[0] if products else None


class MockProvider:
    name = "mock"

    def generate(self, *, workspace, ai_settings, text, docs, products, history):
        q = normalize(text)
        wants_price = any(word in q for word in PRICE_WORDS)
        wants_availability = any(word in q for word in AVAILABILITY_WORDS)
        product = _best_product(products, text)

        if wants_price and product is not None:
            if product.price is None:
                return AIResult(
                    text=(
                        f"{product.name} uchun aniq narxni tekshirib, sizga xabar beramiz. "
                        "Mutaxassisimiz tez orada bog'lanadi."
                    ),
                    confidence=0.4,
                    handoff=True,
                    reason=f"{product.name} narxi bazada kiritilmagan.",
                    provider=self.name,
                )
            status = "" if product.is_available else " Hozircha mahsulot mavjud emas."
            return AIResult(
                text=f"{product.name} narxi: {product.price_display}.{status}",
                confidence=0.95,
                provider=self.name,
            )

        if wants_availability and product is not None:
            if product.is_available:
                answer = f"Ha, {product.name} hozir mavjud."
                if product.price is not None:
                    answer += f" Narxi: {product.price_display}."
            else:
                answer = f"Afsuski, {product.name} hozircha mavjud emas."
            return AIResult(text=answer, confidence=0.9, provider=self.name)

        if product is not None and product.description:
            answer = f"{product.name}: {product.description}"
            if product.price is not None:
                answer += f" Narxi: {product.price_display}."
            return AIResult(text=answer, confidence=0.8, provider=self.name)

        if docs:
            doc = docs[0]
            answer = doc.answer or doc.content
            if answer:
                return AIResult(text=answer, confidence=0.9, provider=self.name)

        if any(word in q for word in GREETINGS) and len(q) < 60:
            return AIResult(
                text=(
                    f"Assalomu alaykum! Men {ai_settings.assistant_name}, "
                    f"{workspace.name} bo'yicha yordamchiman. Savolingizni yozing."
                ),
                confidence=0.7,
                provider=self.name,
            )

        return AIResult(
            text=HANDOFF_MESSAGE,
            confidence=0.2,
            handoff=True,
            reason="Bilimlar bazasida ishonchli javob topilmadi.",
            provider=self.name,
        )


class OpenAIProvider:
    name = "openai"

    def generate(self, *, workspace, ai_settings, text, docs, products, history):
        if not settings.OPENAI_API_KEY:
            raise RuntimeError("OPENAI_API_KEY sozlanmagan.")

        max_chars = getattr(settings, "AI_DOC_MAX_CHARS", 3000)
        context_blocks = []
        for doc in docs:
            context_blocks.append(
                f"[Bilim] {doc.title}\nSavol: {doc.question}\nJavob: {doc.answer}\n"
                f"{(doc.content or '')[:max_chars]}"
            )
        for product in products:
            price = product.price_display if product.price is not None else "NARX NOMA'LUM"
            context_blocks.append(
                f"[Mahsulot] {product.name} | {price} | "
                f"{'mavjud' if product.is_available else 'mavjud emas'} | "
                f"{(product.description or '')[:1000]}"
            )
        context = "\n\n".join(context_blocks) or "Tegishli ma'lumot topilmadi."
        profile = business_context(workspace, ai_settings)

        system_prompt = (
            f"Siz {workspace.name} biznesining rasmiy AI yordamchisisiz. "
            f"Ismingiz: {ai_settings.assistant_name}. Uslub: {ai_settings.tone}. "
            f"Tillar: {', '.join(ai_settings.languages or ['uz'])}. "
            "Faqat quyidagi tasdiqlangan ma'lumotlarga tayanib javob bering. "
            "Narxni yoki mavjudlikni hech qachon o'zingizdan to'qimang. "
            "Agar ma'lumot bo'lmasa yoki savol noaniq bo'lsa, handoff=true qiling. "
            "Mijozning tilida qisqa va muloyim javob bering. "
            "Faqat JSON qaytaring: {\"answer\": \"...\", \"confidence\": 0.0, \"handoff\": false, \"reason\": \"...\"}. "
            f"Biznes qoidalari: {ai_settings.handoff_instructions or 'standart'}\n\n"
            f"BIZNES PROFILI:\n{profile}\n\n"
            f"MA'LUMOTLAR:\n{context}"
        )
        messages = [{"role": "system", "content": system_prompt}]
        for item in history[-6:]:
            role = "assistant" if item.direction == "out" else "user"
            messages.append({"role": role, "content": item.body[:1000]})
        messages.append({"role": "user", "content": text})

        response = requests.post(
            f"{settings.OPENAI_BASE_URL.rstrip('/')}/chat/completions",
            headers={
                "Authorization": f"Bearer {settings.OPENAI_API_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": ai_settings.model or settings.AI_MODEL,
                "messages": messages,
                "temperature": ai_settings.temperature,
                "max_tokens": ai_settings.max_tokens,
                "response_format": {"type": "json_object"},
            },
            timeout=settings.AI_REQUEST_TIMEOUT,
        )
        if not response.ok:
            raise RuntimeError(f"AI provayder xatosi: HTTP {response.status_code}")

        data = response.json()
        content = data["choices"][0]["message"]["content"]
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError:
            parsed = {"answer": content, "confidence": 0.6, "handoff": False}

        usage = data.get("usage", {})
        tokens_in = int(usage.get("prompt_tokens", 0))
        tokens_out = int(usage.get("completion_tokens", 0))
        model = ai_settings.model or settings.AI_MODEL
        cost = estimate_cost(model, tokens_in, tokens_out)
        return AIResult(
            text=(parsed.get("answer") or "").strip(),
            confidence=float(parsed.get("confidence") or 0.0),
            handoff=bool(parsed.get("handoff")),
            reason=str(parsed.get("reason") or ""),
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cost=cost,
            provider=self.name,
        )


def get_provider(ai_settings):
    provider = (ai_settings.provider or settings.AI_PROVIDER).lower().strip()
    if provider == "openai":
        return OpenAIProvider()
    if provider == "mock":
        if not (settings.DEBUG or settings.AI_TEST_MODE):
            raise RuntimeError(
                "Mock AI provayderi faqat sinov rejimida ishlaydi. "
                "Production uchun haqiqiy AI_PROVIDER sozlang."
            )
        return MockProvider()
    raise RuntimeError(f"Noma'lum AI provayder: {provider}")


def _record_usage(conversation, result):
    workspace = conversation.workspace
    model = (
        conversation.workspace.ai_settings.model
        if hasattr(workspace, "ai_settings")
        else ""
    )
    meta = {
        "simulated": result.simulated,
        "cost_currency": settings.AI_COST_CURRENCY,
        "pricing_currency": settings.AI_PRICING_CURRENCY,
    }
    UsageRecord.objects.create(
        workspace=workspace,
        kind=UsageRecord.Kind.AI_REPLY,
        quantity=1,
        cost=result.cost,
        provider=result.provider,
        model=model,
        meta=meta,
        conversation=conversation,
    )
    tokens = result.tokens_in + result.tokens_out
    if tokens:
        UsageRecord.objects.create(
            workspace=workspace,
            kind=UsageRecord.Kind.AI_TOKENS,
            quantity=tokens,
            cost=result.cost,
            provider=result.provider,
            model=model,
            meta=meta,
            conversation=conversation,
        )
    if result.cost:
        UsageRecord.objects.create(
            workspace=workspace,
            kind=UsageRecord.Kind.AI_COST,
            quantity=result.cost,
            cost=result.cost,
            provider=result.provider,
            model=model,
            meta=meta,
            conversation=conversation,
        )


def handle_incoming_ai(conversation, incoming_text):
    """Kiruvchi xabarga AI javobini yaratadi. Xavfsiz tarzda handoff qiladi."""
    from apps.ai.models import AISettings
    from apps.inbox.models import Conversation, Message
    from apps.inbox.services import (
        create_outbound_message,
        handoff_to_operator,
    )

    workspace = conversation.workspace
    if not workspace.is_active:
        return None
    if conversation.ai_mode not in (
        Conversation.AiMode.AUTO,
        Conversation.AiMode.HYBRID,
    ):
        return None
    if not normalize(incoming_text):
        return None
    if not conversation.channel.is_ai_enabled:
        return None

    ai_settings, _ = AISettings.objects.get_or_create(workspace=workspace)
    if not ai_settings.is_enabled:
        return None
    if ai_settings.max_tokens and ai_settings.max_tokens > 1000:
        ai_settings.max_tokens = 1000
    if not ai_settings.max_tokens or ai_settings.max_tokens < 1:
        ai_settings.max_tokens = 500

    docs, products = gather_context(workspace, incoming_text)
    context_preview = " ".join(
        [(doc.search_text or "")[:1000] for doc in docs]
        + [
            f"{product.name} {(product.description or '')[:1000]} {product.price_display}"
            for product in products
        ]
    )
    model = ai_settings.model or settings.AI_MODEL
    estimated_cost = estimate_cost(
        model,
        estimate_tokens(f"{incoming_text}\n{context_preview}"),
        ai_settings.max_tokens,
    )
    allowed, reason = can_use_ai(workspace, estimated_cost)
    if not allowed:
        handoff_to_operator(conversation, reason)
        notify_once(
            workspace=workspace,
            title="AI javobi to'xtatildi",
            body=reason,
            kind="warning",
            cooldown_hours=24,
        )
        return None

    history = list(conversation.messages.order_by("-created_at")[:6])
    history.reverse()
    provider = get_provider(ai_settings)

    try:
        result = provider.generate(
            workspace=workspace,
            ai_settings=ai_settings,
            text=incoming_text,
            docs=docs,
            products=products,
            history=history,
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("AI provayder xatosi")
        handoff_to_operator(conversation, f"AI provayder xatosi: {str(exc)[:200]}")
        return None

    result.simulated = result.simulated or provider.name == "mock"

    if not result.text:
        handoff_to_operator(conversation, result.reason or "AI bo'sh javob qaytardi.")
        return None

    threshold = float(getattr(settings, "AI_CONFIDENCE_THRESHOLD", 0.55))
    low_confidence = result.confidence < threshold
    if low_confidence and not result.reason:
        result.reason = f"AI ishonchi past ({result.confidence:.2f} < {threshold:.2f})."

    message = create_outbound_message(
        conversation, Message.AuthorType.AI, result.text
    )
    conversation.ai_replied = True
    conversation.save(update_fields=["ai_replied", "updated_at"])

    if _wants_order(incoming_text):
        from apps.orders.services import create_ai_order_draft

        create_ai_order_draft(
            conversation,
            incoming_text,
            _best_product(products, incoming_text),
        )

    _record_usage(conversation, result)
    warn_if_near_ai_limit(workspace)
    audit_log(
        workspace=workspace,
        action="ai.reply",
        obj=conversation,
        message=f"provider={result.provider} confidence={result.confidence:.2f}",
    )

    if result.handoff or low_confidence:
        handoff_to_operator(conversation, result.reason or "AI ishonchsiz javob berdi.")

    return message
