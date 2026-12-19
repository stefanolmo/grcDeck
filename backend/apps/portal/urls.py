from django.urls import path

from . import views

urlpatterns = [
    path("access/<str:token>/", views.StateView.as_view()),
    path("access/<str:token>/code/", views.CodeView.as_view()),
    path("access/<str:token>/verify/", views.VerifyView.as_view()),
    path("q/", views.FormView.as_view()),
    path("q/submit/", views.SubmitView.as_view()),
    path("q/files/", views.UploadView.as_view()),
    path("q/files/<uuid:pk>/", views.DownloadView.as_view()),
    path("q/logout/", views.LogoutView.as_view()),
]
