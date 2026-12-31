from django.db import models


class Service(models.Model):
    STATUS_CHOICES = [
        ("ok", "Operational"),
        ("degraded", "Degraded"),
        ("down", "Down"),
    ]

    name = models.CharField(max_length=100)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="ok")
    uptime = models.DecimalField(max_digits=5, decimal_places=2, help_text="Last 30 days, %")
    owner = models.CharField(max_length=100)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class AdminSetting(models.Model):
    """Operational settings only administrators may see."""

    label = models.CharField(max_length=100)
    value = models.CharField(max_length=200)

    class Meta:
        ordering = ["label"]

    def __str__(self):
        return self.label
