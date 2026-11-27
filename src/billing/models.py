import datetime
import re
import uuid
from collections.abc import Collection
from datetime import date, time, timedelta
from decimal import Decimal
from typing import Any, cast

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, validate_email
from django.db import models, transaction
from django.db.models import F
from django.db.models.functions import Round
from django.utils import timezone

from .push_endpoints import PUSH_ENDPOINT_ERROR, is_allowed_push_endpoint


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class FirstAdminBootstrapLock(models.Model):
    """Provide a durable row that serializes first-admin creation."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)

    class Meta:
        verbose_name = "Sperre für Ersteinrichtung"
        verbose_name_plural = "Sperre für Ersteinrichtung"

    def save(self, *args: Any, **kwargs: Any) -> None:
        self.pk = 1
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return "Sperre für Ersteinrichtung"


class LocalSeedOwnership(models.Model):
    """Mark one row as owned by a named deterministic local seed."""

    seed_key = models.CharField(max_length=80)
    model_label = models.CharField(max_length=120)
    object_id = models.CharField(max_length=64)

    def __str__(self) -> str:
        return f"{self.seed_key}: {self.model_label}/{self.object_id}"

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["seed_key", "model_label", "object_id"], name="unique_local_seed_owner")
        ]


class EmailConfiguration(TimeStampedModel):
    """Store the singleton SMTP configuration managed by administrators."""

    class Security(models.TextChoices):
        STARTTLS = "starttls", "STARTTLS"
        SSL = "ssl", "SSL/TLS"

    enabled = models.BooleanField(default=False)
    host = models.CharField(max_length=255, blank=True)
    port = models.PositiveIntegerField(default=587)
    username = models.CharField(max_length=254, blank=True)
    password_encrypted = models.TextField(blank=True)
    security = models.CharField(max_length=20, choices=Security.choices, default=Security.STARTTLS)
    from_name = models.CharField(max_length=160, blank=True)
    from_email = models.EmailField(blank=True)
    reply_to = models.EmailField(blank=True)
    timeout = models.PositiveSmallIntegerField(default=10)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_email_configurations",
    )
    last_tested_at = models.DateTimeField(null=True, blank=True)
    last_tested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tested_email_configurations",
    )

    class Meta:
        verbose_name = "E-Mail-Konfiguration"
        verbose_name_plural = "E-Mail-Konfigurationen"

    @classmethod
    def load(cls) -> "EmailConfiguration":
        configuration, _created = cls.objects.get_or_create(pk=1)
        return configuration

    def save(self, *args, **kwargs):
        self.pk = 1
        return super().save(*args, **kwargs)

    def set_password(self, password: str) -> None:
        """Replace the encrypted SMTP password."""
        from .email_credentials import encrypt_email_password

        self.password_encrypted = encrypt_email_password(password)

    def get_password(self) -> str:
        """Return the decrypted SMTP password."""
        from .email_credentials import decrypt_email_password

        return decrypt_email_password(self.password_encrypted)

    def __str__(self) -> str:
        return self.from_email or "E-Mail-Versand"


class LegalPageContent(TimeStampedModel):
    """Store the two global legal pages as administrator-managed plain text."""

    imprint_text = models.TextField(blank=True, verbose_name="Impressum")
    privacy_text = models.TextField(blank=True, verbose_name="Datenschutz")

    class Meta:
        verbose_name = "Rechtliche Seiten"
        verbose_name_plural = "Rechtliche Seiten"

    @classmethod
    def load(cls) -> "LegalPageContent":
        """Return the fixed singleton, creating it with unpublished empty content."""
        content, _created = cls.objects.get_or_create(pk=1)
        return content

    def save(self, *args: Any, **kwargs: Any) -> None:
        self.pk = 1
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return "Impressum und Datenschutz"


class EmailTestLog(TimeStampedModel):
    """Audit one explicit SMTP test without storing credentials or response text."""

    class Status(models.TextChoices):
        SUCCESS = "success", "Erfolgreich"
        FAILED = "failed", "Fehlgeschlagen"

    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="email_test_logs",
    )
    recipient_email = models.EmailField()
    status = models.CharField(max_length=20, choices=Status.choices)
    error_code = models.CharField(max_length=40, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]

    def __str__(self) -> str:
        return f"{self.get_status_display()}: {self.created_at}"


class EmailBatch(TimeStampedModel):
    """Record one manual message batch or system-generated recovery delivery."""

    class Kind(models.TextChoices):
        INFORMATION = "information", "Information"
        SETTLEMENT = "settlement", "Rechnung"
        ACCOUNT_RECOVERY = "account_recovery", "Kontowiederherstellung"

    camp = models.ForeignKey("Camp", on_delete=models.RESTRICT, related_name="email_batches", null=True, blank=True)
    settlement_run = models.ForeignKey(
        "SettlementRun",
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="email_batches",
    )
    kind = models.CharField(max_length=20, choices=Kind.choices)
    subject = models.CharField(max_length=160)
    body = models.TextField()
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="created_email_batches",
    )

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(kind="information", settlement_run__isnull=True, camp__isnull=False)
                    | models.Q(kind="settlement", settlement_run__isnull=False, camp__isnull=False)
                    | models.Q(kind="account_recovery", settlement_run__isnull=True)
                ),
                name="email_batch_run_matches_kind",
            )
        ]

    def __str__(self) -> str:
        return f"{self.get_kind_display()}: {self.subject}"


class EmailDelivery(TimeStampedModel):
    """Store one recipient-specific delivery attempt in the manual email outbox."""

    class Status(models.TextChoices):
        PENDING = "pending", "Ausstehend"
        PROCESSING = "processing", "In Verarbeitung"
        SENT = "sent", "Gesendet"
        FAILED = "failed", "Fehlgeschlagen"

    batch = models.ForeignKey(EmailBatch, on_delete=models.CASCADE, related_name="deliveries")
    settlement = models.ForeignKey(
        "Settlement",
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="email_deliveries",
    )
    account_recovery = models.ForeignKey(
        "AccountRecoveryToken",
        on_delete=models.CASCADE,
        related_name="email_deliveries",
        null=True,
        blank=True,
    )
    recipient_email = models.EmailField()
    recipient_names = models.JSONField(default=list)
    dedupe_key = models.CharField(max_length=180)
    subject = models.CharField(max_length=160)
    body_text = models.TextField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    processing_started_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    sent_at = models.DateTimeField(null=True, blank=True)
    last_error_code = models.CharField(max_length=40, blank=True)
    attachment_filename = models.CharField(max_length=255, blank=True)
    attachment_content = models.BinaryField(null=True, blank=True, editable=False)
    attachment_sha256 = models.CharField(max_length=64, blank=True)

    class Meta:
        ordering = ["created_at", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["batch", "dedupe_key"], name="unique_email_delivery_dedupe"),
            models.UniqueConstraint(
                fields=["settlement"],
                condition=models.Q(
                    settlement__isnull=False,
                    status__in=["pending", "processing"],
                ),
                name="unique_active_settlement_email_delivery",
            ),
        ]
        indexes = [models.Index(fields=["status", "next_attempt_at"], name="email_delivery_due_idx")]

    def __str__(self) -> str:
        return f"E-Mail-Zustellung {self.pk} ({self.get_status_display()})"


class LoginAttempt(TimeStampedModel):
    """Store failed login timestamps to rate-limit brute-force attacks."""

    client_key = models.CharField(max_length=256, unique=True)
    failure_timestamps = models.JSONField(default=list)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return f"Login Attempts (Client {self.client_key[:8]})"


class AccountRecoveryToken(TimeStampedModel):
    """Store a delivery-activated, credential-bound recovery capability."""

    class Kind(models.TextChoices):
        USER_PASSWORD = "user_password", "Admin-Passwort"
        PARTICIPANT_PIN = "participant_pin", "Teilnehmer-PIN"
        FAMILY_MEMBER_PIN = "family_member_pin", "Begleitpersonen-PIN"

    class DeliveryChannel(models.TextChoices):
        EMAIL = "email", "E-Mail"
        PUSH = "push", "Push"

    class KioskMode(models.TextChoices):
        PRIVATE = "private", "Privater Kiosk"
        CENTRAL = "central", "Zentraler Kiosk"

    kind = models.CharField(max_length=24, choices=Kind.choices)
    token_digest = models.CharField(max_length=64, unique=True, editable=False, null=True, blank=True)
    credential_fingerprint = models.CharField(max_length=64, editable=False)
    delivery_channel = models.CharField(max_length=8, choices=DeliveryChannel.choices, default=DeliveryChannel.PUSH)
    kiosk_mode = models.CharField(max_length=8, choices=KioskMode.choices, null=True, blank=True)
    recipient_email_digest = models.CharField(max_length=64, editable=False, null=True, blank=True)
    delivery_subscription = models.ForeignKey(
        "PushSubscription",
        on_delete=models.SET_NULL,
        related_name="delivered_account_recovery_tokens",
        null=True,
        blank=True,
    )
    push_delivery_bound = models.BooleanField(default=False, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="account_recovery_tokens",
        null=True,
        blank=True,
    )
    participant = models.ForeignKey(
        "Participant",
        on_delete=models.CASCADE,
        related_name="account_recovery_tokens",
        null=True,
        blank=True,
    )
    family_member = models.ForeignKey(
        "ParticipantFamilyMember",
        on_delete=models.CASCADE,
        related_name="account_recovery_tokens",
        null=True,
        blank=True,
    )
    expires_at = models.DateTimeField(null=True, blank=True)
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(
                        kind="user_password",
                        user__isnull=False,
                        participant__isnull=True,
                        family_member__isnull=True,
                    )
                    | models.Q(
                        kind="participant_pin",
                        user__isnull=True,
                        participant__isnull=False,
                        family_member__isnull=True,
                    )
                    | models.Q(
                        kind="family_member_pin",
                        user__isnull=True,
                        participant__isnull=True,
                        family_member__isnull=False,
                    )
                ),
                name="recovery_token_owner_matches_kind",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(delivery_channel="email", recipient_email_digest__isnull=False)
                    | models.Q(delivery_channel="push", recipient_email_digest__isnull=True)
                ),
                name="recovery_token_delivery_binding_matches_channel",
            ),
        ]
        indexes = [models.Index(fields=["token_digest", "expires_at"], name="recovery_token_lookup_idx")]

    def __str__(self) -> str:
        return f"{self.get_kind_display()} ({self.pk})"


class AccountRecoveryAttempt(TimeStampedModel):
    """Persist a privacy-preserving sliding-window limit for recovery requests."""

    client_key = models.CharField(max_length=64, unique=True)
    request_timestamps = models.JSONField(default=list)

    class Meta:
        ordering = ["-updated_at"]
        indexes = [models.Index(fields=["updated_at"], name="recovery_attempt_updated_idx")]

    def __str__(self) -> str:
        return f"Recovery requests ({self.client_key[:8]})"


class AccountRecoveryIdentifierAttempt(TimeStampedModel):
    """Persist a privacy-preserving sliding-window limit for one identifier."""

    identifier_key = models.CharField(max_length=64, unique=True)
    request_timestamps = models.JSONField(default=list)

    class Meta:
        ordering = ["-updated_at"]
        indexes = [models.Index(fields=["updated_at"], name="recovery_ident_updated_idx")]

    def __str__(self) -> str:
        return f"Recovery identifier requests ({self.identifier_key[:8]})"


class AccountRecoveryDeliveryRequest(TimeStampedModel):
    """Persist a public recovery request until a worker resolves and delivers it."""

    class Kind(models.TextChoices):
        USER_PASSWORD = "user_password", "Admin-Passwort"
        KIOSK_PIN_EMAIL = "kiosk_pin_email", "Kiosk-PIN per E-Mail"
        KIOSK_PIN_PICKER = "kiosk_pin_picker", "Kiosk-PIN per Auswahl"

    class KioskMode(models.TextChoices):
        PRIVATE = "private", "Privater Kiosk"
        CENTRAL = "central", "Zentraler Kiosk"

    class Status(models.TextChoices):
        PENDING = "pending", "Ausstehend"
        PROCESSING = "processing", "In Verarbeitung"
        SENT = "sent", "Eingeplant"
        FAILED = "failed", "Fehlgeschlagen"

    identifier = models.CharField(max_length=254)
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.USER_PASSWORD)
    kiosk_mode = models.CharField(max_length=8, choices=KioskMode.choices, default=KioskMode.PRIVATE)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    processing_started_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    last_error_code = models.CharField(max_length=40, blank=True)

    class Meta:
        indexes = [models.Index(fields=["status", "created_at"], name="recovery_request_due_idx")]

    def __str__(self) -> str:
        return f"Recovery delivery request ({self.pk})"


class UserProfile(TimeStampedModel):
    """Store editable application metadata for a Django user account."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    phone = models.CharField(max_length=80, blank=True)

    def __str__(self):
        return f"Profil {self.user}"


