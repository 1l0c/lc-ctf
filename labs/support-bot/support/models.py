from django.db import models


class Note(models.Model):
    """A staff note. Each note belongs to one person (its owner)."""

    owner = models.CharField(max_length=50)
    title = models.CharField(max_length=120)
    body = models.TextField()

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.owner}: {self.title}"
