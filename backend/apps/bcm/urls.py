from django.urls import path

from . import views

urlpatterns = [
    path("systems/<uuid:pk>/bia/", views.SystemBiaView.as_view()),
    path("activities/hierarchy-report/", views.HierarchyReportView.as_view()),
    path("activities/macro-areas/export/", views.MacroAreasExportView.as_view()),
    path("campaigns/<uuid:pk>/overview/", views.CampaignOverviewView.as_view()),
    path("campaigns/<uuid:pk>/activities/", views.CampaignActivitiesView.as_view()),
    path("campaigns/<uuid:pk>/systems/", views.CampaignSystemsView.as_view()),
    path("campaigns/<uuid:pk>/coherence/", views.CampaignCoherenceView.as_view()),
    path("campaigns/<uuid:pk>/export/", views.CampaignExportView.as_view()),
    path("records/<uuid:pk>/preview/", views.RecordPreviewView.as_view()),
    path("records/<uuid:pk>/system-suggestions/", views.RecordSystemsSuggestionView.as_view()),
    path("coherence/", views.CoherenceView.as_view()),
    path("dependencies/<str:kind>/<uuid:pk>/", views.DependenciesView.as_view()),
]