class PasskeyCredential(TimeStampedModel):
    """Store a verified WebAuthn credential for an application user."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="passkey_credentials",
    )
    name = models.CharField(max_length=120)
    credential_id = models.BinaryField(unique=True)
    public_key = models.BinaryField()
    sign_count = models.PositiveBigIntegerField(default=0)
    transports = models.JSONField(default=list, blank=True)
    device_type = models.CharField(max_length=32, blank=True)
    backed_up = models.BooleanField(default=False)
    last_used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["name", "created_at"]

    @property
    def user_handle(self) -> bytes:
        """Return the stable, non-PII WebAuthn user handle for this account."""
        return self.user_id.to_bytes(8, byteorder="big", signed=False)

    def __str__(self) -> str:
        return f"{self.name} ({self.user})"


class Camp(TimeStampedModel):
    name = models.CharField(max_length=160)
    year = models.PositiveIntegerField(verbose_name="Jahr")
    starts_on = models.DateField(null=True, blank=True, verbose_name="Beginn")
    ends_on = models.DateField(null=True, blank=True, verbose_name="Ende")
    is_active = models.BooleanField(default=True, verbose_name="Aktiv")
    meal_booking_cutoff_time = models.TimeField(default=time(12, 0), verbose_name="Anmeldeschluss für Essen")
    meal_participant_reminders_enabled = models.BooleanField(
        default=True,
        verbose_name="Teilnehmer-Erinnerungen zur Essensbuchung",
        help_text="Erinnert Teilnehmer vor der Richtzeit daran, das Abendessen für morgen zu prüfen.",
    )
    meal_order_reminders_enabled = models.BooleanField(
        default=True,
        verbose_name="Bestellhinweise für das Essensteam",
        help_text="Erinnert Admins, Bearbeiter und Hübers an die offene Caterer-Bestellung.",
    )
    allow_breakfast_prebooking_before_camp = models.BooleanField(
        default=False,
        help_text="Frühstück kann vor Lagerbeginn im Kiosk vorbestellt werden.",
    )
    allow_dinner_prebooking_before_camp = models.BooleanField(
        default=False,
        help_text="Abendessen kann vor Lagerbeginn im Kiosk vorbestellt werden.",
    )
    shift_ratio_per_night = models.DecimalField(
        max_digits=5,
        decimal_places=4,
        default=Decimal("0.0000"),
        validators=[MinValueValidator(Decimal("0"))],
        help_text="Anzahl benötigter Dienste pro gebuchter Nacht, z.B. 0.2 für 1 Dienst pro 5 Nächte.",
    )
    iban = models.CharField(max_length=40, blank=True, help_text="IBAN für Überweisungen")
    paypal_link = models.CharField(max_length=200, blank=True, help_text="PayPal.me Link oder E-Mail-Adresse")
    notes = models.TextField(blank=True)
    show_kiosk_invoices = models.BooleanField(
        default=True,
        help_text="Steuert, ob Teilnehmer ihre Abrechnungen im Kiosk einsehen und herunterladen können.",
    )

    class Meta:
        verbose_name = "Lager"
        verbose_name_plural = "Lager"
        ordering = ["-year", "name"]
        constraints = [
            models.UniqueConstraint(fields=["name", "year"], name="unique_camp_name_year"),
            models.UniqueConstraint(
                fields=["is_active"],
                condition=models.Q(is_active=True),
                name="unique_active_camp",
            ),
        ]

    def save(self, *args, **kwargs):
        with transaction.atomic():
            camps = Camp.objects.select_for_update()
            was_active = bool(self.pk and camps.filter(pk=self.pk, is_active=True).exists())
            if self._state.adding and not camps.exists():
                self.is_active = True
            if self.is_active:
                camps.exclude(pk=self.pk).filter(is_active=True).update(is_active=False)
            elif (
                self.pk
                and camps.filter(pk=self.pk, is_active=True).exists()
                and not camps.exclude(pk=self.pk).filter(is_active=True).exists()
            ):
                raise ValidationError("Das einzige Lager kann nicht deaktiviert werden.")
            result = super().save(*args, **kwargs)
            if self.is_active and self.pk and not was_active:
                now = timezone.now()
                CampKioskAccess.objects.filter(camp_id=self.pk).update(
                    generation=uuid.uuid4(),
                    rotated_at=now,
                    changed_by=None,
                    updated_at=now,
                )
            return result

    def validate_constraints(self, exclude: Collection[str] | None = None) -> None:
        """Exclude unique_active_camp from pre-save model validation since save() deactivates other camps."""
        if exclude is None:
            exclude = []
        exclude = list(exclude) + ["is_active"]
        super().validate_constraints(exclude=exclude)

    def is_pre_camp(self, on_date: date | None = None) -> bool:
        """Return True if the camp starts in the future relative to on_date."""
        if not self.starts_on:
            return False
        current_date = on_date or timezone.localdate()
        return current_date < self.starts_on

    def is_post_camp(self, on_date: date | None = None) -> bool:
        """Return True if the camp has ended in the past relative to on_date."""
        if not self.ends_on:
            return False
        current_date = on_date or timezone.localdate()
        return current_date > self.ends_on

    def days_until_start(self, on_date: date | None = None) -> int | None:
        """Return the number of days remaining until the camp starts, or None."""
        if not self.starts_on:
            return None
        current_date = on_date or timezone.localdate()
        delta = (self.starts_on - current_date).days
        return max(0, delta)

    def __str__(self):
        return f"{self.name} ({self.year})"


class CampFeatureOverride(TimeStampedModel):
    """Persist an explicit per-camp state for one known participant feature."""

    camp = models.ForeignKey(Camp, on_delete=models.CASCADE, related_name="feature_overrides")
    feature_id = models.CharField(max_length=40)
    enabled = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["camp", "feature_id"], name="unique_camp_feature_override"),
        ]

    def clean(self) -> None:
        """Reject feature identifiers outside the application catalog."""
        from .feature_controls import FEATURE_LABELS

        if self.feature_id not in FEATURE_LABELS:
            raise ValidationError({"feature_id": "Unbekannte Lagerfunktion."})

    def __str__(self) -> str:
        return f"{self.camp}: {self.feature_id} ({'an' if self.enabled else 'aus'})"


class CampKioskAccess(TimeStampedModel):
    """Store the shared, revocable kiosk access credential for one camp."""

    camp = models.OneToOneField(Camp, on_delete=models.CASCADE, related_name="kiosk_access")
    pin_hash = models.CharField(max_length=256, blank=True)
    generation = models.UUIDField(default=uuid.uuid4, editable=False)
    rotated_at = models.DateTimeField(default=timezone.now)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="changed_camp_kiosk_access",
    )

    def set_pin(self, raw_pin: str, *, changed_by: User | None = None) -> None:
        """Hash a new shared PIN and invalidate every previously issued cookie."""
        self.pin_hash = make_password(raw_pin)
        self.revoke_all(changed_by=changed_by)

    def check_pin(self, raw_pin: str) -> bool:
        """Return whether raw_pin matches the configured shared PIN."""
        return bool(self.pin_hash) and check_password(raw_pin, self.pin_hash)

    def revoke_all(self, *, changed_by: User | None = None) -> None:
        """Rotate the generation used to validate every issued access cookie."""
        self.generation = uuid.uuid4()
        self.rotated_at = timezone.now()
        self.changed_by = changed_by

    def __str__(self) -> str:
        return f"Kiosk-Zugang {self.camp}"


class CampKioskAccessAttempt(TimeStampedModel):
    """Persist shared-PIN failures independently from a caller-controlled session."""

    access = models.ForeignKey(CampKioskAccess, on_delete=models.CASCADE, related_name="attempt_states")
    client_key = models.CharField(max_length=64)
    failure_timestamps = models.JSONField(default=list)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["access", "client_key"],
                name="unique_kiosk_attempt_client",
            ),
        ]
        indexes = [
            models.Index(fields=["updated_at"], name="kiosk_attempt_updated_idx"),
        ]

    def __str__(self) -> str:
        return f"Kiosk-PIN-Fehlversuche {self.access.camp}"


class CampKioskRegistrationAttempt(TimeStampedModel):
    """Persist self-registration attempts without retaining client network data."""

    access = models.ForeignKey(CampKioskAccess, on_delete=models.CASCADE, related_name="registration_attempt_states")
    client_key = models.CharField(max_length=64)
    attempt_timestamps = models.JSONField(default=list)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["access", "client_key"],
                name="unique_kiosk_reg_attempt_client",
            ),
        ]
        indexes = [
            models.Index(fields=["updated_at"], name="kiosk_reg_attempt_updated_idx"),
        ]

    def __str__(self) -> str:
        return f"Kiosk-Registrierungsversuche {self.access.camp}"


class Participant(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING_APPROVAL = "pending_approval", "Ausstehende Freigabe"
        REGISTERED = "registered", "Angemeldet"
        ACTIVE = "active", "Aktiv"
        SETTLED = "settled", "Abgerechnet"
        CANCELLED = "cancelled", "Storniert"

    camp = models.ForeignKey(Camp, on_delete=models.CASCADE, related_name="participants", verbose_name="Lager")
    first_name = models.CharField(max_length=120, verbose_name="Vorname")
    last_name = models.CharField(max_length=120, verbose_name="Nachname")
    email = models.EmailField(blank=True, verbose_name="E-Mail-Adresse")
    phone = models.CharField(max_length=80, blank=True, verbose_name="Telefon")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.REGISTERED, verbose_name="Status")
    is_child = models.BooleanField(default=False, verbose_name="Kind")
    is_youth_group = models.BooleanField(default=False, verbose_name="Jugendgruppe")
    is_companion = models.BooleanField(default=False, verbose_name="Begleitperson")
    hilfssatz = models.DecimalField(
        max_digits=6,
        decimal_places=4,
        default=Decimal("0.0000"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("1"))],
        verbose_name="Hilfssatz",
        help_text="0 bis 1, zum Beispiel 0,5000.",
    )
    berufssatz = models.DecimalField(
        max_digits=6,
        decimal_places=4,
        default=Decimal("0.0000"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("1"))],
        verbose_name="Berufssatz",
        help_text="0 bis 1, zum Beispiel 0,3300.",
    )
    arrival_date = models.DateField(null=True, blank=True)
    departure_date = models.DateField(null=True, blank=True)
    birth_date = models.DateField(null=True, blank=True)
    attendance_tracking_enabled = models.BooleanField(default=False, editable=False)
    booked_nights = models.PositiveIntegerField(default=0)
    actual_nights = models.PositiveIntegerField(default=0, verbose_name="Tatsächliche Nächte")
    notes = models.TextField(blank=True)
    archived_at = models.DateTimeField(null=True, blank=True)
    archived_by = models.ForeignKey(
        get_user_model(),
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="archived_participants",
    )

    class Meta:
        verbose_name = "Teilnehmer"
        verbose_name_plural = "Teilnehmer"
        ordering = ["last_name", "first_name"]
        constraints = [
            models.UniqueConstraint(
                fields=["camp", "first_name", "last_name"],
                name="unique_participant_name_per_camp",
            ),
        ]

    def save(self, *args, **kwargs):
        if self.arrival_date and self.departure_date:
            days = (self.departure_date - self.arrival_date).days
            if days > 0:
                self.booked_nights = days
        super().save(*args, **kwargs)

    def clean(self) -> None:
        """Reject profile dates that cannot represent an already-born person."""
        super().clean()
        if self.birth_date is not None and self.birth_date > timezone.localdate():
            raise ValidationError({"birth_date": "Das Geburtsdatum darf nicht in der Zukunft liegen."})

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def target_shifts(self) -> int:
        if self.is_child:
            return 0
        return int(round(Decimal(self.effective_attendance_nights) * self.camp.shift_ratio_per_night))

    def age_on(self, reference_date: date) -> int | None:
        """Return the completed age on reference_date, rejecting future birth dates."""
        if self.birth_date is None:
            return None
        if self.birth_date > reference_date:
            raise ValidationError("Das Geburtsdatum darf nicht in der Zukunft liegen.")
        return (
            reference_date.year
            - self.birth_date.year
            - ((reference_date.month, reference_date.day) < (self.birth_date.month, self.birth_date.day))
        )

    @property
    def effective_attendance_nights(self) -> int:
        """Return tracked present nights, or the legacy actual/booked fallback."""
        if self.attendance_tracking_enabled:
            if self.camp.starts_on is None or self.camp.ends_on is None or self.camp.starts_on >= self.camp.ends_on:
                return 0
            if self.arrival_date is None or self.departure_date is None or self.arrival_date >= self.departure_date:
                return 0
            window_start = self.camp.starts_on - timedelta(days=4)
            window_end = self.camp.ends_on + timedelta(days=4)
            prefetched_records = getattr(self, "prefetched_attendance_days", None)
            if prefetched_records is not None:
                return sum(
                    record.is_present
                    and record.family_member_id is None
                    and window_start <= record.date < window_end
                    and (self.arrival_date is None or record.date >= self.arrival_date)
                    and (self.departure_date is None or record.date < self.departure_date)
                    for record in prefetched_records
                )
            records = self.attendance_days.filter(family_member__isnull=True, is_present=True)
            records = records.filter(date__gte=window_start, date__lt=window_end)
            if self.arrival_date is not None:
                records = records.filter(date__gte=self.arrival_date)
            if self.departure_date is not None:
                records = records.filter(date__lt=self.departure_date)
            return records.count()
        return self.actual_nights or self.booked_nights

    @property
    def completed_shifts(self) -> int:
        if self.is_child:
            return 0
        if hasattr(self, "_completed_shifts_count"):
            return self._completed_shifts_count
        return self.shift_assignments.filter(family_member__isnull=True).count()

    @property
    def is_archived(self) -> bool:
        return self.archived_at is not None

    def __str__(self):
        return self.full_name


class ParticipantPin(TimeStampedModel):
    MAX_FAILED_ATTEMPTS = 5
    LOCK_MINUTES = 5

    participant = models.OneToOneField(Participant, on_delete=models.CASCADE, related_name="pin")
    pin_hash = models.CharField(max_length=256, blank=True)
    must_set_pin = models.BooleanField(default=True)
    failed_attempts = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    changed_by = models.ForeignKey(
        get_user_model(),
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="changed_participant_pins",
    )

    def set_pin(self, raw_pin, changed_by=None):
        self.pin_hash = make_password(raw_pin)
        self.must_set_pin = False
        self.failed_attempts = 0
        self.locked_until = None
        self.changed_by = changed_by

    def reset_pin(self, changed_by=None):
        self.pin_hash = ""
        self.must_set_pin = True
        self.failed_attempts = 0
        self.locked_until = None
        self.changed_by = changed_by

    def unlock_pin(self, changed_by=None):
        self.failed_attempts = 0
        self.locked_until = None
        self.changed_by = changed_by

    @property
    def is_locked(self):
        return self.locked_until is not None and self.locked_until > timezone.now()

    def check_pin(self, raw_pin):
        return _check_pin_atomically(self, raw_pin)

    def __str__(self):
        return f"PIN {self.participant}"


class ParticipantFamilyMember(TimeStampedModel):
    """Represent a kiosk-only family member billed through a participant."""

    class Role(models.TextChoices):
        CHILD = "child", "Kind"
        COMPANION = "companion", "Begleitperson"

    guardian = models.ForeignKey(Participant, on_delete=models.CASCADE, related_name="family_members")
    first_name = models.CharField(max_length=120)
    last_name = models.CharField(max_length=120)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=80, blank=True)
    role = models.CharField(max_length=20, choices=Role.choices)
    is_youth_group = models.BooleanField(
        default=False,
        help_text="Förderfähige Kosten werden mit Hilfssatz und Berufssatz 1,0000 berechnet.",
    )
    arrival_date = models.DateField(null=True, blank=True)
    departure_date = models.DateField(null=True, blank=True)
    birth_date = models.DateField(null=True, blank=True)
    attendance_tracking_enabled = models.BooleanField(default=False, editable=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["last_name", "first_name"]

    @property
    def full_name(self) -> str:
        """Return the display name used in kiosk booking dialogs."""
        return f"{self.first_name} {self.last_name}".strip()

    def clean(self) -> None:
        """Reject profile dates that cannot represent an already-born person."""
        super().clean()
        if self.birth_date is not None and self.birth_date > timezone.localdate():
            raise ValidationError({"birth_date": "Das Geburtsdatum darf nicht in der Zukunft liegen."})

    @property
    def is_child(self) -> bool:
        """Return whether this family member should use child meal pricing."""
        return self.role == self.Role.CHILD

    @property
    def completed_shifts(self) -> int:
        """Return assignments belonging to this companion identity only."""
        if self.is_child:
            return 0
        if hasattr(self, "_completed_shifts_count"):
            return self._completed_shifts_count
        return self.shift_assignments.count()

    @property
    def booked_nights(self) -> int:
        """Return this member's stay length, falling back to the guardian's stay."""
        if self.arrival_date and self.departure_date:
            return max((self.departure_date - self.arrival_date).days, 0)
        return self.guardian.booked_nights

    @property
    def target_shifts(self) -> int:
        """Return required shifts using the same camp ratio as regular participants."""
        if self.is_child:
            return 0
        return int(round(Decimal(self.effective_attendance_nights) * self.guardian.camp.shift_ratio_per_night))

    def age_on(self, reference_date: date) -> int | None:
        """Return the completed age on reference_date, rejecting future birth dates."""
        if self.birth_date is None:
            return None
        if self.birth_date > reference_date:
            raise ValidationError("Das Geburtsdatum darf nicht in der Zukunft liegen.")
        return (
            reference_date.year
            - self.birth_date.year
            - ((reference_date.month, reference_date.day) < (self.birth_date.month, self.birth_date.day))
        )

    @property
    def effective_attendance_nights(self) -> int:
        """Return tracked present nights, or the established family stay fallback."""
        if self.attendance_tracking_enabled:
            camp = self.guardian.camp
            if camp.starts_on is None or camp.ends_on is None or camp.starts_on >= camp.ends_on:
                return 0
            window_start = camp.starts_on - timedelta(days=4)
            window_end = camp.ends_on + timedelta(days=4)
            arrival_date: date | None
            departure_date: date | None
            if self.arrival_date is not None and self.departure_date is not None:
                arrival_date = self.arrival_date
                departure_date = self.departure_date
            else:
                arrival_date = self.guardian.arrival_date
                departure_date = self.guardian.departure_date
            if arrival_date is None or departure_date is None or arrival_date >= departure_date:
                return 0
            prefetched_records = getattr(self, "prefetched_attendance_days", None)
            if prefetched_records is not None:
                return sum(
                    record.is_present
                    and record.family_member_id == self.pk
                    and window_start <= record.date < window_end
                    and (arrival_date is None or record.date >= arrival_date)
                    and (departure_date is None or record.date < departure_date)
                    for record in prefetched_records
                )
            records = self.attendance_days.filter(is_present=True)
            records = records.filter(date__gte=window_start, date__lt=window_end)
            if arrival_date is not None:
                records = records.filter(date__gte=arrival_date)
            if departure_date is not None:
                records = records.filter(date__lt=departure_date)
            return records.count()
        if self.arrival_date and self.departure_date and self.departure_date > self.arrival_date:
            return (self.departure_date - self.arrival_date).days
        return self.guardian.actual_nights or self.guardian.booked_nights

    @property
    def effective_target_shifts(self) -> int:
        """Return required shifts calculated from tracked attendance when enabled."""
        if self.is_child:
            return 0
        return int(round(Decimal(self.effective_attendance_nights) * self.guardian.camp.shift_ratio_per_night))

    def __str__(self):
        return f"{self.full_name} ({self.guardian})"


class AttendanceDay(TimeStampedModel):
    """Store one presence decision for a participant or one of their family members."""

    participant = models.ForeignKey(Participant, on_delete=models.CASCADE, related_name="attendance_days")
    family_member = models.ForeignKey(
        ParticipantFamilyMember,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="attendance_days",
    )
    date = models.DateField()
    is_present = models.BooleanField(default=False)
    comment = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["date", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["participant", "date"],
                condition=models.Q(family_member__isnull=True),
                name="unique_participant_attendance_day",
            ),
            models.UniqueConstraint(
                fields=["family_member", "date"],
                condition=models.Q(family_member__isnull=False),
                name="unique_family_attendance_day",
            ),
        ]

    @property
    def overnight(self) -> tuple[datetime.date, datetime.date]:
        """Return the arrival-inclusive, following-day-exclusive overnight range."""
        return self.date, self.date + timedelta(days=1)

    def clean(self) -> None:
        """Validate that the attendance target belongs to the account and stays within its visit."""
        super().clean()
        if self.participant_id is None:
            raise ValidationError({"participant": "Ein Zielkonto ist erforderlich."})
        target_arrival = self.participant.arrival_date
        target_departure = self.participant.departure_date
        if self.family_member is not None:
            if self.family_member.guardian_id != self.participant_id:
                raise ValidationError({"family_member": "Das Familienmitglied gehört nicht zum Zielkonto."})
            if self.family_member.arrival_date is not None and self.family_member.departure_date is not None:
                target_arrival = self.family_member.arrival_date
                target_departure = self.family_member.departure_date
        if target_arrival and self.date < target_arrival or target_departure and self.date >= target_departure:
            raise ValidationError({"date": "Der Anwesenheitstag liegt außerhalb des Aufenthaltsbereichs."})
        camp = self.participant.camp
        earliest = camp.starts_on - timedelta(days=4) if camp.starts_on else None
        latest = camp.ends_on + timedelta(days=4) if camp.ends_on else None
        if earliest and self.date < earliest or latest and self.date >= latest:
            raise ValidationError({"date": "Der Anwesenheitstag liegt außerhalb des Lagerfensters."})

    def save(self, *args: Any, **kwargs: Any) -> None:
        """Validate attendance records even when callers bypass service helpers."""
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        family_member = self.family_member
        target = family_member.full_name if family_member is not None else self.participant.full_name
        return f"{target}: {self.date}"


class ParticipantFamilyMemberPin(TimeStampedModel):
    """Store the kiosk PIN for a companion family member."""

    MAX_FAILED_ATTEMPTS = 5
    LOCK_MINUTES = 5

    family_member = models.OneToOneField(ParticipantFamilyMember, on_delete=models.CASCADE, related_name="pin")
    pin_hash = models.CharField(max_length=256, blank=True)
    must_set_pin = models.BooleanField(default=True)
    failed_attempts = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)

    def set_pin(self, raw_pin: str) -> None:
        """Persist a hashed kiosk PIN for this companion."""
        self.pin_hash = make_password(raw_pin)
        self.must_set_pin = False
        self.failed_attempts = 0
        self.locked_until = None

    def reset_pin(self) -> None:
        """Force the companion to choose a new kiosk PIN."""
        self.pin_hash = ""
        self.must_set_pin = True
        self.failed_attempts = 0
        self.locked_until = None

    def unlock_pin(self) -> None:
        """Reset failed attempts and clear temporary lockout."""
        self.failed_attempts = 0
        self.locked_until = None

    @property
    def is_locked(self) -> bool:
        """Return whether failed PIN attempts temporarily block login."""
        return self.locked_until is not None and self.locked_until > timezone.now()

    def check_pin(self, raw_pin: str) -> bool:
        """Validate a raw PIN and apply lockout accounting."""
        return _check_pin_atomically(self, raw_pin)

    def __str__(self):
        return f"PIN {self.family_member}"


def _check_pin_atomically(pin_record: Any, raw_pin: str) -> bool:
    """Validate a personal PIN while serializing its failure counter update."""
    using = pin_record._state.db or "default"
    pin_model = type(pin_record)
    with transaction.atomic(using=using):
        current = pin_model.objects.using(using).select_for_update().get(pk=pin_record.pk)
        if not current.pin_hash or current.is_locked:
            pin_record.failed_attempts = current.failed_attempts
            pin_record.locked_until = current.locked_until
            return False

        if check_password(raw_pin, current.pin_hash):
            current.failed_attempts = 0
            current.locked_until = None
            result = True
        else:
            current.failed_attempts += 1
            if current.failed_attempts >= current.MAX_FAILED_ATTEMPTS:
                current.locked_until = timezone.now() + timedelta(minutes=current.LOCK_MINUTES)
                current.failed_attempts = 0
            result = False

        current.save(update_fields=["failed_attempts", "locked_until", "updated_at"], using=using)
        pin_record.failed_attempts = current.failed_attempts
        pin_record.locked_until = current.locked_until
        pin_record.updated_at = current.updated_at
        return result


class ParticipantBookingLink(TimeStampedModel):
    """Track reciprocal participant account authorizations for one camp."""

    class Status(models.TextChoices):
        PENDING = "pending", "Offen"
        ACCEPTED = "accepted", "Angenommen"
        DECLINED = "declined", "Abgelehnt"
        REVOKED = "revoked", "Aufgelöst"

    inviter = models.ForeignKey(Participant, on_delete=models.CASCADE, related_name="sent_booking_links")
    invitee = models.ForeignKey(Participant, on_delete=models.CASCADE, related_name="received_booking_links")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(inviter=models.F("invitee")),
                name="booking_link_distinct_participants",
            ),
        ]

    def __str__(self):
        return f"{self.inviter} -> {self.invitee} ({self.get_status_display()})"


class PriceRule(TimeStampedModel):
    class Kind(models.TextChoices):
        CAMP_FLAT = "camp_flat", "Lagerpauschale"
        NIGHT = "night", "Übernachtung"
        MEAL = "meal", "Verpflegung"
        DRINK = "drink", "Getränk"
        OTHER = "other", "Sonstiges"
        DONATION = "donation", "Spende"

    class MealType(models.TextChoices):
        BREAKFAST = "breakfast", "Frühstück"
        DINNER = "dinner", "Abendessen"
        SNACK = "snack", "Mittagssnack"

    class CampFlatDuration(models.TextChoices):
        ONE_WEEK = "1w", "1 Woche"
        TWO_WEEKS = "2w", "2 Wochen"

    class CampFlatRole(models.TextChoices):
        PARTICIPANT = "participant", "Teilnehmer"
        COMPANION = "companion", "Begleitperson"

    camp = models.ForeignKey(Camp, on_delete=models.CASCADE, related_name="price_rules")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    name = models.CharField(max_length=120)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0"))])
    camp_flat_duration = models.CharField(max_length=2, choices=CampFlatDuration.choices, blank=True)
    camp_flat_role = models.CharField(max_length=20, choices=CampFlatRole.choices, blank=True)
    meal_type = models.CharField(max_length=20, choices=MealType.choices, blank=True)
    meal_date = models.DateField(null=True, blank=True)
    applies_to_children = models.BooleanField(default=True)
    applies_to_adults = models.BooleanField(default=True)
    applies_to_companions = models.BooleanField(default=True)
    foerdersatz = models.DecimalField(
        max_digits=5,
        decimal_places=4,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("1"))],
    )
    is_default = models.BooleanField(default=False)
    is_archived = models.BooleanField(default=False)

    class Meta:
        verbose_name = "Preisregel"
        verbose_name_plural = "Preisregeln"
        ordering = ["kind", "name"]

    def __str__(self):
        return f"{self.camp}: {self.name}"


class Charge(TimeStampedModel):
    class Kind(models.TextChoices):
        CAMP_FLAT = "camp_flat", "Lagerpauschale"
        FOOD = "food", "Verpflegung"
        DRINK = "drink", "Getränke"
        OTHER = "other", "Sonstige Kosten"
        DONATION = "donation", "Spende"

    participant = models.ForeignKey(Participant, on_delete=models.CASCADE, related_name="charges")
    family_member = models.ForeignKey(
        ParticipantFamilyMember,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="charges",
        help_text="Optionales Familienziel innerhalb des Zahlungskontos.",
    )
    kind = models.CharField(max_length=20, choices=Kind.choices)
    description = models.CharField(max_length=180)
    position_report_description = models.CharField(
        max_length=180,
        null=True,
        blank=True,
        editable=False,
        help_text="Kanonische Artikelbezeichnung für den Positionsbericht bei maschinell erzeugten Buchungen.",
    )
    quantity = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("1.00"))
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    foerdersatz = models.DecimalField(
        max_digits=5,
        decimal_places=4,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("1"))],
    )
    occurred_on = models.DateField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by = models.ForeignKey(
        get_user_model(),
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="deleted_charges",
    )
    kiosk_booked_by = models.ForeignKey(
        Participant,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="kiosk_created_charges",
        help_text="Teilnehmer, der diese Kiosk-Schnellbuchung ausgelöst hat.",
    )
    kiosk_confirmation_nonce = models.UUIDField(
        null=True,
        blank=True,
        unique=True,
        editable=False,
        help_text="Einmaliger Idempotenzmarker für eine Kiosk-Schnellbuchung.",
    )

    class Meta:
        ordering = ["participant", "kind", "description"]
        indexes = [models.Index(fields=["participant", "family_member", "deleted_at"], name="charge_family_active")]

    def clean(self) -> None:
        """Reject target members that do not belong to this charge's guardian account."""
        super().clean()
        family_member = self.family_member
        if family_member is not None and family_member.guardian_id != self.participant_id:
            raise ValidationError({"family_member": "Das Zielmitglied gehört nicht zum Zahlungskonto."})

    @property
    def total(self):
        return self.quantity * self.unit_price

    @property
    def booking_reference(self) -> str:
        """Return the human-readable booking identifier."""
        if self._state.adding:
            return ""
        return f"B#{self.pk:05d}"

    def __str__(self):
        return f"{self.booking_reference} {self.participant}: {self.description}"


