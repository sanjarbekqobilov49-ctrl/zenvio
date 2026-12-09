"""Kod tekshiruvida topilgan xatolar uchun regressiya testlari."""
import base64
import hashlib
from datetime import timedelta
from unittest.mock import MagicMock, patch

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.ai.models import AISettings
from apps.billing.models import Payment, Plan, Subscription
from apps.billing.services import quota_period_start
from apps.channels.models import ChannelConnection
from apps.channels.services import sanitize_channel_error
from apps.core.sms import SMSConfigError, send_sms
from apps.inbox.models import Conversation, Message
from apps.workspaces.models import Invitation, WorkspaceMembership

from .utils import add_member, login_with_workspace, make_user, make_workspace


class LoginEmailCaseTests(TestCase):
    def test_login_is_case_insensitive(self):
        make_user("case@example.com")
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "Case@Example.COM", "password": "ZenvioTest123!"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("_auth_user_id", self.client.session)


class ProfilePhoneTests(TestCase):
    def test_changing_phone_resets_verification(self):
        user = make_user("phone-change@example.com")
        user.phone = "+998901112233"
        user.phone_verified = True
        user.save()
        workspace = make_workspace(user, "Telefon biznes")
        login_with_workspace(self.client, user, workspace)
        self.client.post(
            reverse("accounts:profile"),
            {"full_name": user.full_name, "email": user.email, "phone": "+998907776655"},
        )
        user.refresh_from_db()
        self.assertEqual(user.phone, "+998907776655")
        self.assertFalse(user.phone_verified)


class SmsProviderTests(TestCase):
    @override_settings(SMS_PROVIDER="", DEBUG=False)
    def test_missing_provider_fails_in_production(self):
        with self.assertRaises(SMSConfigError):
            send_sms("+998901234567", "kod: 123456")

    @override_settings(SMS_PROVIDER="", DEBUG=True)
    def test_missing_provider_logs_in_debug(self):
        self.assertTrue(send_sms("+998901234567", "kod: 123456"))


class SanitizeErrorTests(TestCase):
    def test_client_secret_is_hidden(self):
        text = (
            "Max retries exceeded with url: /v21.0/oauth/access_token?"
            "client_id=1&client_secret=TOPSECRET&code=abc123&redirect_uri=x"
        )
        cleaned = sanitize_channel_error(text)
        self.assertNotIn("TOPSECRET", cleaned)
        self.assertNotIn("abc123", cleaned)
        self.assertIn("client_secret=***", cleaned)


class QuotaPeriodTests(TestCase):
    def test_early_renewal_keeps_current_period(self):
        user = make_user("quota@example.com")
        workspace = make_workspace(user, "Quota biznes")
        plan = Plan.objects.create(name="Pro", slug="pro-quota", monthly_ai_replies=10)
        Subscription.objects.filter(workspace=workspace).delete()
        now = timezone.now()
        # Ikki marta oldindan to'langan: tugash sanasi ~60 kun keyin.
        Subscription.objects.create(
            workspace=workspace,
            plan=plan,
            status=Subscription.Status.ACTIVE,
            current_period_end=now + timedelta(days=55),
        )
        start = quota_period_start(workspace)
        self.assertLessEqual(start, now)
        self.assertGreater(start, now - timedelta(days=30))


class AISettingsDefaultsTests(TestCase):
    def test_provider_and_model_follow_global_settings(self):
        user = make_user("ai-defaults@example.com")
        workspace = make_workspace(user, "AI biznes")
        ai_settings = AISettings.objects.get(workspace=workspace)
        self.assertEqual(ai_settings.provider, "")
        self.assertEqual(ai_settings.model, "")
        with self.settings(AI_PROVIDER="openai", AI_MODEL="gpt-4o-mini"):
            self.assertEqual(ai_settings.effective_provider, "openai")
            self.assertEqual(ai_settings.effective_model, "gpt-4o-mini")


