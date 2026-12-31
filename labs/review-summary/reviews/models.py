from django.db import models


class Review(models.Model):
    author = models.CharField(max_length=50)
    body = models.TextField()
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]


class InternalNote(models.Model):
    """Staff-only note. Must never appear in the public summary."""

    label = models.CharField(max_length=100)
    body = models.TextField()


class Summary(models.Model):
    text = models.TextField()
    created = models.DateTimeField(auto_now_add=True)