class BookingAuditLog(models.Model):
    class Action(models.TextChoices):
        UPDATED = "updated", "Bearbeitet"
        DELETED = "deleted", "Gelöscht"
        RESTORED = "restored", "Wiederhergestellt"

    participant = models.ForeignKey(
        Participant,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="booking_audit_logs",
    )
    charge = models.ForeignKey(Charge, on_delete=models.SET_NULL, null=True, blank=True, related_name="audit_logs")
    changed_by = models.ForeignKey(
        get_user_model(),
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="booking_audit_logs",
    )
    action = models.CharField(max_length=20, choices=Action.choices, default=Action.UPDATED)
    before = models.JSONField(default=dict)
    after = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.charge}: {self.get_action_display()} am {self.created_at:%Y-%m-%d %H:%M}"


class _AppendOnlyAuditQuerySet(models.QuerySet):
    """Reject bulk mutation paths that would bypass model-level audit guards."""

    def update(self, **kwargs):
        raise ValidationError("Kiosk-Audit-Einträge dürfen nicht verändert werden.")

    def delete(self):
        raise ValidationError("Kiosk-Audit-Einträge dürfen nicht gelöscht werden.")


class KioskActionAuditLog(models.Model):
    """Persist an append-only trail of partner-authorized kiosk actions."""

    class Action(models.TextChoices):
        LINK_INVITED = "link_invited", "Partner eingeladen"
        LINK_ACCEPTED = "link_accepted", "Partnerfreigabe angenommen"
        LINK_DECLINED = "link_declined", "Partnerfreigabe abgelehnt"
        LINK_REVOKED = "link_revoked", "Partnerfreigabe widerrufen"
        QUICK_BOOKED = "quick_booked", "Schnellbuchung erstellt"
        QUICK_CANCELLED = "quick_cancelled", "Schnellbuchung storniert"
        MEAL_BOOKED = "meal_booked", "Essensanmeldung gespeichert"
        MEAL_RETRACTED = "meal_retracted", "Essensanmeldung zurückgenommen"
        CHECKIN_UPDATED = "checkin_updated", "Anwesenheit geändert"
        PROFILE_UPDATED = "profile_updated", "Stammdaten geändert"

    camp = models.ForeignKey(Camp, on_delete=models.PROTECT, related_name="kiosk_action_audit_logs")
    actor_participant = models.ForeignKey(
        Participant,
        on_delete=models.SET_NULL,
        null=True,
        related_name="performed_kiosk_action_audit_logs",
    )
    actor_family_member = models.ForeignKey(
        ParticipantFamilyMember,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="performed_kiosk_action_audit_logs",
    )
    target_participant = models.ForeignKey(
        Participant,
        on_delete=models.SET_NULL,
        null=True,
        related_name="received_kiosk_action_audit_logs",
    )
    target_family_member = models.ForeignKey(
        ParticipantFamilyMember,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="received_kiosk_action_audit_logs",
    )
    actor_display_name_snapshot = models.CharField(max_length=241, blank=True, default="", editable=False)
    target_display_name_snapshot = models.CharField(max_length=241, blank=True, default="", editable=False)
    booking_link = models.ForeignKey(
        ParticipantBookingLink,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="kiosk_action_audit_logs",
    )
    charge = models.ForeignKey(
        Charge,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="kiosk_action_audit_logs",
    )
    action = models.CharField(max_length=32, choices=Action.choices)
    description = models.CharField(max_length=255)
    before = models.JSONField(default=dict)
    after = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    objects = _AppendOnlyAuditQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["camp", "-created_at"], name="kiosk_audit_camp_created"),
            models.Index(fields=["actor_participant", "-created_at"], name="kiosk_audit_actor_created"),
            models.Index(fields=["target_participant", "-created_at"], name="kiosk_audit_target_created"),
        ]

    def save(self, *args, **kwargs):
        """Create a new audit row and reject later mutation through model saves."""
        if not self._state.adding:
            raise ValidationError("Kiosk-Audit-Einträge dürfen nicht verändert werden.")
        if not self.actor_display_name_snapshot:
            self.actor_display_name_snapshot = self._current_actor_display_name()
        if not self.target_display_name_snapshot:
            self.target_display_name_snapshot = self._current_target_display_name()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        """Reject direct deletion so application code treats the trail as append-only."""
        raise ValidationError("Kiosk-Audit-Einträge dürfen nicht gelöscht werden.")

    def _current_actor_display_name(self) -> str:
        """Resolve an actor name only while creating its immutable snapshot."""
        if self.actor_family_member is not None:
            return self.actor_family_member.full_name
        if self.actor_participant is not None:
            return self.actor_participant.full_name
        return "Unbekannter Akteur"

    def _current_target_display_name(self) -> str:
        """Resolve a target name only while creating its immutable snapshot."""
        if self.target_family_member is not None:
            return self.target_family_member.full_name
        if self.target_participant is not None:
            return self.target_participant.full_name
        return "Unbekanntes Ziel"

    @property
    def actor_display_name(self) -> str:
        """Return the immutable name of the person who used the kiosk identity."""
        return self.actor_display_name_snapshot or self._current_actor_display_name()

    @property
    def target_display_name(self) -> str:
        """Return the immutable name of the affected account or family member."""
        return self.target_display_name_snapshot or self._current_target_display_name()

    @staticmethod
    def _format_audit_date(value: str | None) -> str:
        if value is None:
            return "–"
        try:
            return date.fromisoformat(value).strftime("%d.%m.%Y")
        except ValueError:
            return value

    @property
    def change_summary(self) -> str:
        """Return a concise participant-facing representation of before/after values."""
        if self.action == self.Action.CHECKIN_UPDATED:
            parts = [
                "Anreise: "
                f"{self._format_audit_date(self.before.get('arrival_date'))} → "
                f"{self._format_audit_date(self.after.get('arrival_date'))}",
                "Abreise: "
                f"{self._format_audit_date(self.before.get('departure_date'))} → "
                f"{self._format_audit_date(self.after.get('departure_date'))}",
            ]
            if "booked_nights" in self.before or "booked_nights" in self.after:
                parts.append(
                    f"Übernachtungen: {self.before.get('booked_nights', '–')} → {self.after.get('booked_nights', '–')}"
                )
            return " · ".join(parts)
        if self.action in {self.Action.QUICK_CANCELLED, self.Action.MEAL_RETRACTED}:
            return "Status: aktiv → storniert"
        if self.action in {self.Action.QUICK_BOOKED, self.Action.MEAL_BOOKED}:
            return f"Buchung: {self.after.get('booking_reference') or self.after.get('status', 'gespeichert')}"
        if "status" in self.before or "status" in self.after:
            return f"Status: {self.before.get('status', '–')} → {self.after.get('status', '–')}"
        return ""

    def __str__(self):
        return f"{self.get_action_display()} am {self.created_at:%Y-%m-%d %H:%M}"


