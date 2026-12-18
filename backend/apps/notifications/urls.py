from django.urls import path

from . import views

urlpatterns = [
    path("", views.NotificationListView.as_view()),
    path("read/", views.NotificationReadView.as_view()),
    path("preferences/", views.PreferencesView.as_view()),
    path("admin/smtp/", views.SmtpView.as_view()),
    path("admin/smtp/test/", views.SmtpTestView.as_view()),
    path("admin/smtp/diagnose/", views.SmtpDiagnoseView.as_view()),
    path("admin/settings/", views.SettingsView.as_view()),
]