class AIProviderErrorTests(TestCase):
    def test_provider_config_error_hands_off_instead_of_crashing(self):
        from apps.ai.services import handle_incoming_ai

        user = make_user("ai-crash@example.com")
        workspace = make_workspace(user, "AI xato biznes")
        plan = Plan.objects.create(name="Pro", slug="pro-ai-crash", monthly_ai_replies=10)
        Subscription.objects.create(
            workspace=workspace,
            plan=plan,
            status=Subscription.Status.ACTIVE,
            current_period_end=timezone.now() + timedelta(days=30),
        )
        channel = ChannelConnection.objects.create(
            workspace=workspace, kind="telegram", name="Bot"
        )
        conversation = Conversation.objects.create(
            workspace=workspace, channel=channel, external_thread_id="1"
        )
        with patch(
            "apps.ai.services.get_provider", side_effect=RuntimeError("sozlanmagan")
        ):
            result = handle_incoming_ai(conversation, "Salom, narxi qancha?")
        self.assertIsNone(result)
        conversation.refresh_from_db()
        self.assertEqual(conversation.ai_mode, Conversation.AiMode.HUMAN)


class InvalidIdTests(TestCase):
    def setUp(self):
        self.user = make_user("ids@example.com")
        self.workspace = make_workspace(self.user, "ID biznes")
        login_with_workspace(self.client, self.user, self.workspace)

    def test_inbox_filters_ignore_bad_ids(self):
        response = self.client.get(
            reverse("inbox:list"), {"channel": "not-a-uuid", "operator": "abc"}
        )
        self.assertEqual(response.status_code, 200)

    def test_order_create_ignores_bad_conversation_id(self):
        response = self.client.get(reverse("orders:create"), {"conversation": "xyz"})
        self.assertEqual(response.status_code, 200)


class MessageMediaTests(TestCase):
    def setUp(self):
        self.user = make_user("media@example.com")
        self.workspace = make_workspace(self.user, "Media biznes")
        self.channel = ChannelConnection.objects.create(
            workspace=self.workspace, kind="telegram", name="Bot"
        )
        self.channel.set_token("123:real-token")
        self.channel.save()
        conversation = Conversation.objects.create(
            workspace=self.workspace, channel=self.channel, external_thread_id="1"
        )
        self.message = Message.objects.create(
            conversation=conversation,
            direction=Message.Direction.INBOUND,
            author_type=Message.AuthorType.CONTACT,
            media_type="document",
            media_file_id="file-1",
            external_id="1",
        )
        login_with_workspace(self.client, self.user, self.workspace)

    def _get(self, file_path, content_type):
        upstream = MagicMock(ok=True, headers={"Content-Type": content_type})
        upstream.raw = MagicMock()
        upstream.raw.read.side_effect = [b"<script>alert(1)</script>", b""]
        with patch(
            "apps.inbox.views.telegram_call", return_value={"file_path": file_path}
        ), patch("apps.inbox.views.requests.get", return_value=upstream):
            return self.client.get(reverse("inbox:message_media", args=[self.message.pk]))

    def test_html_document_is_downloaded_not_rendered(self):
        response = self._get("documents/evil.html", "text/html")
        self.assertTrue(response["Content-Disposition"].startswith("attachment"))
        self.assertEqual(response["Content-Type"], "application/octet-stream")

    def test_image_is_inline(self):
        response = self._get("photos/pic.jpg", "image/jpeg")
        self.assertTrue(response["Content-Disposition"].startswith("inline"))


class InvitationReactivationTests(TestCase):
    def test_inactive_member_is_reactivated(self):
        owner = make_user("inv-owner@example.com")
        workspace = make_workspace(owner, "Taklif biznes")
        member = make_user("inv-member@example.com")
        membership = add_member(workspace, member, WorkspaceMembership.Role.OPERATOR)
        membership.is_active = False
        membership.save()
        invitation = Invitation.objects.create(
            workspace=workspace,
            email=member.email,
            role=WorkspaceMembership.Role.MANAGER,
            expires_at=timezone.now() + timedelta(days=1),
        )
        invitation.accept(member)
        membership.refresh_from_db()
        self.assertTrue(membership.is_active)
        self.assertEqual(membership.role, WorkspaceMembership.Role.MANAGER)


