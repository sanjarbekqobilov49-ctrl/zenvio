from datetime import timedelta

from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone

from .models import Workspace, WorkspaceMembership


@receiver(post_save, sender=Workspace)
def provision_workspace(sender, instance, created, **kwargs):
    if not created:
        return

    WorkspaceMembership.objects.get_or_create(
        workspace=instance,
        user=instance.owner,
        defaults={"role": WorkspaceMembership.Role.OWNER, "is_active": True},
    )

    try:
        from apps.ai.models import AISettings

        AISettings.objects.get_or_create(workspace=instance)
    except Exception:
        pass

    try:
        from apps.billing.models import Plan, Subscription

        if Subscription.objects.filter(workspace__owner=instance.owner).exclude(
            workspace=instance
        ).exists():
            return
        plan = Plan.objects.filter(slug="free", is_active=True).first()
        if plan is not None:
            now = timezone.now()
            Subscription.objects.get_or_create(
                workspace=instance,
                status=Subscription.Status.TRIAL,
                defaults={
                    "plan": plan,
                    "started_at": now,
                    "trial_end": now + timedelta(days=max(plan.trial_days, 1)),
                    "current_period_end": now + timedelta(days=max(plan.trial_days, 1)),
                },
            )
    except Exception:
        pass
