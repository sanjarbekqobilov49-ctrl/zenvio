import base64
import hashlib
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.verification import (
    check_phone_code,
    make_email_token,
    send_phone_code,
)
from apps.ai.services import estimate_cost, get_provider
from apps.billing.models import Payment, Plan, Subscription
from apps.billing.providers import click_checkout_url, payme_checkout_url
from apps.billing.services import activate_paid_payment

from .utils import login_with_workspace, make_user, make_workspace


class BillingPeriodTests(TestCase):
    def setUp(self):
        self.plan = Plan.objects.create(
            name="Pro",
            slug="pro-yearly",
            price_monthly=100000,
            price_yearly=1000000,
            monthly_ai_replies=1000,
        )
        self.user = make_user("yearly@example.com")
        self.workspace = make_workspace(self.user, "Yillik biznes")
        self.subscription = Subscription.objects.create(
            workspace=self.workspace,
            plan=self.plan,
            status=Subscription.Status.PENDING,
            period=Subscription.Period.MONTHLY,
        )
        self.payment = Payment.objects.create(
            workspace=self.workspace,
            subscription=self.subscription,
            provider="manual",
            provider_txn_id="YEARLY-1",
            amount=self.plan.price_yearly,
            payload={"period": Subscription.Period.YEARLY},
        )

    def test_yearly_payment_extends_subscription_by_365_days(self):
        before = timezone.now()
        activate_paid_payment(self.payment)

        self.subscription.refresh_from_db()
        self.assertEqual(self.subscription.status, Subscription.Status.ACTIVE)
        self.assertEqual(self.subscription.period, Subscription.Period.YEARLY)
        self.assertGreaterEqual(
            self.subscription.current_period_end,
            before + timedelta(days=364),
        )

    def test_second_payment_extends_from_current_period_end(self):
        activate_paid_payment(self.payment)
        self.subscription.refresh_from_db()
        first_end = self.subscription.current_period_end

        second = Payment.objects.create(
            workspace=self.workspace,
            subscription=self.subscription,
            provider="manual",
            provider_txn_id="YEARLY-2",
            amount=self.plan.price_yearly,
            payload={"period": Subscription.Period.YEARLY},
        )
        activate_paid_payment(second)
        self.subscription.refresh_from_db()
        self.assertEqual(
            self.subscription.current_period_end,
            first_end + timedelta(days=365),
        )


@override_settings(
    CLICK_SECRET_KEY="click-secret",
    CLICK_SERVICE_ID="12345",
    CLICK_MERCHANT_ID="merchant-1",
)
class ClickProviderTests(TestCase):
    def setUp(self):
        self.plan = Plan.objects.create(name="Pro", slug="pro-click")
        self.user = make_user("click@example.com")
        self.workspace = make_workspace(self.user, "Click biznes")
        self.subscription = Subscription.objects.create(
            workspace=self.workspace,
            plan=self.plan,
            status=Subscription.Status.PENDING,
        )
        self.payment = Payment.objects.create(
            workspace=self.workspace,
            subscription=self.subscription,
            provider="click",
            provider_txn_id="CLICK-ORDER-1",
            amount="150000.00",
            currency="UZS",
        )

    def _sign(self, trans_id, amount, action, sign_time, prepare_id=""):
        prepare = prepare_id if action == 1 else ""
        raw = (
            f"{trans_id}12345click-secretCLICK-ORDER-1"
            f"{prepare}{amount}{action}{sign_time}"
        )
        return hashlib.md5(raw.encode("utf-8")).hexdigest()

    def _post(self, action, trans_id="555", amount="150000.00", prepare_id=""):
        sign_time = "2026-10-26 12:00:00"
        data = {
            "click_trans_id": trans_id,
            "service_id": "12345",
            "merchant_trans_id": "CLICK-ORDER-1",
            "amount": amount,
            "action": str(action),
            "sign_time": sign_time,
            "sign_string": self._sign(trans_id, amount, action, sign_time, prepare_id),
            "error": "0",
        }
        if action == 1:
            data["merchant_prepare_id"] = prepare_id
        return self.client.post("/billing/webhooks/click/", data)

    def test_prepare_then_complete_activates_subscription(self):
        prepare = self._post(0)
        self.assertEqual(prepare.json()["error"], 0)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.PENDING)
        self.assertEqual(self.payment.provider_ref, "555")

        complete = self._post(
            1, prepare_id=str(prepare.json()["merchant_prepare_id"])
        )
        self.assertEqual(complete.json()["error"], 0)
        self.payment.refresh_from_db()
        self.subscription.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.SUCCEEDED)
        self.assertEqual(self.subscription.status, Subscription.Status.ACTIVE)

    def test_invalid_signature_is_rejected(self):
        response = self.client.post(
            "/billing/webhooks/click/",
            {
                "click_trans_id": "555",
                "service_id": "12345",
                "merchant_trans_id": "CLICK-ORDER-1",
                "amount": "150000.00",
                "action": "1",
                "sign_time": "2026-10-26 12:00:00",
                "sign_string": "bad",
                "error": "0",
            },
        )
        self.assertEqual(response.json()["error"], -1)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.PENDING)

    def test_amount_mismatch_is_rejected(self):
        response = self._post(1, amount="1.00", prepare_id=str(self.payment.pk))
        self.assertEqual(response.json()["error"], -2)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.PENDING)


