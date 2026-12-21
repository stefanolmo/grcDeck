from django.urls import path

from . import views

urlpatterns = [
    path("processing/<uuid:pk>/checks/", views.ChecksView.as_view()),
    path("dpias/<uuid:pk>/overview/", views.DpiaOverviewView.as_view()),
    path("dpias/<uuid:pk>/questionnaire/", views.DpiaQuestionnaireView.as_view()),
    path("dpias/<uuid:pk>/actions/", views.DpiaActionsView.as_view()),
    path("breach-register/export/", views.BreachRegisterExportView.as_view()),
    path("breaches/<uuid:pk>/overview/", views.BreachOverviewView.as_view()),
    path("requests/<uuid:pk>/extend/", views.RequestExtendView.as_view()),
]
