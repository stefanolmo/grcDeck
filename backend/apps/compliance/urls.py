from django.urls import path

from . import views

urlpatterns = [
    path("tree/", views.TreeView.as_view()),
    path("ict-assets/", views.IctView.as_view()),
    path("procedures/", views.ProceduresView.as_view()),
    path("mitigation/", views.MitigationMatrixView.as_view()),
    path("mitigation/<uuid:pk>/", views.SystemMitigationView.as_view()),
    path("requirements/<uuid:pk>/risks/", views.RequirementRisksView.as_view()),
    path("requirements/<uuid:pk>/attuazione/", views.AttuazioneView.as_view()),
    path("requirements/<uuid:pk>/actions/", views.CreateActionView.as_view()),
    path("requirement-statuses/<uuid:pk>/exceptions/", views.ExceptionsView.as_view()),
]
