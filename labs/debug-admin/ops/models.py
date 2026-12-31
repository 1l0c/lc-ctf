from django.db import models


class OpsData(models.Model):
    """A small key/value store for the operations tooling.

    Holds the per-instance material the tooling needs: the operations notice shown on the
    landing page, the material used to sign export links, and the console's internal secret.
    """

    name = models.CharField(max_length=50, unique=True)
    value = models.TextField()

    def __str__(self):
        return self.name
