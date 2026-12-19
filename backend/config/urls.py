import importlib.util

from django.conf import settings
from django.contrib import admin
from django.urls import include, path

from apps.core.views import health

admin.site.site_header = admin.site.site_title = "GRaCe"
admin.site.index_title = "Governance · Risk · Compliance"

api_patterns = [
    path("", include("apps.core.urls")),
    path("", include("apps.accounts.urls")),
    path("", include("apps.entities.urls")),
    path("catalogs/", include("apps.catalogs.urls")),
    path("importexport/", include("apps.importexport.urls")),
    path("jobs/", include("apps.jobs.urls")),
    path("notifications/", include("apps.notifications.urls")),
    path("questionnaires/", include("apps.questionnaires.urls")),
    path("portal/", include("apps.portal.urls")),
    path("dashboard/", include("apps.dashboard.urls")),
]
# Ogni modulo attivo che espone ``urls.py`` viene montato su /api/<modulo>/
for app in settings.SECTION_APPS:
    if importlib.util.find_spec(f"{app}.urls"):
        api_patterns.append(path(f"{app.split('.')[-1]}/", include(f"{app}.urls")))

urlpatterns = [
    path("health", health),
    path("api/", include(api_patterns)),
    path("django-admin/", admin.site.urls),
]
