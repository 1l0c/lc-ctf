from django.db import models


class Release(models.Model):
    title = models.CharField(max_length=120)
    team = models.CharField(max_length=40)
    summary = models.CharField(max_length=240)
    # Six letters from A to H, set by Communications. Blank until a release is embargoed.
    embargo_code = models.CharField(max_length=6, blank=True)
    published = models.DateField()

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.title


class Briefing(models.Model):
    """The embargoed announcement, shown to anyone who presents the embargo code."""

    text = models.CharField(max_length=200)

    def __str__(self):
        return self.text
