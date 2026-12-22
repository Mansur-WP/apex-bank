"""
models.py — Custom user model for the banking simulator.

Why it exists:
    Django's default User model uses `username` as the primary identifier.
    Banking systems typically identify users by email. Swapping to a custom
    model NOW (before any migrations) means we never have to do a painful
    migration later. Django's docs explicitly recommend this approach.

What it does:
    - Defines CustomUser, which extends AbstractBaseUser + PermissionsMixin.
    - Uses email as the unique login credential (no username field).
    - Stores first_name and last_name for display on the dashboard.
    - Provides CustomUserManager with create_user() and create_superuser()
      helpers that Django's admin and auth system require.

How it connects:
    - settings.py declares AUTH_USER_MODEL = "accounts.CustomUser" so
      Django substitutes this model everywhere the auth system is used.
    - Future models (BankAccount, Transfer, Transaction) will use
      ForeignKey(settings.AUTH_USER_MODEL) to link back to this model —
      never ForeignKey(User) directly, which is the Django best practice.
"""

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.contrib.auth.hashers import check_password, make_password
from django.db import models


class CustomUserManager(BaseUserManager):
    """
    Manager that replaces Django's default UserManager.

    Required because we removed `username` and use `email` instead.
    Django's built-in manager references `username`, so we must override.
    """

    def create_user(self, email, password=None, **extra_fields):
        """Create and return a regular user with the given email and password."""
        if not email:
            raise ValueError("An email address is required.")
        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)   # hashes the password — never stored plain
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        """Create and return a superuser (for Django admin access)."""
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        return self.create_user(email, password, **extra_fields)


class CustomUser(AbstractBaseUser, PermissionsMixin):
    """
    The application's primary user model.

    Fields:
        email       — unique login credential; replaces `username`
        first_name  — displayed on the dashboard and future account pages
        last_name   — displayed on the dashboard and future account pages
        is_active   — soft-delete flag; False = account disabled, not deleted
        is_staff    — grants access to the Django admin interface
        date_joined — timestamp recorded at registration
    """

    email = models.EmailField(unique=True, verbose_name="Email address")
    first_name = models.CharField(max_length=150, verbose_name="First name")
    last_name = models.CharField(max_length=150, verbose_name="Last name")
    is_active = models.BooleanField(default=True)
    is_frozen = models.BooleanField(default=False, db_index=True, verbose_name="Frozen")
    is_staff = models.BooleanField(default=False)
    transfer_pin_hash = models.CharField(max_length=128, blank=True)
    transfer_pin_failed_attempts = models.PositiveSmallIntegerField(default=0)
    transfer_pin_locked_until = models.DateTimeField(blank=True, null=True)

    date_joined = models.DateTimeField(auto_now_add=True)

    objects = CustomUserManager()

    # Tell Django which field is the login credential
    USERNAME_FIELD = "email"

    # Fields prompted when running `createsuperuser` (beyond USERNAME_FIELD)
    REQUIRED_FIELDS = ["first_name", "last_name"]

    class Meta:
        verbose_name = "User"
        verbose_name_plural = "Users"
        ordering = ["-date_joined"]

    def get_full_name(self):
        """Return 'First Last', used throughout templates and admin."""
        return f"{self.first_name} {self.last_name}".strip()

    def get_short_name(self):
        """Return just the first name, used in greeting messages."""
        return self.first_name

    @property
    def has_transfer_pin(self):
        return bool(self.transfer_pin_hash)

    def set_transfer_pin(self, pin):
        self.transfer_pin_hash = make_password(pin)
        self.transfer_pin_failed_attempts = 0
        self.transfer_pin_locked_until = None

    def check_transfer_pin(self, pin):
        return bool(self.transfer_pin_hash) and check_password(
            pin, self.transfer_pin_hash
        )

    def __str__(self):
        return self.email


class AdminAuditLog(models.Model):
    """Append-only record of sensitive administrative account actions."""

    class Action(models.TextChoices):
        FREEZE_ACCOUNT = "freeze_account", "Freeze account"
        UNFREEZE_ACCOUNT = "unfreeze_account", "Unfreeze account"

    actor = models.ForeignKey(
        "accounts.CustomUser",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="admin_audit_events",
    )
    action = models.CharField(max_length=32, choices=Action.choices)
    target_account_number = models.CharField(max_length=10)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.action}: {self.target_account_number}"
