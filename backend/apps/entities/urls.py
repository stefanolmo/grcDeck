from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("custom-fields", views.CustomFieldDefinitionViewSet, basename="customfield")
router.register(
    "connection-definitions", views.ConnectionDefinitionViewSet, basename="connectiondef"
)
for spec, viewset in views.get_viewsets():
    router.register(f"{spec.module}/{spec.plural}", viewset, basename=f"entity-{spec.key}")
    for alias in (
        spec.aliases
    ):  # stessa API sotto un altro segmento (compatibilità dopo una ridenominazione)
        router.register(f"{spec.module}/{alias}", viewset, basename=f"entity-{spec.key}-{alias}")

urlpatterns = [
    path("meta", views.MetaView.as_view()),
    path("search", views.GlobalSearchView.as_view()),
    path("files/", views.FileUploadView.as_view()),
    path("files/<uuid:pk>/download", views.FileDownloadView.as_view()),
    *router.urls,
]