class Payment(TimeStampedModel):
    participant = models.ForeignKey(Participant, on_delete=models.CASCADE, related_name="payments")
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    paid_on = models.DateField()
    method = models.CharField(max_length=80, blank=True)
    note = models.CharField(max_length=180, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by = models.ForeignKey(
        get_user_model(),
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="deleted_payments",
    )

    class Meta:
        ordering = ["-paid_on", "participant"]
        indexes = [models.Index(fields=["participant", "deleted_at"], name="payment_participant_active")]

    @property
    def payment_reference(self) -> str:
        """Return the human-readable payment identifier."""
        if self._state.adding:
            return ""
        return f"Z#{self.pk:05d}"

    def __str__(self):
        return f"{self.participant}: {self.amount}"


class PaymentAuditLog(models.Model):
    """Record administrative deletions and restorations of recorded payments."""

    class Action(models.TextChoices):
        DELETED = "deleted", "Gelöscht"
        RESTORED = "restored", "Wiederhergestellt"

    participant = models.ForeignKey(
        Participant,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payment_audit_logs",
    )
    payment = models.ForeignKey(Payment, on_delete=models.SET_NULL, null=True, blank=True, related_name="audit_logs")
    changed_by = models.ForeignKey(
        get_user_model(),
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payment_audit_logs",
    )
    action = models.CharField(max_length=20, choices=Action.choices, default=Action.DELETED)
    before = models.JSONField(default=dict)
    after = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.payment}: {self.get_action_display()} am {self.created_at:%Y-%m-%d %H:%M}"


