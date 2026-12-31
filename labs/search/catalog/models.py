from django.db import models


class Product(models.Model):
    name = models.CharField(max_length=100)
    category = models.CharField(max_length=50)
    price = models.PositiveIntegerField(help_text="Price in euros")

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class GiftCard(models.Model):
    """Gift cards for the checkout (not live yet)."""

    code = models.CharField(max_length=64, unique=True)
    balance = models.PositiveIntegerField(help_text="Balance in euros")
    issued_to = models.CharField(max_length=100)

    def __str__(self):
        return self.code
