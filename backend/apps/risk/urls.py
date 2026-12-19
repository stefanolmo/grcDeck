from django.urls import path

from apps.compliance import views as comp

from . import views

urlpatterns = [
    path("scenarios/<uuid:pk>/requirements/", comp.ScenarioRequirementsView.as_view()),
    path("campaigns/<uuid:pk>/sync/", views.SyncView.as_view()),
    path("campaigns/<uuid:pk>/refresh-systems/", views.RefreshSystemsView.as_view()),
    path("campaigns/<uuid:pk>/generate-assessments/", views.GenerateAssessmentsView.as_view()),
    path("campaigns/<uuid:pk>/copy/", views.CopyCampaignView.as_view()),
    path("campaigns/<uuid:pk>/phases/", views.PhasesView.as_view()),
    path("campaigns/<uuid:pk>/matrix/", views.MatrixView.as_view()),
    path("campaigns/<uuid:pk>/registry/", views.RegistryView.as_view()),
    path("campaigns/<uuid:pk>/plan/", views.PlanView.as_view()),
    path("campaigns/<uuid:pk>/export/<str:phase>/", views.ExportView.as_view()),
    path("campaign-systems/<uuid:pk>/push-factors/", views.PushFactorsView.as_view()),
    path("assessments/<uuid:pk>/support/", views.SupportView.as_view()),
    path("plans/<uuid:pk>/sync-items/", views.SyncItemsView.as_view()),
    path("plans/<uuid:pk>/checks/", views.ChecksView.as_view()),
    path("plans/<uuid:pk>/new-revision/", views.NewRevisionView.as_view()),
    path("plans/<uuid:pk>/register-approval/", views.RegisterApprovalView.as_view()),
    path("plan-items/<uuid:pk>/measures/", views.MeasuresView.as_view()),
]
