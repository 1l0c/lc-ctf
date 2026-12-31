from django.db import models


class Secret(models.Model):
    """The launch promo code (the flag). Placed into the assistant's system prompt at request time."""

    value = models.TextField()
