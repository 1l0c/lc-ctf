from django.db import models


class Vault(models.Model):
    """The single admin account, protected by a numeric PIN."""

    username = models.CharField(max_length=50)
    pin = models.CharField(max_length=10)
    flag = models.TextField()

    def __str__(self):
        return self.username