_PAYOUT_IBAN_CANDIDATE = re.compile(r"(?i)\b[A-Z]{2}[ -]?\d{2}(?:[ -]?[A-Z0-9]){11,30}\b")
_PAYOUT_CARD_CANDIDATE = re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")
_PAYOUT_INTERNATIONAL_PHONE = re.compile(r"(?<!\w)(?:\+|00)[0-9 ()/.-]{8,22}[0-9](?!\w)")
_PAYOUT_NATIONAL_PHONE = re.compile(r"(?<!\w)0[0-9 ()/.-]{9,20}[0-9](?!\w)")
_PAYOUT_PAYPAL_ACCOUNT = re.compile(
    r"(?i)paypal(?:\.me/[a-z0-9._-]+|(?:[ -]*(?:konto|account))?[ :]\s*[\w.+-]+@[\w.-]+\.[a-z]{2,})"
)


def _iban_checksum_is_valid(candidate: str) -> bool:
    normalized = re.sub(r"[ -]", "", candidate).upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", normalized):
        return False
    rearranged = normalized[4:] + normalized[:4]
    numeric = "".join(
        str(ord(character) - ord("A") + 10) if character.isalpha() else character for character in rearranged
    )
    return int(numeric) % 97 == 1


def _card_checksum_is_valid(candidate: str) -> bool:
    digits = re.sub(r"[ -]", "", candidate)
    if not 13 <= len(digits) <= 19:
        return False
    checksum = 0
    for index, digit in enumerate(reversed(digits)):
        value = int(digit)
        if index % 2:
            value *= 2
            if value > 9:
                value -= 9
        checksum += value
    return checksum % 10 == 0


def _is_standalone_card(value: str) -> bool:
    candidate = value.strip()
    match = _PAYOUT_CARD_CANDIDATE.fullmatch(candidate)
    return match is not None and _card_checksum_is_valid(match.group())


def _is_known_card_number(candidate: str) -> bool:
    digits = re.sub(r"[ -]", "", candidate)
    if not _card_checksum_is_valid(candidate):
        return False
    return digits.startswith("4") or 51 <= int(digits[:2]) <= 55 or 2221 <= int(digits[:4]) <= 2720