@override_settings(PAYME_MERCHANT_KEY="payme-secret")
class PaymeProviderTests(TestCase):
    def setUp(self):
        self.plan = Plan.objects.create(name="Pro", slug="pro-payme")
        self.user = make_user("payme@example.com")
        self.workspace = make_workspace(self.user, "Payme biznes")
        self.subscription = Subscription.objects.create(
            workspace=self.workspace,
            plan=self.plan,
            status=Subscription.Status.PENDING,
        )
        self.payment = Payment.objects.create(
            workspace=self.workspace,
            subscription=self.subscription,
            provider="payme",
            provider_txn_id="PAYME-ORDER-1",
            amount="200000.00",
            currency="UZS",
        )
        auth = base64.b64encode(b"Paycom:payme-secret").decode("ascii")
        self.auth = f"Basic {auth}"

    def _post(self, method, params, request_id=1):
        return self.client.post(
            "/billing/webhooks/payme/",
            data={
                "jsonrpc": "2.0",
                "id": request_id,
                "method": method,
                "params": params,
            },
            content_type="application/json",
            HTTP_AUTHORIZATION=self.auth,
        )

    def test_create_and_perform_transaction(self):
        account = {"order_id": "PAYME-ORDER-1"}

        check = self._post("CheckPerformTransaction", {"account": account, "amount": 20000000})
        self.assertTrue(check.json()["result"]["allow"])

        created = self._post(
            "CreateTransaction",
            {
                "account": account,
                "amount": 20000000,
                "id": "payme-txn-1",
                "time": 1790000000000,
            },
        )
        self.assertEqual(created.json()["result"]["state"], 1)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.provider_ref, "payme-txn-1")

        performed = self._post("PerformTransaction", {"id": "payme-txn-1"})
        self.assertEqual(performed.json()["result"]["state"], 2)
        self.payment.refresh_from_db()
        self.subscription.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.SUCCEEDED)
        self.assertEqual(self.subscription.status, Subscription.Status.ACTIVE)

    def test_wrong_auth_is_rejected(self):
        response = self.client.post(
            "/billing/webhooks/payme/",
            data={"jsonrpc": "2.0", "id": 1, "method": "CheckPerformTransaction", "params": {}},
            content_type="application/json",
            HTTP_AUTHORIZATION="Basic " + base64.b64encode(b"Paycom:bad").decode("ascii"),
        )
        self.assertEqual(response.json()["error"]["code"], -32504)

    def test_amount_must_be_in_tiyin(self):
        response = self._post(
            "CheckPerformTransaction",
            {"account": {"order_id": "PAYME-ORDER-1"}, "amount": 200000},
        )
        self.assertEqual(response.json()["error"]["code"], -31001)


class CheckoutUrlTests(TestCase):
    def setUp(self):
        self.user = make_user("checkout@example.com")
        self.workspace = make_workspace(self.user, "Checkout biznes")
        self.payment = Payment.objects.create(
            workspace=self.workspace,
            provider="click",
            provider_txn_id="CHECKOUT-1",
            amount=Decimal("123456.00"),
        )
        self.payment.refresh_from_db()

    @override_settings(
        CLICK_SERVICE_ID="123",
        CLICK_MERCHANT_ID="456",
        APP_BASE_URL="https://zenvio.uz",
    )
    def test_click_checkout_url_contains_order(self):
        url = click_checkout_url(self.payment)
        self.assertIn("my.click.uz/services/pay", url)
        self.assertIn("transaction_param=CHECKOUT-1", url)
        self.assertIn("amount=123456.00", url)
        self.assertIn("service_id=123", url)

    @override_settings(PAYME_MERCHANT_ID="merchant-payme")
    def test_payme_checkout_url_is_base64(self):
        url = payme_checkout_url(self.payment)
        encoded = url.rsplit("/", 1)[-1]
        decoded = base64.urlsafe_b64decode(encoded).decode("utf-8")
        self.assertIn("ac.order_id=CHECKOUT-1", decoded)
        self.assertIn("a=12345600", decoded)
        self.assertIn("m=merchant-payme", decoded)


