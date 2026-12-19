from django.urls import path

from . import views

urlpatterns = [
    path("templates/<uuid:pk>/export/", views.ExportView.as_view()),
    path("import/", views.ImportView.as_view()),
    path("versions/<uuid:pk>/evaluate/", views.EvaluateView.as_view()),
    path("responses/<uuid:pk>/form/", views.FormView.as_view()),
]