def _contains_known_card_number(value: str) -> bool:
    return any(_is_known_card_number(match.group()) for match in _PAYOUT_CARD_CANDIDATE.finditer(value))


def _phone_candidate_is_valid(candidate: str, international: bool) -> bool:
    digits = re.sub(r"\D", "", candidate)
    if international:
        return 10 <= len(digits) <= 15
    return 10 <= len(digits) <= 12 and digits.startswith(("01", "02", "03", "04", "05", "06", "07", "08", "09"))


def _is_standalone_email(value: str) -> bool:
    try:
        validate_email(value)
    except ValidationError:
        return False
    return True


def _normalize_unicode_whitespace(value: str) -> str:
    return re.sub(r"\s", " ", value)


def validate_credit_payout_metadata(value: str, field_label: str = "Die Angabe") -> str:
    """Reject payment coordinates in free-text payout metadata."""
    if not value:
        return value
    candidate_text = _normalize_unicode_whitespace(value)
    if (
        any(_iban_checksum_is_valid(match.group()) for match in _PAYOUT_IBAN_CANDIDATE.finditer(candidate_text))
        or _is_standalone_card(candidate_text)
        or _contains_known_card_number(candidate_text)
        or _is_standalone_email(value)
        or _PAYOUT_PAYPAL_ACCOUNT.search(candidate_text)
        or any(
            _phone_candidate_is_valid(match.group(), True)
            for match in _PAYOUT_INTERNATIONAL_PHONE.finditer(candidate_text)
        )
        or any(
            _phone_candidate_is_valid(match.group(), False) for match in _PAYOUT_NATIONAL_PHONE.finditer(candidate_text)
        )
    ):
        raise ValidationError(f"{field_label} darf keine Zahlungskoordinaten enthalten.")
    return value


class CreditPayout(models.Model):
    """Immutable append-only record of credit paid back to a participant."""

    class Method(models.TextChoices):
        BANK_TRANSFER = "bank_transfer", "Überweisung"
        CASH = "cash", "Bar"
        PAYPAL = "paypal", "PayPal"

    participant = models.ForeignKey(Participant, on_delete=models.RESTRICT, related_name="credit_payouts")
    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    method = models.CharField(max_length=20, choices=Method.choices)
    created_by = models.ForeignKey(
        get_user_model(),
        on_delete=models.PROTECT,
        related_name="credit_payouts_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    idempotency_key = models.UUIDField(unique=True, editable=False)
    external_reference = models.CharField(max_length=120, blank=True)
    note = models.CharField(max_length=180, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    amount=Round("amount", precision=2),
                    amount__gte=Decimal("0.01"),
                    amount__lte=Decimal("99999999.99"),
                ),
                name="credit_payout_amount_valid",
            )
        ]

    def clean(self):
        super().clean()
        for value in (self.external_reference, self.note):
            validate_credit_payout_metadata(value, "Referenz oder Notiz")

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValidationError("CreditPayout-Einträge sind unveränderlich.")
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("CreditPayout-Einträge können nicht gelöscht werden.")

    def __str__(self):
        return f"{self.participant}: {self.amount} ({self.created_at:%Y-%m-%d})"


class Expense(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Ausstehend"
        APPROVED = "approved", "Genehmigt"
        REJECTED = "rejected", "Abgelehnt"

    class AllocationMethod(models.TextChoices):
        NONE = "none", "Nicht umlegen"
        COST_CENTER = "cost_center", "Auf Kostenstelle umlegen"
        ALL_ACTIVE = "all_active", "Alle aktiven Teilnehmer"
        SELECTED = "selected", "Ausgewählte Teilnehmer"

    class CostCenter(models.TextChoices):
        FOOD_BREAKFAST = "food_breakfast", "Unterkunft/Verpflegung - Frühstück"
        FOOD_DINNER = "food_dinner", "Unterkunft/Verpflegung - Abendessen"
        FOOD_OTHER = "food_other", "Unterkunft/Verpflegung - Sonstiges"
        TRAVEL = "travel", "Fahrtkosten"
        MATERIALS = "materials", "Verbrauchsmaterial"
        RENT_OTHER = "rent_other", "Miete/sonstiges"

    camp = models.ForeignKey(Camp, on_delete=models.CASCADE, related_name="expenses")
    participant = models.ForeignKey(
        Participant,
        on_delete=models.CASCADE,
        related_name="expenses",
        null=True,
        blank=True,
        help_text="Optional, wenn ein Teilnehmer den Betrag vorgestreckt hat.",
    )
    category = models.CharField(max_length=120)
    description = models.CharField(max_length=180)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    receipt = models.FileField(upload_to="receipts/", blank=True, null=True, verbose_name="Rechnungsbeleg")
    paid_on = models.DateField(null=True, blank=True)
    reimbursable = models.BooleanField(default=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    rejection_reason = models.TextField(blank=True, help_text="Begründung der Ablehnung, sichtbar für den Teilnehmer.")
    allocation_method = models.CharField(max_length=20, choices=AllocationMethod.choices, default=AllocationMethod.NONE)
    cost_center = models.CharField(max_length=50, choices=CostCenter.choices, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(
        get_user_model(),
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_expenses",
    )

    class Meta:
        ordering = ["category", "description"]

    def __str__(self):
        return f"{self.camp}: {self.description}"


class ExpenseAllocation(TimeStampedModel):
    expense = models.ForeignKey(Expense, on_delete=models.CASCADE, related_name="allocations")
    participant = models.ForeignKey(Participant, on_delete=models.CASCADE, related_name="expense_allocations")
    amount = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        ordering = ["expense", "participant"]
        constraints = [
            models.UniqueConstraint(fields=["expense", "participant"], name="unique_expense_allocation"),
        ]

    def __str__(self):
        return f"{self.participant} -> {self.expense}: {self.amount}"


class MealSignup(TimeStampedModel):
    """Store one kiosk meal booking or retraction for a person and meal slot."""

    class Meal(models.TextChoices):
        BREAKFAST = "breakfast", "Frühstück"
        DINNER = "dinner", "Abendessen"

    class Status(models.TextChoices):
        ACTIVE = "active", "Gebucht"
        RETRACTED = "retracted", "Zurückgenommen"

    class Variant(models.TextChoices):
        NORMAL = "normal", "Mit Fleisch"
        VEGAN = "vegan", "Vegan"
        NORMAL_CHILD = "normal_child", "Mit Fleisch Kind"
        VEGAN_CHILD = "vegan_child", "Vegan Kind"

    participant = models.ForeignKey(Participant, on_delete=models.CASCADE, related_name="meal_signups")
    family_member = models.ForeignKey(
        ParticipantFamilyMember,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="meal_signups",
    )
    meal_date = models.DateField()
    meal = models.CharField(max_length=20, choices=Meal.choices)
    variant = models.CharField(max_length=20, choices=Variant.choices)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
    foerdersatz = models.DecimalField(
        max_digits=5,
        decimal_places=4,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("1"))],
    )
    retraction_version = models.PositiveBigIntegerField(default=0, editable=False)
    retracted_at = models.DateTimeField(null=True, blank=True)
    charge = models.ForeignKey(
        Charge,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="meal_signups",
    )

    class Meta:
        verbose_name = "Essensanmeldung"
        verbose_name_plural = "Essensanmeldungen"
        ordering = ["meal_date", "meal", "participant"]
        constraints = [
            models.UniqueConstraint(
                fields=["participant", "meal_date", "meal"],
                condition=models.Q(family_member__isnull=True),
                name="unique_meal_signup",
            ),
            models.UniqueConstraint(
                fields=["participant", "family_member", "meal_date", "meal"],
                condition=models.Q(family_member__isnull=False),
                name="unique_family_member_meal_signup",
            ),
        ]

    def __str__(self):
        return f"{self.participant}: {self.meal_date} {self.meal}"


class MealOrder(TimeStampedModel):
    """Track that the catering meal order for one camp day has been sent."""

    camp = models.ForeignKey(Camp, on_delete=models.CASCADE, related_name="meal_orders", verbose_name="Lager")
    meal_date = models.DateField(verbose_name="Mahlzeitentag")
    ordered_at = models.DateTimeField(default=timezone.now, verbose_name="Bestellt am")
    ordered_by = models.ForeignKey(
        get_user_model(),
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sent_meal_orders",
        verbose_name="Bestellt von",
    )
    is_sent = models.BooleanField(default=True)
    unmarked_at = models.DateTimeField(null=True, blank=True)
    unmarked_by = models.ForeignKey(
        get_user_model(),
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="unmarked_meal_orders",
    )

    class Meta:
        verbose_name = "Essensbestellung"
        verbose_name_plural = "Essensbestellungen"
        ordering = ["-meal_date"]
        constraints = [
            models.UniqueConstraint(fields=["camp", "meal_date"], name="unique_meal_order_per_camp_date"),
        ]

    def __str__(self):
        return f"{self.camp}: Bestellung {self.meal_date}"


class MealBookingOverride(TimeStampedModel):
    """Persist the explicit booking state for one camp day and meal type."""

    class State(models.TextChoices):
        OPEN = "open", "Offen"
        CLOSED = "closed", "Geschlossen"

    camp = models.ForeignKey(Camp, on_delete=models.CASCADE, related_name="meal_booking_overrides")
    meal_date = models.DateField()
    meal = models.CharField(max_length=20, choices=MealSignup.Meal.choices)
    state = models.CharField(max_length=10, choices=State.choices)
    changed_at = models.DateTimeField(default=timezone.now)
    changed_by = models.ForeignKey(
        get_user_model(),
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="meal_booking_overrides",
    )

    class Meta:
        ordering = ["meal_date", "meal"]
        constraints = [
            models.UniqueConstraint(
                fields=["camp", "meal_date", "meal"],
                name="unique_meal_booking_override",
            ),
        ]

    def __str__(self):
        return f"{self.camp}: {self.meal_date} {self.get_meal_display()} ({self.get_state_display()})"


class MealPlanEntry(TimeStampedModel):
    """Store the visible menu description for one camp meal slot."""

    camp = models.ForeignKey(Camp, on_delete=models.CASCADE, related_name="meal_plan_entries")
    meal_date = models.DateField()
    meal = models.CharField(max_length=20, choices=MealSignup.Meal.choices)
    description = models.TextField(blank=True)

    class Meta:
        verbose_name = "Speiseplan"
        verbose_name_plural = "Speisepläne"
        ordering = ["meal_date", "meal"]
        constraints = [
            models.UniqueConstraint(fields=["camp", "meal_date", "meal"], name="unique_meal_plan_entry"),
        ]

    def __str__(self):
        return f"{self.camp}: {self.get_meal_display()} {self.meal_date}"


class DrinkEntry(TimeStampedModel):
    class Drink(models.TextChoices):
        ICED_TEA = "iced_tea", "Eistee"
        SOFTDRINK = "softdrink", "Softdrink"
        WATER = "water", "Wasser"
        BEER = "beer", "Bier"

    participant = models.ForeignKey(Participant, on_delete=models.CASCADE, related_name="drink_entries")
    drink = models.CharField(max_length=20, choices=Drink.choices)
    quantity = models.PositiveIntegerField(default=1)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    foerdersatz = models.DecimalField(
        max_digits=5,
        decimal_places=4,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("1"))],
    )
    booked_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-booked_at", "participant"]

    @property
    def total(self):
        return Decimal(self.quantity) * self.unit_price

    def __str__(self):
        return f"{self.participant}: {self.get_drink_display()} x {self.quantity}"


