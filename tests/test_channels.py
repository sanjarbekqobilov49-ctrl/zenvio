import base64
import hashlib
import hmac
import json
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse

from apps.billing.models import Plan, Subscription
from apps.channels.models import ChannelConnection, MetaDeletionRequest
from apps.contacts.models import Contact
from apps.inbox.models import Conversation, Message

from .utils import make_user, make_workspace


class ChannelWebhookTestBase(TestCase):
    meta_secret = "meta-app-secret"

    def setUp(self):
        self.user = make_user("channels@example.com")
        self.workspace = make_workspace(self.user, "Kanallar biznesi")
        plan = Plan.objects.create(name="Pro", slug="channel-pro", max_contacts=1000)
        Subscription.objects.create(
            workspace=self.workspace,
            plan=plan,
            status=Subscription.Status.ACTIVE,
        )
        self.telegram = ChannelConnection.objects.create(
            workspace=self.workspace,
            kind=ChannelConnection.Kind.TELEGRAM,
            name="Telegram bot",
            external_id="9001",
            status=ChannelConnection.Status.CONNECTED,
            webhook_secret="telegram-secret",
        )
        self.instagram = ChannelConnection.objects.create(
            workspace=self.workspace,
            kind=ChannelConnection.Kind.INSTAGRAM,
            name="Instagram akkaunt",
            external_id="ig-biz",
            meta_user_id="meta-user-1",
            status=ChannelConnection.Status.CONNECTED,
            webhook_secret="instagram-secret",
        )
        self.instagram.set_token("instagram-token")
        self.instagram.save(update_fields=["access_token"])

    def _instagram_post(self, event):
        payload = {
            "object": "instagram",
            "entry": [{"id": self.instagram.external_id, "messaging": [event]}],
        }
        raw = json.dumps(payload).encode("utf-8")
        signature = hmac.new(
            self.meta_secret.encode("utf-8"), raw, hashlib.sha256
        ).hexdigest()
        return self.client.post(
            reverse("channels_webhooks:instagram_webhook"),
            data=raw,
            content_type="application/json",
            HTTP_X_HUB_SIGNATURE_256=f"sha256={signature}",
        )

    def _signed_request(self, payload):
        raw = (
            base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8"))
            .rstrip(b"=")
            .decode("ascii")
        )
        signature = hmac.new(
            self.meta_secret.encode("utf-8"), raw.encode("ascii"), hashlib.sha256
        ).digest()
        encoded_signature = (
            base64.urlsafe_b64encode(signature).rstrip(b"=").decode("ascii")
        )
        return f"{encoded_signature}.{raw}"


@override_settings(META_APP_SECRET="meta-app-secret")
class InstagramWebhookTests(ChannelWebhookTestBase):
    @patch("apps.inbox.tasks.process_incoming_message.delay")
    def test_echo_message_is_ignored(self, delay):
        response = self._instagram_post(
            {
                "sender": {"id": self.instagram.external_id},
                "recipient": {"id": "ig-biz"},
                "message": {
                    "mid": "mid-echo",
                    "text": "Bizning javobimiz",
                    "is_echo": True,
                },
            }
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Message.objects.count(), 0)
        self.assertEqual(Conversation.objects.count(), 0)
        delay.assert_not_called()

    @patch("apps.inbox.tasks.process_incoming_message.delay")
    def test_media_attachment_is_stored(self, delay):
        response = self._instagram_post(
            {
                "sender": {"id": "customer-2"},
                "recipient": {"id": "ig-biz"},
                "message": {
                    "mid": "mid-media",
                    "attachments": [
                        {
                            "type": "image",
                            "payload": {"url": "https://cdn.example.com/img.jpg"},
                        }
                    ],
                },
            }
        )

        self.assertEqual(response.status_code, 200)
        message = Message.objects.get(external_id="mid-media")
        self.assertEqual(message.media_type, "image")
        self.assertEqual(message.media_url, "https://cdn.example.com/img.jpg")
        delay.assert_called_once()

    @patch("apps.inbox.tasks.process_incoming_message.delay")
    def test_same_sender_id_is_isolated_between_channels(self, delay):
        telegram_response = self.client.post(
            reverse(
                "channels_webhooks:telegram_webhook", args=[self.telegram.pk]
            ),
            data=json.dumps(
                {
                    "update_id": 1001,
                    "message": {
                        "message_id": 51,
                        "chat": {"id": 123456, "title": "Mijoz"},
                        "from": {"id": 123456, "first_name": "Ali"},
                        "text": "Telegramdan salom",
                    },
                }
            ),
            content_type="application/json",
            HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN="telegram-secret",
        )
        instagram_response = self._instagram_post(
            {
                "sender": {"id": "123456"},
                "recipient": {"id": "ig-biz"},
                "message": {"mid": "mid-same-id", "text": "Instagramdan salom"},
            }
        )

        self.assertEqual(telegram_response.status_code, 200)
        self.assertEqual(instagram_response.status_code, 200)
        self.assertEqual(Conversation.objects.count(), 2)
        self.assertEqual(
            Conversation.objects.filter(channel=self.telegram).count(), 1
        )
        self.assertEqual(
            Conversation.objects.filter(channel=self.instagram).count(), 1
        )
        self.assertEqual(
            Contact.objects.filter(workspace=self.workspace, telegram_id="123456").count(),
            1,
        )
        self.assertEqual(
            Contact.objects.filter(workspace=self.workspace, instagram_id="123456").count(),
            1,
        )
        self.assertEqual(delay.call_count, 2)


