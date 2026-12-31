from django.db import models


class AdminNote(models.Model):
    """A note shown only on the admin console."""

    label = models.CharField(max_length=100)
    value = models.TextField()

    def __str__(self):
        return self.label