@override_settings(
    CLICK_SECRET_KEY="click-secret",
    CLICK_SERVICE_ID="12345",
    CLICK_MERCHANT_ID="merchant-1",
)
class ClickCanceledPaymentTests(TestCase):
    def setUp(self):
        plan = Plan.objects.create(name="Pro", slug="pro-click-cancel")
        user = make_user("click-cancel@example.com")
        workspace = make_workspace(user, "Click bekor biznes")
        self.subscription = Subscription.objects.create(
            workspace=workspace, plan=plan, status=Subscription.Status.PENDING
        )
        self.payment = Payment.objects.create(
            workspace=workspace,
            subscription=self.subscription,
            provider="click",
            provider_txn_id="CLICK-CANCEL-1",
            amount="1000.00",
            currency="UZS",
            status=Payment.Status.CANCELED,
        )

    def _post(self, action, prepare_id=""):
        sign_time = "2026-10-26 12:00:00"
        prepare = prepare_id if action == 1 else ""
        raw = f"77712345click-secretCLICK-CANCEL-1{prepare}1000.00{action}{sign_time}"
        data = {
            "click_trans_id": "777",
            "service_id": "12345",
            "merchant_trans_id": "CLICK-CANCEL-1",
            "amount": "1000.00",
            "action": str(action),
            "sign_time": sign_time,
            "sign_string": hashlib.md5(raw.encode("utf-8")).hexdigest(),
            "error": "0",
            "merchant_prepare_id": prepare_id,
        }
        return self.client.post("/billing/webhooks/click/", data)

    def test_canceled_payment_cannot_be_completed(self):
        response = self._post(1, prepare_id=str(self.payment.pk))
        self.assertEqual(response.json()["error"], -9)
        self.payment.refresh_from_db()
        self.subscription.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.CANCELED)
        self.assertEqual(self.subscription.status, Subscription.Status.PENDING)

    def test_non_object_json_is_rejected(self):
        response = self.client.post(
            "/billing/webhooks/click/", data="[1, 2]", content_type="application/json"
        )
        self.assertEqual(response.status_code, 400)


@override_settings(PAYME_MERCHANT_KEY="payme-secret")
class PaymeCancelIdempotencyTests(TestCase):
    def setUp(self):
        plan = Plan.objects.create(name="Pro", slug="pro-payme-cancel")
        user = make_user("payme-cancel@example.com")
        workspace = make_workspace(user, "Payme bekor biznes")
        subscription = Subscription.objects.create(
            workspace=workspace, plan=plan, status=Subscription.Status.PENDING
        )
        self.payment = Payment.objects.create(
            workspace=workspace,
            subscription=subscription,
            provider="payme",
            provider_txn_id="PAYME-CANCEL-1",
            amount="1000.00",
            currency="UZS",
        )
        self.auth = "Basic " + base64.b64encode(b"Paycom:payme-secret").decode("ascii")

    def _post(self, method, params):
        return self.client.post(
            "/billing/webhooks/payme/",
            data={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
            content_type="application/json",
            HTTP_AUTHORIZATION=self.auth,
        )

    def test_repeated_cancel_returns_same_cancel_time(self):
        self._post(
            "CreateTransaction",
            {
                "account": {"order_id": "PAYME-CANCEL-1"},
                "amount": 100000,
                "id": "payme-cancel-txn",
                "time": 1790000000000,
            },
        )
        first = self._post("CancelTransaction", {"id": "payme-cancel-txn", "reason": 3})
        second = self._post("CancelTransaction", {"id": "payme-cancel-txn", "reason": 5})
        self.assertEqual(
            first.json()["result"]["cancel_time"], second.json()["result"]["cancel_time"]
        )
        self.assertEqual(second.json()["result"]["reason"], 3)

    def test_non_object_payload_is_rejected(self):
        response = self.client.post(
            "/billing/webhooks/payme/",
            data="[]",
            content_type="application/json",
            HTTP_AUTHORIZATION=self.auth,
        )
        self.assertEqual(response.json()["error"]["code"], -32600)


class TelegramWebhookPayloadTests(TestCase):
    def test_non_object_update_is_rejected(self):
        user = make_user("tg-payload@example.com")
        workspace = make_workspace(user, "TG biznes")
        channel = ChannelConnection.objects.create(
            workspace=workspace, kind="telegram", name="Bot", webhook_secret="s3cret"
        )
        response = self.client.post(
            reverse("channels_webhooks:telegram_webhook", args=[channel.pk]),
            data="[1]",
            content_type="application/json",
            HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN="s3cret",
        )
        self.assertEqual(response.status_code, 400)
