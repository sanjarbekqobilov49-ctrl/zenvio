from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User
from apps.billing.models import Plan
from apps.workspaces.models import Workspace, WorkspaceMembership

from .utils import login_with_workspace, make_user, make_workspace


class RegistrationTests(TestCase):
    def setUp(self):
        Plan.objects.create(
            name="Free",
            slug="free",
            trial_days=14,
            monthly_ai_replies=100,
            max_channels=2,
            max_contacts=100,
        )

    def test_registration_creates_owner_workspace_and_trial(self):
        response = self.client.post(
            reverse("accounts:register"),
            {
                "full_name": "Yangi Foydalanuvchi",
                "email": "yangi@example.com",
                "phone": "+998901234567",
                "workspace_name": "Yangi biznes",
                "password1": "ZenvioTest123!",
                "password2": "ZenvioTest123!",
            },
        )

        self.assertEqual(response.status_code, 302)
        user = User.objects.get(email="yangi@example.com")
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)
        workspace = Workspace.objects.get(owner=user)
        self.assertEqual(workspace.name, "Yangi biznes")
        membership = workspace.membership_for(user)
        self.assertEqual(membership.role, WorkspaceMembership.Role.OWNER)
        self.assertIsNotNone(workspace.active_subscription)
        self.assertEqual(
            workspace.active_subscription.status,
            workspace.active_subscription.Status.TRIAL,
        )

    def test_duplicate_email_is_rejected(self):
        make_user("band@example.com")
        response = self.client.post(
            reverse("accounts:register"),
            {
                "full_name": "Band",
                "email": "band@example.com",
                "workspace_name": "Band biznes",
                "password1": "ZenvioTest123!",
                "password2": "ZenvioTest123!",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(User.objects.filter(email="band@example.com").count(), 1)

    def test_password_mismatch_is_rejected(self):
        response = self.client.post(
            reverse("accounts:register"),
            {
                "full_name": "Xato",
                "email": "xato@example.com",
                "workspace_name": "Xato biznes",
                "password1": "ZenvioTest123!",
                "password2": "BoshqaParol123!",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(email="xato@example.com").exists())


class PasswordResetTests(TestCase):
    def test_password_reset_page_is_public(self):
        response = self.client.get(reverse("accounts:password_reset"))
        self.assertEqual(response.status_code, 200)


class AccessControlTests(TestCase):
    def setUp(self):
        self.user = make_user("nazorat@example.com")
        self.workspace = make_workspace(self.user, "Nazorat biznes")

    def test_anonymous_user_is_redirected_to_login(self):
        response = self.client.get(reverse("app:dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)

    def test_session_tampering_does_not_grant_workspace_access(self):
        from apps.contacts.models import Contact

        private_contact = Contact.objects.create(
            workspace=self.workspace, name="Maxfiy mijoz"
        )
        intruder = make_user("intruder@example.com")
        intruder_workspace = make_workspace(intruder, "Begona biznes")
        login_with_workspace(self.client, intruder, intruder_workspace)

        session = self.client.session
        session["workspace_id"] = str(self.workspace.pk)
        session.save()

        response = self.client.get(
            reverse("contacts:detail", args=[private_contact.pk])
        )
        self.assertEqual(response.status_code, 404)
        response = self.client.get(reverse("app:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Begona biznes")
        self.assertNotContains(response, "Maxfiy mijoz")
