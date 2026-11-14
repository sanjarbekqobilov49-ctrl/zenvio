from unittest.mock import patch

from django.test import TestCase

from apps.ai.services import handle_incoming_ai
from apps.billing.models import Plan
from apps.catalog.models import Product
from apps.channels.models import ChannelConnection
from apps.contacts.models import Contact
from apps.inbox.models import Conversation, Message
from apps.knowledge.models import KnowledgeDocument
from apps.usage.models import UsageRecord

from .utils import make_user, make_workspace


class MockAIBehaviourTests(TestCase):
    def setUp(self):
        Plan.objects.create(
            name="Free",
            slug="free",
            max_channels=5,
            max_contacts=100,
            monthly_ai_replies=100,
            trial_days=14,
        )
        self.user = make_user("ai-owner@example.com")
        self.workspace = make_workspace(self.user, "AI biznes")
        self.contact = Contact.objects.create(
            workspace=self.workspace, name="Aziza", telegram_id="555"
        )
        self.channel = ChannelConnection.objects.create(
            workspace=self.workspace,
            kind="telegram",
            name="AI bot",
            status="connected",
        )

    def _conversation(self):
        return Conversation.objects.create(
            workspace=self.workspace,
            channel=self.channel,
            contact=self.contact,
            external_thread_id="555",
            last_message_at=None,
        )

    def test_price_is_taken_from_catalog_not_invented(self):
        Product.objects.create(
            workspace=self.workspace, name="Atlas sumka", price=250000, description=""
        )
        conversation = self._conversation()
        with patch("apps.inbox.tasks.deliver_message_task.delay"):
            reply = handle_incoming_ai(conversation, "Atlas sumka narxi qancha?")

        self.assertIsNotNone(reply)
        self.assertEqual(reply.author_type, Message.AuthorType.AI)
        self.assertIn("250 000", reply.body)
        conversation.refresh_from_db()
        self.assertEqual(conversation.ai_mode, Conversation.AiMode.AUTO)
        self.assertTrue(
            UsageRecord.objects.filter(
                workspace=self.workspace, kind=UsageRecord.Kind.AI_REPLY
            ).exists()
        )

    def test_missing_price_hands_off_to_operator(self):
        Product.objects.create(
            workspace=self.workspace, name="Noma'lum sumka", price=None
        )
        conversation = self._conversation()
        with patch("apps.inbox.tasks.deliver_message_task.delay"):
            reply = handle_incoming_ai(conversation, "Noma'lum sumka narxi qancha?")

        self.assertIsNotNone(reply)
        self.assertIn("tekshirib", reply.body)
        conversation.refresh_from_db()
        self.assertEqual(conversation.ai_mode, Conversation.AiMode.HUMAN)
        self.assertEqual(conversation.status, Conversation.Status.PENDING)
        self.assertTrue(conversation.internal_notes.exists())

    def test_answer_comes_from_knowledge_base(self):
        KnowledgeDocument.objects.create(
            workspace=self.workspace,
            kind="delivery",
            title="Yetkazib berish",
            question="Qancha vaqtda yetkaziladi?",
            answer="Toshkentda 1 ish kuni ichida.",
        )
        conversation = self._conversation()
        with patch("apps.inbox.tasks.deliver_message_task.delay"):
            reply = handle_incoming_ai(
                conversation, "Yetkazib berish qancha vaqtda amalga oshadi?"
            )

        self.assertIsNotNone(reply)
        self.assertIn("1 ish kuni", reply.body)
        conversation.refresh_from_db()
        self.assertEqual(conversation.ai_mode, Conversation.AiMode.AUTO)

    def test_unknown_question_hands_off(self):
        conversation = self._conversation()
        with patch("apps.inbox.tasks.deliver_message_task.delay"):
            reply = handle_incoming_ai(conversation, "Kosmik kema qachon uchadi?")

        self.assertIsNotNone(reply)
        conversation.refresh_from_db()
        self.assertEqual(conversation.ai_mode, Conversation.AiMode.HUMAN)

    def test_operator_takeover_stops_ai_replies(self):
        conversation = self._conversation()
        conversation.take_by_operator(self.user)
        outbound_before = conversation.messages.filter(
            direction=Message.Direction.OUTBOUND
        ).count()

        reply = handle_incoming_ai(conversation, "Narxi qancha?")

        self.assertIsNone(reply)
        self.assertEqual(
            conversation.messages.filter(direction=Message.Direction.OUTBOUND).count(),
            outbound_before,
        )
        conversation.refresh_from_db()
        self.assertEqual(conversation.ai_mode, Conversation.AiMode.HUMAN)

    def test_ai_disabled_channel_does_not_reply(self):
        self.channel.is_ai_enabled = False
        self.channel.save(update_fields=["is_ai_enabled"])
        conversation = self._conversation()
        reply = handle_incoming_ai(conversation, "Salom")
        self.assertIsNone(reply)