@override_settings(META_APP_SECRET="meta-app-secret")
class TelegramMediaTests(ChannelWebhookTestBase):
    @patch("apps.inbox.tasks.process_incoming_message.delay")
    def test_photo_uses_largest_file_and_caption(self, delay):
        response = self.client.post(
            reverse("channels_webhooks:telegram_webhook", args=[self.telegram.pk]),
            data=json.dumps(
                {
                    "update_id": 2001,
                    "message": {
                        "message_id": 61,
                        "chat": {"id": 777001, "title": "Mijoz"},
                        "from": {"id": 777001, "first_name": "Ali"},
                        "caption": "Mahsulot rasmi",
                        "photo": [
                            {"file_id": "small", "file_size": 10},
                            {"file_id": "large", "file_size": 1000},
                        ],
                    },
                }
            ),
            content_type="application/json",
            HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN="telegram-secret",
        )

        self.assertEqual(response.status_code, 200)
        message = Message.objects.get(external_id="61")
        self.assertEqual(message.media_type, "photo")
        self.assertEqual(message.media_file_id, "large")
        self.assertEqual(message.body, "Mahsulot rasmi")
        delay.assert_called_once()


@override_settings(META_APP_SECRET="meta-app-secret")
class MetaCallbackTests(ChannelWebhookTestBase):
    def test_data_deletion_removes_contact_and_disables_channel(self):
        contact = Contact.objects.create(
            workspace=self.workspace,
            name="Meta mijoz",
            instagram_id="meta-user-1",
        )
        conversation = Conversation.objects.create(
            workspace=self.workspace,
            channel=self.instagram,
            contact=contact,
            external_thread_id="meta-user-1",
        )

        response = self.client.post(
            reverse("channels_webhooks:meta_data_deletion"),
            {"signed_request": self._signed_request({"user_id": "meta-user-1"})},
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["confirmation_code"])
        self.assertEqual(Contact.objects.filter(pk=contact.pk).count(), 0)
        self.assertEqual(Conversation.objects.filter(pk=conversation.pk).count(), 0)
        self.instagram.refresh_from_db()
        self.assertEqual(self.instagram.status, ChannelConnection.Status.DISABLED)
        self.assertEqual(self.instagram.access_token, "")
        self.assertEqual(self.instagram.webhook_secret, "")

        deletion = MetaDeletionRequest.objects.get(meta_user_id="meta-user-1")
        self.assertEqual(deletion.status, MetaDeletionRequest.Status.COMPLETED)
        status_response = self.client.get(
            reverse(
                "channels_webhooks:meta_data_deletion_status",
                args=[body["confirmation_code"]],
            )
        )
        self.assertEqual(status_response.status_code, 200)
        self.assertEqual(status_response.json()["status"], "completed")

    def test_deauthorize_disables_channel(self):
        response = self.client.post(
            reverse("channels_webhooks:meta_deauthorize"),
            {"signed_request": self._signed_request({"user_id": "meta-user-1"})},
        )

        self.assertEqual(response.status_code, 200)
        self.instagram.refresh_from_db()
        self.assertEqual(self.instagram.status, ChannelConnection.Status.DISABLED)
        self.assertEqual(self.instagram.access_token, "")
        self.assertEqual(self.instagram.webhook_secret, "")

    def test_invalid_signed_request_is_rejected(self):
        response = self.client.post(
            reverse("channels_webhooks:meta_data_deletion"),
            {"signed_request": "invalid.signature"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(MetaDeletionRequest.objects.count(), 0)
