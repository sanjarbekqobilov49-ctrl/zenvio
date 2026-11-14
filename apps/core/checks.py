import sys

from django.conf import settings
from django.core.checks import Error, Tags, Warning, register

SECURE_DEFAULT_KEY = "dev-insecure-key-change-me-zenvio-2026"


def _is_testing():
    return settings.DEBUG or "test" in sys.argv or "pytest" in sys.argv


@register(Tags.security)
def production_configuration_checks(app_configs, **kwargs):
    if _is_testing():
        return []

    issues = []

    if settings.SECRET_KEY == SECURE_DEFAULT_KEY:
        issues.append(
            Error(
                "DJANGO_SECRET_KEY production uchun o'zgartirilmagan.",
                hint="Unikal va maxfiy DJANGO_SECRET_KEY qiymatini .env ga yozing.",
                id="zenvio.E001",
            )
        )

    if not settings.PAYMENT_WEBHOOK_SECRET:
        issues.append(
            Error(
                "PAYMENT_WEBHOOK_SECRET bo'sh — qo'lda to'lov webhooki ishlamaydi.",
                hint="Kuchli tasodifiy qiymat o'rnating yoki Click/Payme provayderidan foydalaning.",
                id="zenvio.E002",
            )
        )

    provider = (settings.AI_PROVIDER or "").lower()
    if provider not in {"mock", "openai"}:
        issues.append(
            Error(
                f"Noma'lum AI_PROVIDER: {provider!r}.",
                hint="AI_PROVIDER ni 'openai' yoki 'mock' qilib belgilang.",
                id="zenvio.E003",
            )
        )
    if provider == "mock" and not settings.AI_TEST_MODE:
        issues.append(
            Error(
                "Mock AI provayderi productionda o'chirilgan (AI_TEST_MODE=False).",
                hint="Haqiqiy provayder va API kalitini sozlang yoki AI_TEST_MODE=True qiling.",
                id="zenvio.E004",
            )
        )
    if provider == "openai" and not settings.OPENAI_API_KEY:
        issues.append(
            Error(
                "AI_PROVIDER=openai, lekin OPENAI_API_KEY bo'sh.",
                hint="OPENAI_API_KEY ni .env ga yozing.",
                id="zenvio.E005",
            )
        )

    if settings.META_APP_ID and not settings.META_APP_SECRET:
        issues.append(
            Warning(
                "META_APP_ID berilgan, ammo META_APP_SECRET yo'q.",
                hint="Instagram OAuth va webhook tekshiruvi ishlamaydi.",
                id="zenvio.W001",
            )
        )
    if settings.META_APP_ID and not settings.META_REDIRECT_URI:
        issues.append(
            Warning(
                "META_REDIRECT_URI sozlanmagan.",
                hint="Meta App sozlamalaridagi callback URL bilan bir xil bo'lishi kerak.",
                id="zenvio.W002",
            )
        )

    if bool(settings.CLICK_SERVICE_ID) != bool(settings.CLICK_SECRET_KEY):
        issues.append(
            Warning(
                "Click sozlamalari to'liq emas (CLICK_SERVICE_ID/CLICK_SECRET_KEY).",
                hint="Click provayderini ishlatish uchun ikkala qiymatni ham kiriting.",
                id="zenvio.W003",
            )
        )
    if settings.CLICK_SERVICE_ID and not settings.CLICK_MERCHANT_ID:
        issues.append(
            Warning(
                "CLICK_MERCHANT_ID sozlanmagan.",
                hint="Click to'lovlarini qabul qilish uchun merchant ID kerak.",
                id="zenvio.W004",
            )
        )

    if bool(settings.PAYME_MERCHANT_ID) != bool(settings.PAYME_MERCHANT_KEY):
        issues.append(
            Warning(
                "Payme sozlamalari to'liq emas (PAYME_MERCHANT_ID/PAYME_MERCHANT_KEY).",
                hint="Payme provayderini ishlatish uchun ikkala qiymatni ham kiriting.",
                id="zenvio.W005",
            )
        )

    if not settings.TOKEN_ENCRYPTION_KEY:
        issues.append(
            Warning(
                "TOKEN_ENCRYPTION_KEY o'rnatilmagan — kanal tokenlari SECRET_KEY dan hosil qilinadi.",
                hint="Alohida TOKEN_ENCRYPTION_KEY o'rnating, aks holda SECRET_KEY almashsa tokenlar o'qilmaydi.",
                id="zenvio.W006",
            )
        )

    return issues
