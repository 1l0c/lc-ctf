from django.db import models


class Comment(models.Model):
    author = models.CharField(max_length=40)
    body = models.TextField()
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]


class Secret(models.Model):
    """Holds the moderators-only value. Served only to an authenticated admin session."""

    value = models.TextField()
