from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from apps.core import views as core_views

urlpatterns = [
    path("django-admin/", admin.site.urls),
    path("robots.txt", core_views.robots_txt, name="robots_txt"),
    path("sitemap.xml", core_views.sitemap_xml, name="sitemap_xml"),
    path("", include("apps.core.urls_public")),
    path("accounts/", include("apps.accounts.urls")),
    path("app/", include("apps.core.urls_app")),
    path("app/inbox/", include("apps.inbox.urls")),
    path("app/contacts/", include("apps.contacts.urls")),
    path("app/catalog/", include("apps.catalog.urls")),
    path("app/knowledge/", include("apps.knowledge.urls")),
    path("app/ai/", include("apps.ai.urls")),
    path("app/channels/", include("apps.channels.app_urls")),
    path("app/automation/", include("apps.automation.urls")),
    path("app/orders/", include("apps.orders.urls")),
    path("app/billing/", include("apps.billing.urls")),
    path("app/workspace/", include("apps.workspaces.urls")),
    path("app/notifications/", include("apps.notifications.urls")),
    path("studio/", include("apps.platform_admin.urls")),
    path("api/v1/", include("apps.core.urls_api")),
    path("webhooks/", include("apps.channels.urls")),
    path("billing/webhooks/", include("apps.billing.webhook_urls")),
]

handler403 = "apps.core.views.error_403"
handler404 = "apps.core.views.error_404"
handler500 = "apps.core.views.error_500"

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
