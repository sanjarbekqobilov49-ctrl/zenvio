import hashlib
import hmac
import json
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone

from apps.audit.models import WebhookEvent
from apps.billing.models import Payment, Plan, Subscription
from apps.channels.models import ChannelConnection
from apps.inbox.models import Conversation, Message

from .utils import make_user, make_workspace


class TelegramWebhookTests(TestCase):
    def setUp(self):
        self.user = make_user("webhook@example.com")
        self.workspace = make_workspace(self.user, "Webhook biznes")
        self.channel = ChannelConnection.objects.create(
            workspace=self.workspace,
            kind="telegram",
            name="Webhook bot",
            external_id="9001",
            status="connected",
            webhook_secret="top-secret",
        )
        self.payload = {
            "update_id": 777777,
            "message": {
                "message_id": 41,
                "chat": {"id": 123456, "title": "Mijoz"},
                "from": {"id": 123456, "first_name": "Ali", "username": "ali"},
                "text": "Salom, narxi qancha?",
            },
        }

    def _post(self, payload=None, secret="top-secret"):
        return self.client.post(
            f"/webhooks/telegram/{self.channel.pk}/",
            data=json.dumps(payload or self.payload),
            content_type="application/json",
            HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN=secret,
        )

    @patch("apps.inbox.tasks.process_incoming_message.delay")
    def test_duplicate_update_is_processed_once(self, delay):
        first = self._post()
        second = self._post()

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(Conversation.objects.count(), 1)
        self.assertEqual(Message.objects.count(), 1)
        self.assertEqual(WebhookEvent.objects.count(), 1)
        self.assertEqual(delay.call_count, 1)

    @patch("apps.inbox.tasks.process_incoming_message.delay")
    def test_invalid_secret_is_rejected(self, delay):
        response = self._post(secret="wrong-secret")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Conversation.objects.count(), 0)
        delay.assert_not_called()

    @patch("apps.inbox.tasks.process_incoming_message.delay")
    def test_second_message_appends_to_same_conversation(self, delay):
        self._post()
        payload = json.loads(json.dumps(self.payload))
        payload["update_id"] = 777778
        payload["message"]["message_id"] = 42
        payload["message"]["text"] = "Rahmat"
        self._post(payload)

        self.assertEqual(Conversation.objects.count(), 1)
        self.assertEqual(Message.objects.count(), 2)
        self.assertEqual(delay.call_count, 2)


@override_settings(PAYMENT_WEBHOOK_SECRET="test-secret")
class PaymentWebhookTests(TestCase):
    def setUp(self):
        self.plan = Plan.objects.create(
            name="Pro",
            slug="pro-webhook",
            price_monthly=199000,
            max_channels=5,
            max_contacts=1000,
            monthly_ai_replies=5000,
        )
        self.user = make_user("payment@example.com")
        self.workspace = make_workspace(self.user, "To'lov biznes")
        self.subscription = Subscription.objects.create(
            workspace=self.workspace,
            plan=self.plan,
            status=Subscription.Status.PENDING,
        )
        self.payment = Payment.objects.create(
            workspace=self.workspace,
            subscription=self.subscription,
            provider="manual",
            provider_txn_id="TXN-1001",
            amount=199000,
        )

    def _post(self, body, signature=None):
        raw = json.dumps(body).encode("utf-8")
        if signature is None:
            signature = hmac.new(
                b"test-secret", raw, hashlib.sha256
            ).hexdigest()
        return self.client.post(
            "/billing/webhooks/manual/",
            data=raw,
            content_type="application/json",
            HTTP_X_ZENVIO_SIGNATURE=signature,
        )

    def test_signed_payment_activates_subscription_once(self):
        body = {"txn_id": "TXN-1001", "status": "paid"}

        response = self._post(body)
        self.assertEqual(response.status_code, 200)
        self.payment.refresh_from_db()
        self.subscription.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.SUCCEEDED)
        self.assertEqual(self.subscription.status, Subscription.Status.ACTIVE)
        self.assertIsNotNone(self.subscription.current_period_end)
        self.assertGreater(
            self.subscription.current_period_end,
            timezone.now() + timedelta(days=29),
        )

        response = self._post(body)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json().get("duplicate"))
        self.assertEqual(
            WebhookEvent.objects.filter(provider="payment:manual").count(), 1
        )

    def test_invalid_signature_is_rejected(self):
        response = self._post(
            {"txn_id": "TXN-1001", "status": "paid"}, signature="bad-signature"
        )
        self.assertEqual(response.status_code, 403)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.PENDING)
        self.subscription.refresh_from_db()
        self.assertEqual(self.subscription.status, Subscription.Status.PENDING)

    def test_unknown_transaction_returns_404(self):
        response = self._post({"txn_id": "TXN-404", "status": "paid"})
        self.assertEqual(response.status_code, 404)
