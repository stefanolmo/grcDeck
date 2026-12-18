from django.urls import path, re_path

from . import views

urlpatterns = [
    path("profiles/", views.ProfilesView.as_view()),
    path("jobs/<uuid:pk>/confirm/", views.ConfirmView.as_view()),
    path("jobs/<uuid:pk>/report/", views.ReportView.as_view()),
    re_path(r"^(?P<key>[a-z_]+:[a-z0-9_]+)/export/$", views.ExportView.as_view()),
    re_path(r"^(?P<key>[a-z_]+:[a-z0-9_]+)/preview/$", views.PreviewView.as_view()),
]
