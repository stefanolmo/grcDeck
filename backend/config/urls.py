import importlib.util

from django.conf import settings
from django.contrib import admin
from django.urls import include, path

from apps.core.views import health

api_patterns = [
    path("", include("apps.core.urls")),
    path("", include("apps.accounts.urls")),
    path("", include("apps.entities.urls")),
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
