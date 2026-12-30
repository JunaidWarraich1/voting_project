from django.urls import include, path

from core import views

urlpatterns = [
    path("", views.home, name="home"),
    path("accounts/", include("accounts.urls")),
    path("polls/", include("polls.urls")),
]