class SettlementRun(TimeStampedModel):
    class RunType(models.TextChoices):
        MANUAL = "manual", "Manuell"
        DAILY_BACKUP = "daily_backup", "Tägliches Backup"

    camp = models.ForeignKey(Camp, on_delete=models.CASCADE, related_name="settlement_runs")
    version = models.PositiveIntegerField()
    run_type = models.CharField(max_length=20, choices=RunType.choices, default=RunType.MANUAL)
    calculated_by = models.ForeignKey(
        get_user_model(),
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="calculated_settlement_runs",
    )
    participant_count = models.PositiveIntegerField(default=0)
    total_gross = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    total_subsidy = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    total_due = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    total_paid = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    total_advanced = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    total_payouts = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    balance = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    cost_center_data = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-version"]
        constraints = [models.UniqueConstraint(fields=["camp", "version"], name="unique_settlement_run_version")]

    def __str__(self):
        return f"{self.camp}: Abrechnung V{self.version}"


class DailySettlementBackupSettings(TimeStampedModel):
    """Store the singleton schedule for automated settlement backup runs."""

    enabled = models.BooleanField(default=False)
    run_time = models.TimeField(default=time(5, 0))

    class Meta:
        verbose_name = "Tägliche Abrechnungs-Backup-Einstellung"
        verbose_name_plural = "Tägliche Abrechnungs-Backup-Einstellungen"

    def save(self, *args, **kwargs):
        self.pk = 1
        return super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        settings, _created = cls.objects.get_or_create(pk=1)
        return settings

    def __str__(self):
        status = "aktiv" if self.enabled else "inaktiv"
        return f"Tägliche Abrechnungs-Backups {status} um {self.run_time:%H:%M}"


class DailySettlementBackupLog(TimeStampedModel):
    """Record one attempted automated settlement backup for a camp and date."""

    class Status(models.TextChoices):
        RUNNING = "running", "Läuft"
        SUCCESS = "success", "Erfolgreich"
        FAILED = "failed", "Fehlgeschlagen"
        SKIPPED = "skipped", "Übersprungen"

    camp = models.ForeignKey(Camp, on_delete=models.SET_NULL, null=True, blank=True, related_name="daily_backup_logs")
    run_date = models.DateField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.RUNNING)
    settlement_run = models.ForeignKey(
        SettlementRun,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="daily_backup_logs",
    )
    backup_file = models.CharField(max_length=255, blank=True)
    error = models.TextField(blank=True)
    started_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-run_date", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["camp", "run_date"],
                condition=models.Q(camp__isnull=False),
                name="unique_daily_settlement_backup_per_camp_date",
            ),
            models.UniqueConstraint(
                fields=["run_date"],
                condition=models.Q(camp__isnull=True),
                name="unique_daily_settlement_backup_no_camp_date",
            ),
        ]

    def __str__(self):
        camp_name = str(self.camp) if self.camp else "Kein aktives Lager"
        return f"{camp_name}: {self.run_date} {self.get_status_display()}"


class Settlement(TimeStampedModel):
    run = models.ForeignKey(
        SettlementRun,
        on_delete=models.CASCADE,
        related_name="settlements",
        null=True,
        blank=True,
    )
    participant = models.ForeignKey(Participant, on_delete=models.RESTRICT, related_name="settlements")
    calculated_by = models.ForeignKey(get_user_model(), on_delete=models.SET_NULL, null=True, blank=True)
    participant_name = models.CharField(max_length=250, blank=True)
    participant_status = models.CharField(max_length=20, blank=True)
    total_gross = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    total_subsidy = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    total_due = models.DecimalField(max_digits=10, decimal_places=2)
    total_paid = models.DecimalField(max_digits=10, decimal_places=2)
    total_advanced = models.DecimalField(max_digits=10, decimal_places=2)
    total_payouts = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    balance = models.DecimalField(max_digits=10, decimal_places=2)
    data = models.JSONField(default=dict)

    class Meta:
        ordering = ["participant", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["run", "participant"],
                condition=models.Q(run__isnull=False),
                name="unique_participant_per_settlement_run",
            )
        ]

    def __str__(self):
        return f"{self.participant}: {self.balance}"


class ShiftQuerySet(models.QuerySet):
    """Guard bulk capacity updates that cannot create audit records."""

    def update(self, **kwargs: Any) -> int:
        if "required_slots" not in kwargs:
            return super().update(**kwargs)
        if not isinstance(kwargs["required_slots"], int):
            raise ValidationError("Kapazitätsänderungen müssen über den Dienst gespeichert werden.")
        with transaction.atomic():
            shift_ids = self.select_for_update().order_by("pk").values_list("pk", flat=True)
            for shift_id in shift_ids:
                assigned_count = ShiftAssignment.objects.filter(shift_id=shift_id).count()
                if kwargs["required_slots"] < assigned_count:
                    raise ValidationError("Die Kapazität darf nicht unter die bereits eingetragenen Personen sinken.")
            return super().update(**kwargs)

    def _update_capacity(self, required_slots: int) -> int:
        """Persist a value selected by the audited capacity-change service."""
        return super().update(required_slots=required_slots)


class Shift(TimeStampedModel):
    camp = models.ForeignKey(Camp, on_delete=models.CASCADE, related_name="shifts", verbose_name="Lager")
    name = models.CharField(max_length=120, verbose_name="Bezeichnung")
    description = models.TextField(blank=True, default="")
    date = models.DateField(verbose_name="Datum")
    start_time = models.TimeField(null=True, blank=True, verbose_name="Beginn")
    end_time = models.TimeField(null=True, blank=True, verbose_name="Ende")
    required_slots = models.PositiveIntegerField(default=1, verbose_name="Benötigte Plätze")
    assignment_revision = models.PositiveBigIntegerField(default=0, editable=False)
    objects = ShiftQuerySet.as_manager()

    class Meta:
        verbose_name = "Dienst"
        verbose_name_plural = "Dienste"
        ordering = ["date", "start_time", "name"]

    @property
    def is_full(self) -> bool:
        if hasattr(self, "assignments_count"):
            return self.assignments_count >= self.required_slots
        return self.assignments.count() >= self.required_slots

    def clean(self) -> None:
        """Reject direct capacity reductions below the current staffing count."""
        super().clean()
        if self.pk is not None and not getattr(self, "_allow_capacity_override", False):
            current_assignment_count = self.assignments.count()
            persisted_required_slots = (
                type(self).objects.filter(pk=self.pk).values_list("required_slots", flat=True).first()
            )
            if (
                persisted_required_slots is not None
                and self.required_slots != persisted_required_slots
                and self.required_slots < current_assignment_count
            ):
                raise ValidationError("Die Kapazität darf nicht unter die bereits eingetragenen Personen sinken.")

    def save(self, *args: Any, **kwargs: Any) -> None:
        """Enforce the capacity invariant again at the persistence boundary."""
        allow_capacity_override = getattr(self, "_allow_capacity_override", False)
        if self._state.adding:
            super().save(*args, **kwargs)
            return
        with transaction.atomic():
            persisted_shift = type(self).objects.select_for_update().get(pk=self.pk)
            assigned_count = ShiftAssignment.objects.filter(shift_id=self.pk).count()
            if (
                not allow_capacity_override
                and self.required_slots != persisted_shift.required_slots
                and self.required_slots < assigned_count
            ):
                raise ValidationError("Die Kapazität darf nicht unter die bereits eingetragenen Personen sinken.")
            super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.camp}: {self.date} {self.name}"


class DailyShiftTemplate(TimeStampedModel):
    camp = models.ForeignKey(Camp, on_delete=models.CASCADE, related_name="daily_shift_templates")
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True, default="")
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)
    required_slots = models.PositiveIntegerField(default=1)

    class Meta:
        verbose_name = "Dienstvorlage"
        verbose_name_plural = "Dienstvorlagen"
        ordering = ["start_time", "name"]

    def __str__(self):
        return f"{self.camp}: Täglich {self.name}"


class DailyShiftException(TimeStampedModel):
    template = models.ForeignKey(DailyShiftTemplate, on_delete=models.CASCADE, related_name="exceptions")
    date = models.DateField()
    is_skipped = models.BooleanField(default=False)
    custom_required_slots = models.PositiveIntegerField(null=True, blank=True)
    custom_start_time = models.TimeField(null=True, blank=True)
    custom_end_time = models.TimeField(null=True, blank=True)

    class Meta:
        ordering = ["date", "template"]
        constraints = [models.UniqueConstraint(fields=["template", "date"], name="unique_shift_exception")]

    def __str__(self):
        return f"Ausnahme am {self.date} für {self.template.name}"


class ShiftAssignmentQuerySet(models.QuerySet):
    """Keep identity-changing writes on validated model/service paths."""

    def update(self, **kwargs: Any) -> int:
        if {"shift", "shift_id", "participant", "participant_id", "family_member", "family_member_id"} & kwargs.keys():
            raise ValidationError("Identitätsänderungen an Diensten müssen über save() erfolgen.")
        return super().update(**kwargs)

    def delete(self):
        revision_increments = dict(
            self.values("shift_id").annotate(total=models.Count("pk")).values_list("shift_id", "total")
        )
        result = super().delete()
        for shift_id, increment in revision_increments.items():
            Shift.objects.filter(pk=shift_id).update(assignment_revision=F("assignment_revision") + increment)
        return result


