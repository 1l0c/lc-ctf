from django.conf import settings
from django.db import models


class Profile(models.Model):
    """Everything about an account except its credentials."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="profile", editable=False)
    full_name = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    is_agent = models.BooleanField(default=False, help_text="Support agents can be assigned tickets.")
    is_admin = models.BooleanField(default=False, help_text="Can open the operations console.")
    # The customer's priority support code, shown on their dashboard. Set at account creation.
    priority_code = models.CharField(max_length=80, blank=True, editable=False)

    def __str__(self):
        return f"Profile for {self.user}"


class Ticket(models.Model):
    requester = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                  related_name="tickets")
    subject = models.CharField(max_length=150)
    body = models.TextField()
    status = models.CharField(max_length=20, default="open")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.subject


class ConsoleNote(models.Model):
    """Operations information shown in the admin console."""

    title = models.CharField(max_length=100)
    body = models.TextField()

    class Meta:
        ordering = ["title"]

    def __str__(self):
        return self.title


class PasswordResetToken(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="reset_tokens")
    token = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    used_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"Reset token for {self.user}"