class EmailVerificationTests(TestCase):
    def setUp(self):
        self.user = make_user("verify@example.com")

    def test_valid_token_marks_email_verified(self):
        token = make_email_token(self.user)
        response = self.client.get(reverse("accounts:verify_email", args=[token]))
        self.assertEqual(response.status_code, 302)
        self.user.refresh_from_db()
        self.assertTrue(self.user.email_verified)

    def test_invalid_token_is_rejected(self):
        response = self.client.get(
            reverse("accounts:verify_email", args=["not-a-valid-token"])
        )
        self.assertEqual(response.status_code, 302)
        self.user.refresh_from_db()
        self.assertFalse(self.user.email_verified)

    def test_token_stops_working_after_email_change(self):
        token = make_email_token(self.user)
        self.user.email = "changed@example.com"
        self.user.save(update_fields=["email"])
        self.client.get(reverse("accounts:verify_email", args=[token]))
        self.user.refresh_from_db()
        self.assertFalse(self.user.email_verified)


class PhoneVerificationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user("phone@example.com")
        self.user.phone = "901234567"
        self.user.save(update_fields=["phone"])

    def tearDown(self):
        cache.clear()

    @patch("apps.accounts.verification.send_sms")
    @patch("apps.accounts.verification.secrets.randbelow", return_value=123456)
    def test_correct_code_marks_phone_verified(self, _randbelow, send_sms):
        send_phone_code(self.user)
        send_sms.assert_called_once()
        ok, _ = check_phone_code(self.user, "123456")
        self.assertTrue(ok)
        self.user.refresh_from_db()
        self.assertTrue(self.user.phone_verified)

    @patch("apps.accounts.verification.send_sms")
    @patch("apps.accounts.verification.secrets.randbelow", return_value=123456)
    def test_wrong_code_is_rejected(self, _randbelow, _send_sms):
        send_phone_code(self.user)
        ok, message = check_phone_code(self.user, "000000")
        self.assertFalse(ok)
        self.assertIn("noto'g'ri", message)
        self.user.refresh_from_db()
        self.assertFalse(self.user.phone_verified)


class InactiveWorkspaceTests(TestCase):
    def setUp(self):
        self.owner = make_user("inactive@example.com")
        self.workspace = make_workspace(self.owner, "Faolsiz biznes")
        login_with_workspace(self.client, self.owner, self.workspace)

    def test_inactive_workspace_blocks_app_access(self):
        self.workspace.is_active = False
        self.workspace.save(update_fields=["is_active"])
        response = self.client.get(reverse("inbox:list"))
        self.assertEqual(response.status_code, 403)

    def test_switch_to_inactive_workspace_returns_404(self):
        self.workspace.is_active = False
        self.workspace.save(update_fields=["is_active"])
        response = self.client.post(
            reverse("app:switch_workspace", args=[self.workspace.pk])
        )
        self.assertEqual(response.status_code, 404)


class AIProviderGuardTests(TestCase):
    @override_settings(DEBUG=False, AI_TEST_MODE=False)
    def test_mock_provider_is_blocked_outside_test_mode(self):
        class Settings:
            provider = "mock"
            model = "mock"

        with self.assertRaises(RuntimeError):
            get_provider(Settings())

    @override_settings(
        AI_MODEL_PRICING={"gpt-4o-mini": {"input": "0.15", "output": "0.60"}},
        AI_PRICING_CURRENCY="USD",
        AI_COST_CURRENCY="UZS",
        USD_TO_UZS=12600,
    )
    def test_cost_is_converted_to_uzs(self):
        cost = estimate_cost("gpt-4o-mini", 1_000_000, 1_000_000)
        self.assertEqual(cost, Decimal("9450.00"))

    def test_mock_model_has_no_cost(self):
        self.assertEqual(estimate_cost("mock-zenvio-1", 1000, 1000), Decimal("0.00"))

@override_settings(
    COMPANY_NAME="",
    COMPANY_ADDRESS="",
    SUPPORT_EMAIL="",
    SUPPORT_PHONE="",
    SUPPORT_TELEGRAM="",
)
class PublicCompanyDetailsTests(TestCase):
    pages = ("public:privacy", "public:terms", "public:contact", "public:home")

    def test_pages_render_without_company_details(self):
        for name in self.pages:
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, "Elektron pochta:")
                self.assertNotContains(response, "Telefon:")
                self.assertNotContains(response, "Telegram:")

    @override_settings(
        COMPANY_NAME="Zenvio MChJ",
        COMPANY_ADDRESS="Toshkent sh., Amir Temur 1",
        SUPPORT_EMAIL="support@example.com",
        SUPPORT_PHONE="+998 90 123 45 67",
        SUPPORT_TELEGRAM="@zenvio_support",
    )
    def test_pages_show_configured_company_details(self):
        for name in self.pages:
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "Zenvio MChJ")
                self.assertContains(response, "Toshkent sh., Amir Temur 1")
                self.assertContains(response, "support@example.com")
                self.assertContains(response, "+998 90 123 45 67")
                self.assertContains(response, "@zenvio_support")

