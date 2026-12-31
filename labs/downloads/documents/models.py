from django.db import models


class Document(models.Model):
    title = models.CharField(max_length=120)
    filename = models.CharField(max_length=100, help_text="File name in DOCUMENTS_DIR")
    description = models.CharField(max_length=200)
    updated = models.DateField()

    class Meta:
        ordering = ["title"]

    def __str__(self):
        return self.title
