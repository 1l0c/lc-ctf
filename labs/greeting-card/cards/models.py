from django.db import models


class Campaign(models.Model):
    """The current rewards campaign. The reward code is printed on redeemed vouchers."""

    name = models.CharField(max_length=100)
    reward_code = models.CharField(max_length=200)

    def __str__(self):
        return self.name
