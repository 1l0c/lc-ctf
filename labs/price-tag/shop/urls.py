from django.urls import path

from . import views

app_name = "shop"

urlpatterns = [
    path("", views.index, name="index"),
    path("products/<slug:slug>/", views.product_detail, name="product"),
    path("products/<slug:slug>/buy/", views.buy, name="buy"),
    path("orders/<int:pk>/", views.order_detail, name="order"),
]
