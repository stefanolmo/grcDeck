from django.urls import path

from . import views

urlpatterns = [
    path("deadlines/", views.DeadlinesView.as_view()),
    path("glpi/", views.GlpiSettingsView.as_view()),
    path("glpi/test/", views.GlpiTestView.as_view()),
    path("glpi/sync/", views.GlpiSyncView.as_view()),
    path("glpi/log/", views.GlpiLogView.as_view()),
    path("incidents/<uuid:pk>/overview/", views.OverviewView.as_view()),
    path("incidents/<uuid:pk>/actions/", views.ActionsView.as_view()),
    path("notifications/<uuid:pk>/register/", views.RegisterView.as_view()),
]
