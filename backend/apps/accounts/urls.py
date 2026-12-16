from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("users", views.UserAdminViewSet, basename="user")

urlpatterns = [
    path("auth/config", views.AuthConfigView.as_view()),
    path("auth/login", views.LoginView.as_view()),
    path("auth/logout", views.LogoutView.as_view()),
    path("auth/me", views.MeView.as_view()),
    path("auth/password", views.PasswordChangeView.as_view()),
    path("auth/entra/login", views.EntraLoginView.as_view()),
    path("auth/entra/callback", views.EntraCallbackView.as_view()),
    path("admin/auth-settings", views.AuthSettingsView.as_view()),
    path("admin/auth-settings/test", views.AuthSettingsTestView.as_view()),
    path("directory/users", views.UserDirectoryView.as_view()),
    path("roles/", views.RoleView.as_view()),
    path("roles/<slug:key>/", views.RoleDetailView.as_view()),
    path("roles/<slug:key>/permissions/", views.RolePermissionsView.as_view()),
    path("", include(router.urls)),
]
