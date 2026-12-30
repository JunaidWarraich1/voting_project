from django.urls import path

from polls import views

urlpatterns = [
    path("new/", views.create, name="poll-create"),
    path("<slug:slug>/", views.detail, name="poll-detail"),
    path("<slug:slug>/vote/", views.vote, name="poll-vote"),
    path("<slug:slug>/results/", views.live_results, name="poll-results"),
    path("<slug:slug>/edit/", views.edit, name="poll-edit"),
    path("<slug:slug>/close/", views.close, name="poll-close"),
    path("<slug:slug>/delete/", views.delete, name="poll-delete"),
    path("<slug:slug>/embed/", views.embed, name="poll-embed"),
]
