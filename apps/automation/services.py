import logging
import re
from datetime import time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings
from django.utils import timezone

from apps.core.services import notify

from .models import AutomationExecution, AutomationRule

logger = logging.getLogger("zenvio")

TIME_PATTERN = re.compile(r"(\d{1,2})[:.\s]?(\d{2})")
TIME_RANGE = re.compile(
    r"(\d{1,2})(?::(\d{2}))?\s*[-–to]+\s*(\d{1,2})(?::(\d{2}))?",
    re.IGNORECASE,
)


def _is_out_of_hours(workspace, now=None):
    value = (workspace.working_hours or "").strip()
    match = TIME_RANGE.search(value)
    if not match:
        matches = TIME_PATTERN.findall(value)
        if len(matches) < 2:
            return False
        groups = (matches[0][0], matches[0][1], matches[1][0], matches[1][1])
    else:
        groups = match.groups()
    def _valid(h, m):
        h = int(h)
        m = int(m) if m else 0
        return (0 <= h <= 23 and 0 <= m <= 59), h, m

    ok, sh, sm = _valid(groups[0], groups[1])
    if not ok:
        return False
    start = time(hour=sh, minute=sm)
    ok, eh, em = _valid(groups[2], groups[3])
    if not ok:
        return False
    end = time(hour=eh, minute=em)
    try:
        tz = ZoneInfo(workspace.timezone)
    except (ZoneInfoNotFoundError, ValueError):
        tz = ZoneInfo(settings.TIME_ZONE)
    now = now or timezone.now()
    current = now.astimezone(tz).time()
    if start <= end:
        return not (start <= current <= end)
    return not (current >= start or current <= end)


def _rule_cooldown(rule):
    if rule.trigger == AutomationRule.Trigger.OUT_OF_HOURS:
        return timedelta(hours=12)
    if rule.trigger == AutomationRule.Trigger.KEYWORD:
        return timedelta(hours=1)
    if rule.trigger == AutomationRule.Trigger.HANDOFF:
        return timedelta(hours=24)
    return None


def _is_throttled(rule, conversation):
    cooldown = _rule_cooldown(rule)
    if cooldown is None:
        return False
    since = timezone.now() - cooldown
    return AutomationExecution.objects.filter(
        rule=rule,
        conversation=conversation,
        status=AutomationExecution.Status.SUCCESS,
        created_at__gte=since,
    ).exists()


def _matches(rule, conversation, message, is_new):
    if rule.trigger == AutomationRule.Trigger.NEW_CONVERSATION:
        return is_new
    if rule.trigger == AutomationRule.Trigger.KEYWORD:
        if not rule.keyword:
            return False
        return rule.keyword.lower() in (message.body or "").lower()
    if rule.trigger == AutomationRule.Trigger.OUT_OF_HOURS:
        return _is_out_of_hours(conversation.workspace)
    if rule.trigger == AutomationRule.Trigger.HANDOFF:
        return conversation.ai_mode == conversation.AiMode.HUMAN
    return False


def apply_rules(conversation, message, is_new=False):
    """Faol qoidalarni bajaradi. Qaytaradi: True bo'lsa AI javobi kechiktiriladi."""
    from apps.inbox.models import Message as InboxMessage
    from apps.inbox.services import create_outbound_message, handoff_to_operator

    subscription = conversation.workspace.active_subscription
    if subscription is None or not subscription.is_active:
        return False

    rules = AutomationRule.objects.filter(
        workspace=conversation.workspace, is_active=True
    ).order_by("priority")
    sent_message = False

    for rule in rules:
        if not _matches(rule, conversation, message, is_new):
            continue
        if _is_throttled(rule, conversation):
            continue
        if (
            conversation.ai_mode == conversation.AiMode.HUMAN
            and rule.action == AutomationRule.Action.SEND_MESSAGE
        ):
            continue
        status = AutomationExecution.Status.SUCCESS
        detail = ""
        try:
            if rule.action == AutomationRule.Action.SEND_MESSAGE:
                if rule.message:
                    create_outbound_message(
                        conversation, InboxMessage.AuthorType.SYSTEM, rule.message
                    )
                    sent_message = True
                    detail = "Avtomatik xabar yuborildi."
            elif rule.action == AutomationRule.Action.TAG:
                if rule.tag and rule.tag not in (conversation.tags or []):
                    conversation.tags = list(conversation.tags or []) + [rule.tag]
                    conversation.save(update_fields=["tags", "updated_at"])
                    detail = f"Teg qo'shildi: {rule.tag}"
            elif rule.action == AutomationRule.Action.HANDOFF:
                handoff_to_operator(conversation, f"Avtomatik qoida: {rule.name}")
                detail = "Operatorga topshirildi."
            elif rule.action == AutomationRule.Action.NOTIFY:
                notify(
                    workspace=conversation.workspace,
                    title=rule.name,
                    body=rule.message or "Avtomatlashtirish qoidasi ishga tushdi.",
                    kind="info",
                )
                detail = "Bildirishnoma yaratildi."
        except Exception as exc:  # noqa: BLE001
            logger.exception("Avtomatlashtirish qoidasi xatosi")
            status = AutomationExecution.Status.FAILED
            detail = str(exc)[:300]

        AutomationExecution.objects.create(
            rule=rule,
            conversation=conversation,
            status=status,
            detail=detail,
        )

    return sent_message
