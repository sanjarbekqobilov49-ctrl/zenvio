from django.test import TestCase

from apps.audit.models import BackgroundTaskRecord
from apps.automation.models import AutomationRule
from apps.billing.models import Plan
from apps.catalog.models import Product
from apps.channels.models import ChannelConnection
from apps.contacts.models import Contact
from apps.inbox.models import Conversation, Message
from apps.inbox.tasks import process_incoming_message

from .utils import make_user, make_workspace


class IncomingMessageTaskTests(TestCase):
    def setUp(self):
        Plan.objects.create(
            name="Free",
            slug="free",
            max_channels=5,
            max_contacts=100,
            monthly_ai_replies=100,
            trial_days=14,
        )
        self.user = make_user("task@example.com")
        self.workspace = make_workspace(self.user, "Task biznes")
        self.contact = Contact.objects.create(
            workspace=self.workspace, name="Task mijoz", telegram_id="777"
        )
        self.channel = ChannelConnection.objects.create(
            workspace=self.workspace,
            kind="telegram",
            name="Task bot",
            status="connected",
        )
        self.conversation = Conversation.objects.create(
            workspace=self.workspace,
            channel=self.channel,
            contact=self.contact,
            external_thread_id="777",
        )
        self.message = Message.objects.create(
            conversation=self.conversation,
            direction=Message.Direction.INBOUND,
            author_type=Message.AuthorType.CONTACT,
            body="Task sumka narxi qancha?",
        )
        Product.objects.create(
            workspace=self.workspace, name="Task sumka", price=125000
        )

    def test_task_creates_ai_reply_and_usage(self):
        process_incoming_message(
            str(self.conversation.pk), str(self.message.pk), True
        )

        replies = self.conversation.messages.filter(
            direction=Message.Direction.OUTBOUND
        )
        self.assertEqual(replies.count(), 1)
        self.assertEqual(replies.first().author_type, Message.AuthorType.AI)
        self.assertIn("125 000", replies.first().body)
        self.assertTrue(
            BackgroundTaskRecord.objects.filter(
                name="inbox.process_incoming_message",
                status=BackgroundTaskRecord.Status.SUCCESS,
            ).exists()
        )

    def test_automation_message_prevents_duplicate_ai_reply(self):
        AutomationRule.objects.create(
            workspace=self.workspace,
            name="Salomlashish",
            trigger=AutomationRule.Trigger.NEW_CONVERSATION,
            action=AutomationRule.Action.SEND_MESSAGE,
            message="Assalomu alaykum!",
            is_active=True,
        )

        process_incoming_message(
            str(self.conversation.pk), str(self.message.pk), True
        )

        replies = self.conversation.messages.filter(
            direction=Message.Direction.OUTBOUND
        )
        self.assertEqual(replies.count(), 1)
        self.assertEqual(replies.first().author_type, Message.AuthorType.SYSTEM)
        self.assertEqual(replies.first().body, "Assalomu alaykum!")
