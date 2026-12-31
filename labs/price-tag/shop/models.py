from django.db import models


class Product(models.Model):
    name = models.CharField(max_length=100)
    slug = models.SlugField(unique=True)
    description = models.TextField()
    price = models.PositiveIntegerField(help_text="Price in points")
    # Delivered to the buyer on the order confirmation (voucher code, download key...).
    reward = models.CharField(max_length=200)

    class Meta:
        ordering = ["price"]

    def __str__(self):
        return self.name


class Wallet(models.Model):
    """The visitor's points balance. The shop has a single customer."""

    balance = models.PositiveIntegerField()

    def __str__(self):
        return f"{self.balance} points"


class Order(models.Model):
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField()
    total = models.IntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Order #{self.pk}"
