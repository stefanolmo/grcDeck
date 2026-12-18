from django.urls import path

from apps.compliance import views

urlpatterns = [path("scenarios/<uuid:pk>/requirements/", views.ScenarioRequirementsView.as_view())]
