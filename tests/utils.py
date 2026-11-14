from apps.accounts.models import User
from apps.workspaces.models import Workspace, WorkspaceMembership


def make_user(email, full_name="Test User", password="ZenvioTest123!"):
    return User.objects.create_user(email=email, password=password, full_name=full_name)


def make_workspace(owner, name="Test workspace"):
    return Workspace.objects.create(name=name, owner=owner)


def login_with_workspace(client, user, workspace):
    client.force_login(user)
    session = client.session
    session["workspace_id"] = str(workspace.pk)
    session.save()
    return client


def add_member(workspace, user, role):
    return WorkspaceMembership.objects.create(
        workspace=workspace, user=user, role=role, is_active=True
    )
