from django.db import models


class SiteSetting(models.Model):
    """Configuration values shown to administrators on the console."""

    name = models.CharField(max_length=50, unique=True)
    value = models.CharField(max_length=200)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name
