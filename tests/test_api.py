from django.test import TestCase

from apps.channels.models import ChannelConnection
from apps.contacts.models import Contact
from apps.inbox.models import Conversation
from apps.workspaces.models import WorkspaceMembership

from .utils import login_with_workspace, make_user, make_workspace


class ApiAccessTests(TestCase):
    def setUp(self):
        self.user = make_user("api@example.com")
        self.workspace = make_workspace(self.user, "API biznes")
        self.contact = Contact.objects.create(
            workspace=self.workspace, name="API mijoz"
        )
        self.channel = ChannelConnection.objects.create(
            workspace=self.workspace, kind="telegram", name="API bot"
        )
        self.conversation = Conversation.objects.create(
            workspace=self.workspace,
            channel=self.channel,
            contact=self.contact,
            external_thread_id="api-thread",
        )

        self.other_user = make_user("api-other@example.com")
        self.other_workspace = make_workspace(self.other_user, "API begona")
        self.other_channel = ChannelConnection.objects.create(
            workspace=self.other_workspace, kind="telegram", name="Begona bot"
        )
        self.other_conversation = Conversation.objects.create(
            workspace=self.other_workspace,
            channel=self.other_channel,
            external_thread_id="other-thread",
        )

    def test_health_endpoint_is_public(self):
        response = self.client.get("/api/v1/health/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")

    def test_conversations_require_authentication(self):
        response = self.client.get("/api/v1/conversations/")
        self.assertIn(response.status_code, (401, 403))

    def test_conversations_are_scoped_to_active_workspace(self):
        login_with_workspace(self.client, self.user, self.workspace)
        response = self.client.get("/api/v1/conversations/")
        self.assertEqual(response.status_code, 200)
        results = response.json()["results"]
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["id"], str(self.conversation.pk))

    def test_other_workspace_conversation_returns_404(self):
        login_with_workspace(self.client, self.user, self.workspace)
        response = self.client.get(
            f"/api/v1/conversations/{self.other_conversation.pk}/"
        )
        self.assertEqual(response.status_code, 404)

    def test_viewer_cannot_send_message_via_api(self):
        viewer = make_user("api-viewer@example.com")
        WorkspaceMembership.objects.create(
            workspace=self.workspace,
            user=viewer,
            role=WorkspaceMembership.Role.VIEWER,
        )
        login_with_workspace(self.client, viewer, self.workspace)
        response = self.client.post(
            f"/api/v1/conversations/{self.conversation.pk}/messages/",
            data={"body": "Ruxsatsiz xabar"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)
