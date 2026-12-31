from django.conf import settings
from django.db import models


class Profile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    # Shown once to the owner after a successful password reset.
    recovery_code = models.CharField(max_length=200)

    def __str__(self):
        return f"Profile of {self.user}"


class ResetRequest(models.Model):
    """One row per password reset requested through the portal."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    requested_at = models.DateTimeField()

    class Meta:
        ordering = ["-requested_at"]

    def __str__(self):
        return f"Reset request #{self.pk}"
