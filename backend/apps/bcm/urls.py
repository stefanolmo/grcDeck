from django.urls import path

from . import views

urlpatterns = [
    path("systems/<uuid:pk>/bia/", views.SystemBiaView.as_view()),
    path("activities/hierarchy-report/", views.HierarchyReportView.as_view()),
]
