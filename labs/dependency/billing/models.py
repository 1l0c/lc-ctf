from django.db import models


class Account(models.Model):
    """A billing-portal login. Access level is stored as a role string."""

    username = models.CharField(max_length=50, unique=True)
    password = models.CharField(max_length=256)  # hashed with Django's password hashers
    role = models.CharField(max_length=20)  # "viewer" or "admin"

    def __str__(self):
        return self.username


class Secret(models.Model):
    """A billing secret shown only to administrators."""

    label = models.CharField(max_length=100)
    value = models.TextField()

    def __str__(self):
        return self.label
