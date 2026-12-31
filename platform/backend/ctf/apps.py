"""App configuration for the CTF app."""

from django.apps import AppConfig


class CtfConfig(AppConfig):
    """The CTF platform app: models, services and management commands."""

    name = "ctf"
    verbose_name = "CTF"
