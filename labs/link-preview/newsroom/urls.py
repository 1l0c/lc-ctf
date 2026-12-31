from django.urls import path

from . import views

app_name = "newsroom"

urlpatterns = [
    path("", views.index, name="index"),
    path("blog/", views.post_list, name="posts"),
    path("blog/<slug:slug>/", views.post_detail, name="post"),
    path("equipment/", views.equipment, name="equipment"),
]
