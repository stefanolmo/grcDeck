from django.urls import path

from . import views

urlpatterns = [path("actions/<uuid:pk>/updates/", views.ActionUpdatesView.as_view())]
