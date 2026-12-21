from django.urls import path

from . import views

urlpatterns = [
    path("audits/<uuid:pk>/overview/", views.OverviewView.as_view()),
    path("audits/<uuid:pk>/generate-checklist/", views.GenerateChecklistView.as_view()),
    path("audits/<uuid:pk>/export/", views.ExportView.as_view()),
    path("findings/<uuid:pk>/overview/", views.FindingOverviewView.as_view()),
    path("findings/<uuid:pk>/actions/", views.FindingActionsView.as_view()),
]
