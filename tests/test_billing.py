from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from apps.billing.models import Plan, Subscription
from apps.billing.services import (
    can_use_ai,
    enforce_channel_limit,
    enforce_contact_limit,
    enforce_staff_limit,
)
from apps.billing.tasks import expire_subscriptions
from apps.channels.models import ChannelConnection
from apps.contacts.models import Contact
from apps.notifications.models import Notification
from apps.usage.models import UsageRecord
from apps.workspaces.models import WorkspaceMembership

from .utils import add_member, make_user, make_workspace


class PlanLimitTests(TestCase):
    def setUp(self):
        self.plan = Plan.objects.create(
            name="Start",
            slug="start-limits",
            max_channels=1,
            max_staff=1,
            max_contacts=1,
            monthly_ai_replies=10,
            max_ai_cost=0,
            trial_days=14,
        )
        self.user = make_user("limits@example.com")
        self.workspace = make_workspace(self.user, "Limit biznes")
        Subscription.objects.create(
            workspace=self.workspace,
            plan=self.plan,
            status=Subscription.Status.ACTIVE,
            current_period_end=timezone.now() + timedelta(days=30),
        )

    def test_channel_limit_is_enforced(self):
        ChannelConnection.objects.create(
            workspace=self.workspace, kind="telegram", name="Birinchi"
        )
        allowed, reason = enforce_channel_limit(self.workspace)
        self.assertFalse(allowed)
        self.assertIn("1 ta kanal", reason)

    def test_contact_limit_is_enforced(self):
        Contact.objects.create(workspace=self.workspace, name="Birinchi")
        allowed, _ = enforce_contact_limit(self.workspace)
        self.assertFalse(allowed)

    def test_staff_limit_is_enforced(self):
        extra = make_user("extra-staff@example.com")
        add_member(self.workspace, extra, WorkspaceMembership.Role.OPERATOR)
        allowed, _ = enforce_staff_limit(self.workspace)
        self.assertFalse(allowed)

    def test_ai_quota_blocks_after_limit(self):
        for index in range(10):
            UsageRecord.objects.create(
                workspace=self.workspace,
                kind=UsageRecord.Kind.AI_REPLY,
                quantity=1,
            )
        allowed, reason = can_use_ai(self.workspace)
        self.assertFalse(allowed)
        self.assertIn("limiti tugagan", reason)


class SubscriptionExpiryTests(TestCase):
    def setUp(self):
        self.plan = Plan.objects.create(
            name="Free",
            slug="free",
            trial_days=14,
            monthly_ai_replies=100,
        )
        self.user = make_user("expiry@example.com")
        self.workspace = make_workspace(self.user, "Muddat biznes")

    def test_expired_subscription_is_closed_and_notified(self):
        subscription = self.workspace.active_subscription
        self.assertIsNotNone(subscription)
        subscription.current_period_end = timezone.now() - timedelta(hours=1)
        subscription.save(update_fields=["current_period_end"])

        count = expire_subscriptions()

        subscription.refresh_from_db()
        self.assertEqual(count, 1)
        self.assertEqual(subscription.status, Subscription.Status.EXPIRED)
        self.assertTrue(
            Notification.objects.filter(
                workspace=self.workspace, title="Obuna muddati tugadi"
            ).exists()
        )

    def test_active_subscription_is_not_closed(self):
        count = expire_subscriptions()
        self.assertEqual(count, 0)
        self.assertEqual(
            self.workspace.active_subscription.status, Subscription.Status.TRIAL
        )
