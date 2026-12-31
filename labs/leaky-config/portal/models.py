from django.db import models


class Account(models.Model):
    """A portal login. The access level is stored as a role string."""

    username = models.CharField(max_length=50, unique=True)
    password = models.CharField(max_length=256)  # hashed with Django's password hashers
    role = models.CharField(max_length=20)

    def __str__(self):
        return self.username


class Secret(models.Model):
    """An operations secret shown on the admin console."""

    label = models.CharField(max_length=100)
    value = models.TextField()

    def __str__(self):
        return self.label
