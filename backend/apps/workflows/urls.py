from django.urls import path

from . import views

urlpatterns = [
    path("machines/", views.MachinesView.as_view()),
    path("machines/<str:entity>/", views.MachineView.as_view()),
    path("machines/<str:entity>/transitions/<path:key>/", views.TransitionView.as_view()),
    path("machines/<str:entity>/labels/", views.StateLabelsView.as_view()),
    path("machines/<str:entity>/history/", views.HistoryView.as_view()),
    path("export/", views.ExportView.as_view()),
    path("import/", views.ImportView.as_view()),
    path("labels/", views.LabelsView.as_view()),
]
