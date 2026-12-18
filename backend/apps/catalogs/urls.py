from django.urls import path

from . import views

urlpatterns = [
    path("", views.CatalogIndexView.as_view()),
    path("<slug:key>/", views.CatalogItemsView.as_view()),
    path("<slug:key>/<uuid:pk>/", views.CatalogItemView.as_view()),
]
