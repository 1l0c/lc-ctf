from django.db import models


class Secret(models.Model):
    """The staff dashboard banner. The shop has a single flag value, shown to admins."""

    flag = models.CharField(max_length=100)

    def __str__(self):
        return "secret"
