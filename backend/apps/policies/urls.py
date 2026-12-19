from django.urls import path

from . import views

urlpatterns = [
    path("documents/<uuid:pk>/next-number/", views.NextNumberView.as_view()),
    path("documents/<uuid:pk>/compare/", views.CompareView.as_view()),
    path("documents/<uuid:pk>/distribution/", views.DistributionView.as_view()),
    path("versions/<uuid:pk>/publish/", views.PublishView.as_view()),
    path("my-acknowledgements/", views.MyAcknowledgementsView.as_view()),
    path("acknowledgements/<int:pk>/file/", views.AckFileView.as_view()),
    path("acknowledgements/<int:pk>/confirm/", views.AckConfirmView.as_view()),
]