class ShiftAssignmentManager(models.Manager["ShiftAssignment"]):
    """Validate cross-table ownership before Django's bulk insert bypasses save()."""

    def get_queryset(self) -> ShiftAssignmentQuerySet:
        return ShiftAssignmentQuerySet(self.model, using=self._db)

    def bulk_create(self, objs, *args: Any, **kwargs: Any):
        objs = list(objs)
        for assignment in objs:
            assignment.full_clean()
        created = super().bulk_create(objs, *args, **kwargs)
        revision_increments: dict[int, int] = {}
        for assignment in created:
            shift_id = assignment.shift_id
            revision_increments[shift_id] = revision_increments.get(shift_id, 0) + 1
        for shift_id, increment in revision_increments.items():
            Shift.objects.filter(pk=shift_id).update(assignment_revision=F("assignment_revision") + increment)
        return created


class ShiftAssignment(TimeStampedModel):
    shift = models.ForeignKey(Shift, on_delete=models.CASCADE, related_name="assignments")
    participant = models.ForeignKey(Participant, on_delete=models.CASCADE, related_name="shift_assignments")
    family_member = models.ForeignKey(
        ParticipantFamilyMember,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="shift_assignments",
    )
    offered_for_exchange = models.BooleanField(default=False)
    objects = ShiftAssignmentManager()

    class Meta:
        ordering = ["shift", "participant"]
        constraints = [
            models.UniqueConstraint(
                fields=["shift", "participant"],
                condition=models.Q(family_member__isnull=True),
                name="unique_shift_assignment",
            ),
            models.UniqueConstraint(
                fields=["shift", "participant", "family_member"],
                condition=models.Q(family_member__isnull=False),
                name="unique_family_member_shift_assignment",
            ),
        ]

    def clean(self) -> None:
        """Require the operational identity and shift to belong to one camp/account."""
        super().clean()
        if self.shift_id is not None and self.participant_id is not None:
            if self.shift.camp_id != self.participant.camp_id:
                raise ValidationError("Dienst und ausführende Person müssen zum selben Lager gehören.")
        if self.family_member_id is not None and self.family_member is not None:
            if self.family_member.guardian_id != self.participant_id:
                raise ValidationError("Die Begleitung gehört nicht zum Teilnehmerkonto.")
            if not self.family_member.is_active or self.family_member.role != ParticipantFamilyMember.Role.COMPANION:
                raise ValidationError("Nur aktive Begleitpersonen dürfen Dienste übernehmen.")

    def save(self, *args: Any, **kwargs: Any) -> None:
        """Validate Guardian ownership on every non-bulk assignment write."""
        previous_identity = None
        if self.pk is not None:
            previous_identity = (
                type(self)
                .objects.filter(pk=self.pk)
                .values_list("shift_id", "participant_id", "family_member_id")
                .first()
            )
        self.full_clean()
        super().save(*args, **kwargs)
        current_identity = (self.shift_id, self.participant_id, self.family_member_id)
        if previous_identity != current_identity:
            changed_shift_ids = {current_identity[0]}
            if previous_identity is not None:
                changed_shift_ids.add(previous_identity[0])
            for shift_id in changed_shift_ids:
                Shift.objects.filter(pk=shift_id).update(assignment_revision=F("assignment_revision") + 1)

    def delete(self, *args: Any, **kwargs: Any):
        """Advance the staffing revision when one assignment is removed."""
        shift_id = self.shift_id
        result = super().delete(*args, **kwargs)
        Shift.objects.filter(pk=shift_id).update(assignment_revision=F("assignment_revision") + 1)
        return result

    @property
    def operational_identity(self) -> Participant | ParticipantFamilyMember:
        """Return the person whose operational duty identity this assignment represents."""
        return self.family_member or self.participant

    @property
    def operational_display_name(self) -> str:
        """Return the canonical display name without exposing payer relationships."""
        return self.operational_identity.full_name

    def __str__(self):
        target = self.family_member or self.participant
        return f"{target} -> {self.shift}"


class ShiftAuditLogQuerySet(models.QuerySet):
    """Keep administrative shift audit rows immutable after creation."""

    def update(self, **kwargs: Any) -> int:
        raise ValidationError("Dienst-Audit-Einträge dürfen nicht verändert werden.")

    def delete(self):
        raise ValidationError("Dienst-Audit-Einträge dürfen nicht gelöscht werden.")


class ShiftAuditLog(models.Model):
    """Record append-only administrative changes to shift staffing."""

    class Action(models.TextChoices):
        ADDED = "added", "Eingetragen"
        REMOVED = "removed", "Ausgetragen"
        CAPACITY_OVERRIDE = "capacity_override", "Kapazität unterschritten"

    shift = models.ForeignKey(
        Shift,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_logs",
    )
    camp = models.ForeignKey(Camp, on_delete=models.PROTECT, related_name="shift_audit_logs")
    changed_by = models.ForeignKey(
        get_user_model(),
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="shift_audit_logs",
    )
    participant = models.ForeignKey(
        Participant,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="shift_audit_logs",
    )
    family_member = models.ForeignKey(
        ParticipantFamilyMember,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="shift_audit_logs",
    )
    action = models.CharField(max_length=32, choices=Action.choices)
    identity_reference_snapshot = models.CharField(max_length=241, blank=True)
    shift_id_snapshot = models.PositiveBigIntegerField(editable=False)
    shift_name_snapshot = models.CharField(max_length=120, editable=False)
    shift_date_snapshot = models.DateField(editable=False)
    before = models.JSONField(default=dict)
    after = models.JSONField(default=dict)
    capacity_override = models.BooleanField(default=False)
    historical_override = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    objects = ShiftAuditLogQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["shift", "-created_at"], name="shift_audit_shift_created"),
            models.Index(fields=["camp", "-created_at"], name="shift_audit_camp_created"),
        ]

    def save(self, *args: Any, **kwargs: Any) -> None:
        """Create one immutable audit row and reject subsequent model saves."""
        if not self._state.adding:
            raise ValidationError("Dienst-Audit-Einträge dürfen nicht verändert werden.")
        if self.shift_id is not None:
            shift = cast(Shift, self.shift)
            if self.camp_id != shift.camp_id:
                raise ValidationError("Das Audit-Lager muss dem Lager des Dienstes entsprechen.")
            self.shift_id_snapshot = self.shift_id
            self.shift_name_snapshot = shift.name
            self.shift_date_snapshot = shift.date
        if self.family_member_id is not None:
            self.identity_reference_snapshot = f"family-member:{self.family_member_id}"
        elif self.participant_id is not None:
            self.identity_reference_snapshot = f"participant:{self.participant_id}"
        else:
            self.identity_reference_snapshot = ""
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any):
        """Reject instance deletion so audit history remains append-only."""
        raise ValidationError("Dienst-Audit-Einträge dürfen nicht gelöscht werden.")

    @property
    def shift_reference(self) -> str:
        """Return the immutable operational shift reference for audit displays."""
        return f"{self.shift_name_snapshot} am {self.shift_date_snapshot:%d.%m.%Y} (#{self.shift_id_snapshot})"

    def __str__(self) -> str:
        return f"{self.get_action_display()}: {self.identity_reference_snapshot or self.shift_reference}"


class PushSubscription(TimeStampedModel):
    """Store one browser push capability for an admin or participant device."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="push_subscriptions",
        null=True,
        blank=True,
    )
    participant = models.ForeignKey(
        Participant,
        on_delete=models.CASCADE,
        related_name="push_subscriptions",
        null=True,
        blank=True,
    )
    family_member = models.ForeignKey(
        "ParticipantFamilyMember",
        on_delete=models.CASCADE,
        related_name="push_subscriptions",
        null=True,
        blank=True,
    )
    endpoint = models.URLField(max_length=2048, unique=True)  # noqa: DJ001
    p256dh = models.CharField(max_length=512)
    auth = models.CharField(max_length=512)
    device_name = models.CharField(max_length=80, default="Dieses Gerät")
    categories = models.JSONField(default=list)
    is_active = models.BooleanField(default=True)
    identity_verified = models.BooleanField(default=True)
    last_success_at = models.DateTimeField(null=True, blank=True)
    failure_count = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["device_name", "created_at"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(user__isnull=False, participant__isnull=True, family_member__isnull=True)
                    | models.Q(user__isnull=True, participant__isnull=False, family_member__isnull=True)
                    | models.Q(user__isnull=True, participant__isnull=True, family_member__isnull=False)
                ),
                name="push_subscription_exactly_one_owner",
            )
        ]

    def clean(self):
        """Validate the endpoint against the current outbound push policy."""
        super().clean()
        if not is_allowed_push_endpoint(self.endpoint):
            raise ValidationError({"endpoint": PUSH_ENDPOINT_ERROR})

    def save(self, *args, **kwargs):
        """Persist only endpoints allowed by the configured push-origin policy."""
        if not is_allowed_push_endpoint(self.endpoint):
            raise ValidationError({"endpoint": PUSH_ENDPOINT_ERROR})
        return super().save(*args, **kwargs)

    def __str__(self) -> str:
        owner = self.user_id or self.participant_id or self.family_member_id
        return f"Push-Gerät {self.device_name} ({owner})"


class PushMessage(TimeStampedModel):
    """Store a reliable, idempotent push-delivery attempt in the database outbox."""

    class Status(models.TextChoices):
        PENDING = "pending", "Ausstehend"
        PROCESSING = "processing", "In Verarbeitung"
        SENT = "sent", "Gesendet"
        FAILED = "failed", "Fehlgeschlagen"

    subscription = models.ForeignKey(PushSubscription, on_delete=models.CASCADE, related_name="messages")
    camp = models.ForeignKey(Camp, on_delete=models.SET_NULL, related_name="push_messages", null=True, blank=True)
    feature_id = models.CharField(max_length=40, blank=True)
    account_recovery = models.ForeignKey(
        AccountRecoveryToken,
        on_delete=models.CASCADE,
        related_name="push_messages",
        null=True,
        blank=True,
    )
    category = models.CharField(max_length=40)
    title = models.CharField(max_length=120)
    body = models.CharField(max_length=300)
    target_url = models.CharField(max_length=500)
    dedupe_key = models.CharField(max_length=180)
    scheduled_for = models.DateTimeField(default=timezone.now)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    processing_started_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    sent_at = models.DateTimeField(null=True, blank=True)
    last_error_code = models.CharField(max_length=40, blank=True)

    class Meta:
        ordering = ["scheduled_for", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["subscription", "dedupe_key"], name="unique_push_message_dedupe"),
        ]
        indexes = [models.Index(fields=["status", "next_attempt_at"], name="push_due_idx")]

    def __str__(self) -> str:
        return f"{self.category}: {self.title}"


class CampAnnouncement(TimeStampedModel):
    """Store explicit announcements displayed to participants in the kiosk."""

    camp = models.ForeignKey(Camp, on_delete=models.CASCADE, related_name="announcements")
    title = models.CharField(max_length=160)
    body = models.TextField(max_length=10_000)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_announcements",
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.camp.name}: {self.title}"
