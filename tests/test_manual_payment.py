from decimal import Decimal

from django.test import TestCase, override_settings
from django.urls import reverse

from apps.billing.models import Payment, Plan, Subscription

from .utils import login_with_workspace, make_user, make_workspace


@override_settings(
    PAYMENT_CARD_NUMBER="8600 1234 5678 9012",
    PAYMENT_CARD_HOLDER="TEST EGASI",
    SUPPORT_TELEGRAM="@zenvio_admin",
    CLICK_SECRET_KEY="", PAYME_MERCHANT_KEY="",
)
class ManualCardPaymentTests(TestCase):
    def setUp(self):
        self.plan = Plan.objects.create(
            name="Biznes", slug="biznes-manual", price_monthly=Decimal("150000"),
            price_yearly=Decimal("1500000"), max_channels=2, max_staff=3,
            max_contacts=100, monthly_ai_replies=100, max_ai_cost=0,
        )
        self.owner = make_user("owner-manual@example.com")
        self.workspace = make_workspace(self.owner, "Karta biznes")
        login_with_workspace(self.client, self.owner, self.workspace)

    def test_only_card_option_when_click_payme_not_configured(self):
        page = self.client.get(reverse("billing:overview")).content.decode()
        self.assertIn("Karta orqali o&#x27;tkazma", page)
        self.assertNotIn('value="click"', page)
        self.assertNotIn('value="payme"', page)
        self.assertIn("https://t.me/zenvio_admin", page)

    def test_card_details_shown_and_admin_confirms(self):
        self.client.post(reverse("billing:subscribe"), {
            "plan": self.plan.pk, "period": "monthly", "provider": "manual"})
        payment = Payment.objects.get(workspace=self.workspace)
        self.assertEqual(payment.status, Payment.Status.PENDING)
        page = self.client.get(reverse("billing:overview")).content.decode()
        self.assertIn("8600 1234 5678 9012", page)
        self.assertIn("TEST EGASI", page)
        self.assertIn(payment.provider_txn_id, page)
        self.assertIn("Adminga Telegram", page)

        admin = make_user("super-manual@example.com")
        admin.is_superuser = True
        admin.is_staff = True
        admin.save()
        self.client.force_login(admin)
        studio = self.client.get(reverse("platform_admin:payments")).content.decode()
        self.assertIn("Tasdiqlash", studio)
        self.client.post(reverse("platform_admin:payment_action", args=[payment.pk]), {"action": "paid"})
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.SUCCEEDED)
        sub = payment.subscription
        sub.refresh_from_db()
        self.assertIn(sub.status, Subscription.ACTIVE_STATUSES)
        self.assertIsNotNone(sub.current_period_end)

    def test_telegram_url_formats(self):
        from apps.core.context_processors import _telegram_url
        self.assertEqual(_telegram_url("@abc"), "https://t.me/abc")
        self.assertEqual(_telegram_url("t.me/abc"), "https://t.me/abc")
        self.assertEqual(_telegram_url("https://t.me/abc"), "https://t.me/abc")
        self.assertEqual(_telegram_url(""), "")
