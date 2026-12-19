from django.urls import path

from . import views

urlpatterns = [
    path("supply/", views.SupplyListView.as_view()),
    path("calendar/", views.CalendarView.as_view()),
    path("portal-settings/", views.PortalSettingsView.as_view()),
    path("contracts/<uuid:pk>/overview/", views.ContractOverviewView.as_view()),
    path("organizations/<uuid:pk>/summary/", views.SupplierSummaryView.as_view()),
    path("assessments/<uuid:pk>/portal/", views.PortalInfoView.as_view()),
    path("assessments/<uuid:pk>/portal-resend/", views.PortalResendView.as_view()),
    path("assessments/<uuid:pk>/claim/", views.ClaimView.as_view()),
    path("assessments/<uuid:pk>/actions/", views.ActionsView.as_view()),
]
