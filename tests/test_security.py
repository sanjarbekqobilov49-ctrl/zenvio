from django.test import TestCase
from django.urls import reverse

from apps.catalog.models import Product
from apps.contacts.models import Contact
from apps.inbox.models import Conversation
from apps.workspaces.models import WorkspaceMembership

from .utils import add_member, login_with_workspace, make_user, make_workspace


class WorkspaceIsolationTests(TestCase):
    def setUp(self):
        self.owner = make_user("owner@example.com")
        self.other = make_user("other@example.com")
        self.workspace = make_workspace(self.owner, "Mening biznesim")
        self.other_workspace = make_workspace(self.other, "Begona biznes")

        self.contact = Contact.objects.create(
            workspace=self.workspace, name="Mening mijozim"
        )
        self.other_contact = Contact.objects.create(
            workspace=self.other_workspace, name="Begona mijoz"
        )
        self.product = Product.objects.create(
            workspace=self.workspace, name="Mening mahsulotim", price=1000
        )
        self.other_product = Product.objects.create(
            workspace=self.other_workspace, name="Begona mahsulot", price=2000
        )

        login_with_workspace(self.client, self.owner, self.workspace)

    def test_contact_list_only_contains_current_workspace(self):
        response = self.client.get(reverse("contacts:list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Mening mijozim")
        self.assertNotContains(response, "Begona mijoz")

    def test_cannot_open_other_workspace_contact(self):
        response = self.client.get(
            reverse("contacts:detail", args=[self.other_contact.pk])
        )
        self.assertEqual(response.status_code, 404)

    def test_cannot_edit_or_delete_other_workspace_contact(self):
        response = self.client.get(
            reverse("contacts:edit", args=[self.other_contact.pk])
        )
        self.assertEqual(response.status_code, 404)
        response = self.client.post(
            reverse("contacts:delete", args=[self.other_contact.pk])
        )
        self.assertEqual(response.status_code, 404)
        self.assertTrue(Contact.objects.filter(pk=self.other_contact.pk).exists())

    def test_cannot_open_other_workspace_product(self):
        response = self.client.get(
            reverse("catalog:edit", args=[self.other_product.pk])
        )
        self.assertEqual(response.status_code, 404)

    def test_inbox_only_contains_current_workspace(self):
        from apps.channels.models import ChannelConnection

        channel = ChannelConnection.objects.create(
            workspace=self.workspace, kind="telegram", name="Bot"
        )
        other_channel = ChannelConnection.objects.create(
            workspace=self.other_workspace, kind="telegram", name="Begona bot"
        )
        conversation = Conversation.objects.create(
            workspace=self.workspace,
            channel=channel,
            contact=self.contact,
            external_thread_id="1",
        )
        other_conversation = Conversation.objects.create(
            workspace=self.other_workspace,
            channel=other_channel,
            contact=self.other_contact,
            external_thread_id="2",
        )
        response = self.client.get(reverse("inbox:list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, conversation.contact.display_name)
        self.assertNotContains(response, other_conversation.contact.display_name)

        response = self.client.get(
            reverse("inbox:detail", args=[other_conversation.pk])
        )
        self.assertEqual(response.status_code, 404)


class RolePermissionTests(TestCase):
    def setUp(self):
        self.owner = make_user("owner-role@example.com")
        self.workspace = make_workspace(self.owner, "Rollar biznesi")

        self.operator = make_user("operator@example.com")
        add_member(self.workspace, self.operator, WorkspaceMembership.Role.OPERATOR)

        self.viewer = make_user("viewer@example.com")
        add_member(self.workspace, self.viewer, WorkspaceMembership.Role.VIEWER)

    def test_operator_cannot_open_team_management(self):
        login_with_workspace(self.client, self.operator, self.workspace)
        response = self.client.get(reverse("workspaces:team"))
        self.assertEqual(response.status_code, 403)

    def test_operator_can_open_inbox(self):
        login_with_workspace(self.client, self.operator, self.workspace)
        response = self.client.get(reverse("inbox:list"))
        self.assertEqual(response.status_code, 200)

    def test_operator_cannot_change_workspace_settings(self):
        login_with_workspace(self.client, self.operator, self.workspace)
        response = self.client.post(
            reverse("workspaces:settings"),
            {"name": "O'g'irlangan nom", "timezone": "Asia/Tashkent"},
        )
        self.assertEqual(response.status_code, 302)
        self.workspace.refresh_from_db()
        self.assertEqual(self.workspace.name, "Rollar biznesi")

    def test_viewer_cannot_create_contact(self):
        login_with_workspace(self.client, self.viewer, self.workspace)
        response = self.client.post(
            reverse("contacts:create"),
            {"name": "Ruxsatsiz kontakt", "phone": ""},
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Contact.objects.filter(name="Ruxsatsiz kontakt").exists())
