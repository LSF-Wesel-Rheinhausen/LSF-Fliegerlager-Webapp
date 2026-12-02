import json
import logging
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Any, cast

import requests
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from pywebpush import WebPushException, webpush

from .models import (
    AccountRecoveryToken,
    Camp,
    Charge,
    Expense,
    KioskActionAuditLog,
    MealBookingOverride,
    MealOrder,
    MealSignup,
    Participant,
    ParticipantBookingLink,
    ParticipantFamilyMember,
    PushMessage,
    PushSubscription,
    Shift,
    ShiftAssignment,
)
from .permissions import ADMIN_GROUP, EDITOR_GROUP, HUEBERS_GROUP
from .push_endpoints import is_allowed_push_endpoint
from .recovery_tokens import (
    RECOVERY_TOKEN_PLACEHOLDER,
    activate_account_recovery_push_token,
    complete_account_recovery_push_delivery,
    consume_account_recovery_token,
    create_account_recovery_token,
    recovery_owner_is_active,
    retry_account_recovery_push_delivery,
    terminally_fail_account_recovery_push_delivery,
)

logger = logging.getLogger(__name__)

PARTICIPANT_CATEGORIES: dict[str, str] = {
    "shifts": "Dienste und Diensttausch",
    "booking_links": "Partner-Vollmachten und Buchungen",
    "meal_deadlines": "Essensfristen",
    "expense_status": "Status eigener Auslagen",
}
ADMIN_CATEGORIES: dict[str, str] = {
    "expenses_admin": "Neue Auslagenanträge",
    "enrollments_admin": "Neue Anmeldegenehmigungen",
    "open_shifts_admin": "Offene Dienste",
    "meal_orders_admin": "Offene Essensbestellungen",
}
ALL_CATEGORIES = {**PARTICIPANT_CATEGORIES, **ADMIN_CATEGORIES}
SECURITY_CATEGORY = "account_security"
PARTICIPANT_FEATURES = {
    "shifts": "shifts",
    "booking_links": "partners",
    "meal_deadlines": "meals",
    "expense_status": "expenses",
    "announcement": "notifications",
}
RETRY_DELAYS = (60, 300, 1800, 7200, 21600)
PROCESSING_LEASE = timedelta(minutes=15)
PUSH_DELIVERY_TIMEOUT_SECONDS = 5
User = get_user_model()


class _NoRedirectSession(requests.Session):
    """Force pywebpush requests to return redirects instead of following them."""

    def request(self, *args: Any, **kwargs: Any):
        kwargs["allow_redirects"] = False
        return super().request(*args, **kwargs)


@dataclass(frozen=True)
class PushDeliveryResult:
    """Summarize one bounded worker delivery batch."""

    sent: int = 0
    retried: int = 0
    failed: int = 0
    removed_subscriptions: int = 0


def allowed_categories(*, participant_owner: bool) -> dict[str, str]:
    """Return the category menu for a participant or administrative owner."""
    return PARTICIPANT_CATEGORIES if participant_owner else ADMIN_CATEGORIES


def queue_participant_notification(
    participant: Participant,
    *,
    category: str,
    title: str,
    body: str,
    target_url: str,
    dedupe_key: str,
    scheduled_for: Any | None = None,
) -> int:
    """Queue one idempotent message for each eligible participant device."""
    subscriptions = [
        subscription
        for subscription in PushSubscription.objects.filter(
            Q(participant=participant) | Q(family_member__guardian=participant, family_member__is_active=True),
            is_active=True,
        )
        if category in subscription.categories
    ]
    feature_id = PARTICIPANT_FEATURES.get(category)
    return _queue_for_subscriptions(
        subscriptions,
        category=category,
        title=title,
        body=body,
        target_url=target_url,
        dedupe_key=dedupe_key,
        scheduled_for=scheduled_for,
        camp=participant.camp if feature_id else None,
        feature_id=feature_id or "",
    )


def queue_user_notification(
    user: Any,
    *,
    category: str,
    title: str,
    body: str,
    target_url: str,
    dedupe_key: str,
    scheduled_for: Any | None = None,
) -> int:
    """Queue one idempotent message for each eligible administrative device."""
    subscriptions = [
        subscription
        for subscription in user.push_subscriptions.filter(is_active=True)
        if category in subscription.categories
    ]
    return _queue_for_subscriptions(
        subscriptions,
        category=category,
        title=title,
        body=body,
        target_url=target_url,
        dedupe_key=dedupe_key,
        scheduled_for=scheduled_for,
    )


@transaction.atomic
def _queue_for_subscriptions(
    subscriptions: Any,
    *,
    category: str,
    title: str,
    body: str,
    target_url: str,
    dedupe_key: str,
    scheduled_for: Any | None,
    account_recovery: AccountRecoveryToken | None = None,
    camp: Camp | None = None,
    feature_id: str = "",
) -> int:
    if not settings.WEB_PUSH_ENABLED:
        return 0
    if category not in {*ALL_CATEGORIES, SECURITY_CATEGORY}:
        raise ValueError("Unsupported push category")
    if category in PARTICIPANT_FEATURES:
        from .feature_controls import feature_enabled

        expected_feature = PARTICIPANT_FEATURES[category]
        if camp is None or feature_id != expected_feature:
            return 0
        camp = Camp.objects.select_for_update().filter(pk=camp.pk).first()
        if camp is None or not feature_enabled(camp, "notifications") or not feature_enabled(camp, feature_id):
            return 0
    if not target_url.startswith("/") or target_url.startswith("//"):
        raise ValueError("Push target URL must be a same-origin relative path")
    due_at = scheduled_for or timezone.now()
    created = 0
    for subscription in subscriptions:
        _message, was_created = PushMessage.objects.get_or_create(
            subscription=subscription,
            dedupe_key=dedupe_key,
            defaults={
                "category": category,
                "title": title[:120],
                "body": body[:300],
                "target_url": target_url[:500],
                "scheduled_for": due_at,
                "next_attempt_at": due_at,
                "account_recovery": account_recovery,
                "camp": camp,
                "feature_id": feature_id,
            },
        )
        created += int(was_created)
    return created


def queue_account_recovery_push(
    owner: Any,
    *,
    kind: str,
    title: str,
    body: str,
    target_url: str,
    kiosk_mode: str | None = None,
) -> int:
    """Queue a mandatory security message for every active device owned by one account."""
    if kind == AccountRecoveryToken.Kind.USER_PASSWORD:
        owner_filter = {"user": owner}
    elif kind == AccountRecoveryToken.Kind.FAMILY_MEMBER_PIN:
        owner_filter = {"family_member": owner}
    else:
        owner_filter = {"participant": owner}
    recovery_filter = {} if kind == AccountRecoveryToken.Kind.USER_PASSWORD else {"identity_verified": True}
    subscriptions = PushSubscription.objects.filter(is_active=True, **owner_filter, **recovery_filter)
    created = 0
    for subscription in subscriptions:
        recovery = create_account_recovery_token(kind=kind, owner=owner, kiosk_mode=kiosk_mode)
        queued = _queue_for_subscriptions(
            [subscription],
            category=SECURITY_CATEGORY,
            title=title,
            body=body,
            target_url=target_url,
            dedupe_key=f"account-recovery:{recovery.pk}",
            scheduled_for=None,
            account_recovery=recovery,
        )
        if not queued:
            recovery.delete()
        created += queued
    return created


def _subscription_owner_is_eligible(subscription: PushSubscription) -> bool:
    """Recheck the persisted subscription owner without using a stale relation cache."""
    if not subscription.is_active:
        return False
    if subscription.user_id is not None:
        return User.objects.filter(pk=subscription.user_id, is_active=True).exists()
    if subscription.participant_id is not None:
        participant = Participant.objects.select_related("camp").filter(pk=subscription.participant_id).first()
        return participant is not None and recovery_owner_is_active(
            AccountRecoveryToken.Kind.PARTICIPANT_PIN, participant
        )
    if subscription.family_member_id is not None:
        family_member = (
            ParticipantFamilyMember.objects.select_related("guardian", "guardian__camp")
            .filter(pk=subscription.family_member_id)
            .first()
        )
        return family_member is not None and recovery_owner_is_active(
            AccountRecoveryToken.Kind.FAMILY_MEMBER_PIN, family_member
        )
    return False


def _terminally_fail_locked_push(message: PushMessage, error_code: str) -> None:
    message.status = PushMessage.Status.FAILED
    message.last_error_code = error_code
    message.processing_started_at = None
    message.attempts += 1
    message.save(update_fields=["status", "last_error_code", "processing_started_at", "attempts", "updated_at"])


@transaction.atomic
def _authorize_push_delivery(message_id: int) -> tuple[PushMessage, PushSubscription, str | None] | None:
    """Authorize and activate a claimed delivery atomically before network I/O.

    Recovery deliveries use the global owner/PIN/token/subscription/message lock
    order. The transaction ends before ``webpush``.
    """
    message_data = (
        PushMessage.objects.filter(pk=message_id, status=PushMessage.Status.PROCESSING)
        .values("subscription_id", "account_recovery_id", "category", "target_url", "camp_id", "feature_id")
        .first()
    )
    if message_data is None:
        return None
    recovery_id = cast(int | None, message_data["account_recovery_id"])
    if recovery_id is not None:
        subscription_snapshot = PushSubscription.objects.filter(pk=message_data["subscription_id"]).first()
        endpoint_is_allowed = bool(
            subscription_snapshot is not None and is_allowed_push_endpoint(subscription_snapshot.endpoint)
        )
        recovery_message_is_valid = bool(
            message_data["category"] == SECURITY_CATEGORY and RECOVERY_TOKEN_PLACEHOLDER in message_data["target_url"]
        )
        if not endpoint_is_allowed or not recovery_message_is_valid:
            consume_account_recovery_token(recovery_id)
            if subscription_snapshot is not None and not endpoint_is_allowed:
                PushSubscription.objects.filter(pk=subscription_snapshot.pk).update(
                    is_active=False, updated_at=timezone.now()
                )
            message = (
                PushMessage.objects.select_for_update()
                .filter(pk=message_id, status=PushMessage.Status.PROCESSING)
                .first()
            )
            if message is not None:
                _terminally_fail_locked_push(message, "recovery_unavailable")
            return None
        raw_token = activate_account_recovery_push_token(
            recovery_id,
            subscription_id=message_data["subscription_id"],
        )
        if raw_token is None:
            consume_account_recovery_token(recovery_id)
        message = (
            PushMessage.objects.select_for_update().filter(pk=message_id, status=PushMessage.Status.PROCESSING).first()
        )
        subscription = PushSubscription.objects.filter(pk=message_data["subscription_id"]).first()
        if message is None or subscription is None or raw_token is None:
            if raw_token is not None:
                consume_account_recovery_token(recovery_id)
            if message is not None:
                _terminally_fail_locked_push(message, "recovery_unavailable")
            return None
        return message, subscription, raw_token
    if message_data["category"] in PARTICIPANT_FEATURES:
        from .feature_controls import feature_enabled

        camp_id = cast(int | None, message_data["camp_id"])
        feature_id = message_data["feature_id"]
        expected_feature = PARTICIPANT_FEATURES[message_data["category"]]
        if not camp_id or feature_id != expected_feature:
            message = (
                PushMessage.objects.select_for_update()
                .filter(pk=message_id, status=PushMessage.Status.PROCESSING)
                .first()
            )
            if message is not None:
                _terminally_fail_locked_push(message, "feature_unattributed")
            return None
        camp = Camp.objects.filter(pk=camp_id).first()
        if camp is None or not feature_enabled(camp, "notifications") or not feature_enabled(camp, feature_id):
            message = (
                PushMessage.objects.select_for_update()
                .filter(pk=message_id, status=PushMessage.Status.PROCESSING)
                .first()
            )
            if message is not None:
                _terminally_fail_locked_push(message, "feature_disabled")
            return None
    subscription = PushSubscription.objects.select_for_update().filter(pk=message_data["subscription_id"]).first()
    if subscription is None:
        return None
    message = (
        PushMessage.objects.select_for_update().filter(pk=message_id, status=PushMessage.Status.PROCESSING).first()
    )
    if message is None:
        return None
    eligible = _subscription_owner_is_eligible(subscription)
    eligibility_error = "subscription_ineligible"
    if not is_allowed_push_endpoint(subscription.endpoint):
        PushSubscription.objects.filter(pk=subscription.pk).update(is_active=False, updated_at=timezone.now())
        subscription.is_active = False
        eligible = False
        eligibility_error = "invalid_endpoint"

    if not eligible:
        _terminally_fail_locked_push(message, eligibility_error)
        return None
    return message, subscription, None


def _administrative_users(*, include_meal_managers: bool = False) -> Any:
    group_names = [ADMIN_GROUP, EDITOR_GROUP]
    if include_meal_managers:
        group_names.append(HUEBERS_GROUP)
    return User.objects.filter(is_active=True).filter(Q(is_superuser=True) | Q(groups__name__in=group_names)).distinct()


def notify_expense_submitted(expense: Expense) -> None:
    """Notify administrators that a participant expense awaits review."""
    participant = expense.participant
    if participant is None:
        return
    for user in _administrative_users():
        queue_user_notification(
            user,
            category="expenses_admin",
            title="Neue Auslage",
            body=f"{participant.full_name} hat eine Auslage über {expense.amount:.2f} EUR eingereicht.",
            target_url=f"/expenses/{expense.pk}/approve/",
            dedupe_key=f"expense:{expense.pk}:pending",
        )


def notify_participant_registration_submitted(participant: Participant) -> None:
    """Notify administrators that a kiosk registration awaits approval."""
    if participant.status != Participant.Status.PENDING_APPROVAL:
        return
    for user in _administrative_users():
        queue_user_notification(
            user,
            category="enrollments_admin",
            title="Neue Registrierungsanfrage",
            body=f"{participant.full_name} wartet für {participant.camp.name} auf Freigabe.",
            target_url=f"/camps/{participant.camp_id}/#pending-registrations",
            dedupe_key=f"participant-registration:{participant.pk}:pending",
        )


def notify_expense_status(expense: Expense) -> None:
    """Notify the requesting participant about an approved or rejected expense."""
    participant = expense.participant
    if participant is None or expense.status not in {Expense.Status.APPROVED, Expense.Status.REJECTED}:
        return
    status_label = "genehmigt" if expense.status == Expense.Status.APPROVED else "abgelehnt"
    amount = f"{expense.amount:.2f}".replace(".", ",")
    queue_participant_notification(
        participant,
        category="expense_status",
        title=f"Auslage {status_label}",
        body=f"Deine Auslage über {amount} EUR wurde {status_label}.",
        target_url="/kiosk/",
        dedupe_key=f"expense:{expense.pk}:{expense.status}",
    )


def notify_booking_link(
    link: ParticipantBookingLink,
    *,
    event: str,
    actor_id: int,
    actor_display_name: str,
) -> None:
    """Notify a participant using the actor name captured under the pair lock."""
    if event == "invited":
        recipient = link.invitee
        title = "Neue Partner-Vollmacht"
        body = f"{actor_display_name} möchte eine gegenseitige Partner-Vollmacht für dieses Lager einrichten."
    else:
        recipient = link.invitee if actor_id == link.inviter_id else link.inviter
        labels = {"accepted": "angenommen", "declined": "abgelehnt", "revoked": "aufgelöst"}
        if event not in labels:
            raise ValueError("Unsupported booking-link event")
        title = "Partner-Vollmacht geändert"
        body = f"{actor_display_name} hat die Partner-Vollmacht {labels[event]}."
    queue_participant_notification(
        recipient,
        category="booking_links",
        title=title,
        body=body,
        target_url="/kiosk/partners/",
        dedupe_key=f"booking-link:{link.pk}:{event}",
    )


def notify_linked_booking(
    charge: Charge,
    *,
    actor_id: int,
    actor_display_name: str,
    cancelled: bool,
) -> None:
    """Notify the other participant affected by a linked kiosk booking.

    Args:
        charge: Charge created for one participant by a linked participant.
        actor_id: Primary key of the participant who performed the action.
        actor_display_name: Immutable name snapshot taken while the actor row was locked.
        cancelled: Whether the current action cancelled rather than created the charge.
    """
    original_booker = charge.kiosk_booked_by
    if original_booker is None or original_booker.pk == charge.participant_id:
        return
    if actor_id == charge.participant_id:
        recipient = original_booker
    elif actor_id == original_booker.pk:
        recipient = charge.participant
    else:
        return
    action = "storniert" if cancelled else "gebucht"
    queue_participant_notification(
        recipient,
        category="booking_links",
        title=f"Buchung {action}",
        body=f"{actor_display_name} hat {charge.description} für dich {action}.",
        target_url="/kiosk/",
        dedupe_key=f"linked-booking:{charge.pk}:{'cancelled' if cancelled else 'created'}",
    )


def notify_kiosk_partner_action(audit_log: KioskActionAuditLog) -> None:
    """Notify the affected account about one committed partner-authorized change."""
    recipient = audit_log.target_participant
    if recipient is None or audit_log.actor_participant_id == recipient.pk:
        return
    queue_participant_notification(
        recipient,
        category="booking_links",
        title="Partnerkonto geändert",
        body=(f"{audit_log.actor_display_name}: {audit_log.get_action_display()} für {audit_log.target_display_name}."),
        target_url="/kiosk/partners/",
        dedupe_key=f"kiosk-partner-action:{audit_log.pk}",
    )


def notify_shift_exchange(
    assignment: ShiftAssignment,
    *,
    event: str,
    actor: Participant,
    previous_participant: Participant | None = None,
    previous_family_member: Any | None = None,
) -> None:
    """Notify eligible participants about an offered or completed shift exchange."""
    family_member = assignment.family_member if assignment.family_member_id else None
    actor_display_name = family_member.full_name if family_member is not None else actor.full_name
    if event == "offered":
        for participant in assignment.shift.camp.participants.filter(archived_at__isnull=True).exclude(pk=actor.pk):
            queue_participant_notification(
                participant,
                category="shifts",
                title="Dienst zum Tausch angeboten",
                body=f'{actor_display_name} bietet "{assignment.shift.name}" am {assignment.shift.date:%d.%m.%Y} an.',
                target_url="/kiosk/shifts/",
                dedupe_key=f"shift:{assignment.shift_id}:exchange:{assignment.pk}:offered",
            )
        return
    if event == "taken" and previous_participant is not None:
        previous_display_name = (
            previous_family_member.full_name if previous_family_member is not None else previous_participant.full_name
        )
        queue_participant_notification(
            previous_participant,
            category="shifts",
            title="Dienst übernommen",
            body=(
                f'{actor_display_name} hat den Dienst von {previous_display_name} "{assignment.shift.name}" übernommen.'
            ),
            target_url="/kiosk/shifts/",
            dedupe_key=f"shift:{assignment.shift_id}:exchange:{assignment.pk}:taken",
        )
        return
    raise ValueError("Unsupported shift exchange event")


def _reminder_time(shift_date: Any, start_time: Any | None) -> tuple[Any, Any]:
    timezone_value = timezone.get_current_timezone()
    if start_time is None:
        event_at = timezone.make_aware(datetime.combine(shift_date, time(23, 59)), timezone_value)
        due_at = timezone.make_aware(datetime.combine(shift_date, time(9, 0)), timezone_value)
        return due_at, event_at
    event_at = timezone.make_aware(datetime.combine(shift_date, start_time), timezone_value)
    return event_at - timedelta(hours=1), event_at


def generate_scheduled_notifications(*, now: Any | None = None) -> int:
    """Create all currently due shift and meal reminders idempotently."""
    current = now or timezone.now()
    today = timezone.localdate(current)
    created = 0
    assignments = ShiftAssignment.objects.select_related(
        "participant", "participant__camp", "family_member", "shift", "shift__camp"
    ).filter(
        shift__date__gte=today,
        shift__date__lte=today + timedelta(days=1),
        participant__archived_at__isnull=True,
    )
    for assignment in assignments:
        due_at, event_at = _reminder_time(assignment.shift.date, assignment.shift.start_time)
        if due_at <= current < event_at:
            identity = assignment.operational_identity
            identity_key = (
                f"family:{assignment.family_member_id}"
                if assignment.family_member_id is not None
                else f"participant:{assignment.participant_id}"
            )
            created += queue_participant_notification(
                assignment.participant,
                category="shifts",
                title="Dienst beginnt bald",
                body=f'{identity.full_name}: "{assignment.shift.name}" beginnt in einer Stunde.',
                target_url="/kiosk/shifts/",
                dedupe_key=f"shift:{assignment.shift_id}:identity:{identity_key}:reminder",
                scheduled_for=due_at,
            )

    shifts = Shift.objects.select_related("camp").filter(date__gte=today, date__lte=today + timedelta(days=1))
    for shift in shifts:
        due_at, event_at = _reminder_time(shift.date, shift.start_time)
        if due_at > current or current >= event_at or shift.assignments.count() >= shift.required_slots:
            continue
        for user in _administrative_users():
            created += queue_user_notification(
                user,
                category="open_shifts_admin",
                title="Dienst noch nicht besetzt",
                body=f'"{shift.name}" ist noch nicht vollständig besetzt.',
                target_url=f"/camps/{shift.camp_id}/shifts/",
                dedupe_key=f"shift:{shift.pk}:open",
                scheduled_for=due_at,
            )

    meal_date = today + timedelta(days=1)
    manually_closed_camp_ids = set(
        MealBookingOverride.objects.filter(
            meal_date=meal_date,
            meal=MealSignup.Meal.DINNER,
            state=MealBookingOverride.State.CLOSED,
        ).values_list("camp_id", flat=True)
    )
    sent_order_camp_ids = set(
        MealOrder.objects.filter(meal_date=meal_date, is_sent=True).values_list("camp_id", flat=True)
    )
    for camp in Camp.objects.filter(
        is_active=True,
        starts_on__lte=meal_date,
        ends_on__gte=meal_date,
    ):
        cutoff_at = timezone.make_aware(datetime.combine(today, camp.meal_booking_cutoff_time))
        due_at = cutoff_at - timedelta(hours=1)
        if not due_at <= current < cutoff_at:
            continue
        if (
            camp.meal_participant_reminders_enabled
            and camp.pk not in manually_closed_camp_ids
            and camp.pk not in sent_order_camp_ids
        ):
            booked_ids = MealSignup.objects.filter(
                participant__camp=camp,
                meal_date=meal_date,
                meal=MealSignup.Meal.DINNER,
                status=MealSignup.Status.ACTIVE,
                family_member__isnull=True,
            ).values_list("participant_id", flat=True)
            for participant in camp.participants.filter(archived_at__isnull=True).exclude(pk__in=booked_ids):
                created += queue_participant_notification(
                    participant,
                    category="meal_deadlines",
                    title="Abendessen für morgen prüfen",
                    body=(
                        f"Die unverbindliche Richtzeit ist {camp.meal_booking_cutoff_time:%H:%M} Uhr; "
                        "Buchungen bleiben bis zur manuellen Sperre möglich."
                    ),
                    target_url="/kiosk/#meal-calendar",
                    dedupe_key=f"meal:{camp.pk}:{meal_date}:participant:{participant.pk}:deadline",
                    scheduled_for=due_at,
                )
        if camp.meal_order_reminders_enabled and camp.pk not in sent_order_camp_ids:
            for user in _administrative_users(include_meal_managers=True):
                created += queue_user_notification(
                    user,
                    category="meal_orders_admin",
                    title="Essensbestellung noch offen",
                    body=f"Die Bestellung für {meal_date:%d.%m.%Y} wurde noch nicht als versandt markiert.",
                    target_url=f"/camps/{camp.pk}/meals/",
                    dedupe_key=f"meal-order:{camp.pk}:{meal_date}:open",
                    scheduled_for=due_at,
                )
    return created


def send_due_push_messages(*, batch_size: int = 50) -> PushDeliveryResult:
    """Deliver one bounded outbox batch without exposing push capabilities in logs."""
    now = timezone.now()
    PushMessage.objects.filter(
        status=PushMessage.Status.PROCESSING,
        processing_started_at__lt=now - PROCESSING_LEASE,
    ).update(
        status=PushMessage.Status.PENDING,
        processing_started_at=None,
        next_attempt_at=now,
    )
    messages = list(
        PushMessage.objects.select_related("subscription", "account_recovery")
        .filter(status=PushMessage.Status.PENDING, next_attempt_at__lte=now)
        .order_by("next_attempt_at", "pk")[:batch_size]
    )
    sent = retried = failed = removed = 0
    with _NoRedirectSession() as requests_session:
        for message in messages:
            claimed = PushMessage.objects.filter(
                pk=message.pk,
                status=PushMessage.Status.PENDING,
                next_attempt_at__lte=now,
            ).update(status=PushMessage.Status.PROCESSING, processing_started_at=now)
            if not claimed:
                continue
            authorized = _authorize_push_delivery(message.pk)
            if authorized is None:
                failed += 1
                continue
            message, subscription, raw_token = authorized
            target_url = message.target_url
            recovery_id = message.account_recovery_id
            if message.account_recovery_id is not None:
                assert raw_token is not None
                target_url = target_url.replace(RECOVERY_TOKEN_PLACEHOLDER, raw_token)
            try:
                response = webpush(
                    subscription_info={
                        "endpoint": subscription.endpoint,
                        "keys": {"p256dh": subscription.p256dh, "auth": subscription.auth},
                    },
                    data=json.dumps(
                        {
                            "title": message.title,
                            "body": message.body,
                            "url": target_url,
                            "tag": message.dedupe_key,
                        },
                        ensure_ascii=False,
                    ),
                    vapid_private_key=settings.WEB_PUSH_VAPID_PRIVATE_KEY,
                    vapid_claims={"sub": settings.WEB_PUSH_VAPID_SUBJECT},
                    requests_session=requests_session,
                    timeout=PUSH_DELIVERY_TIMEOUT_SECONDS,
                    ttl=(
                        min(86400, max(1, int(getattr(settings, "ACCOUNT_RECOVERY_TIMEOUT_SECONDS", 3600))))
                        if message.account_recovery_id is not None
                        else 86400
                    ),
                )
                status_code = getattr(response, "status_code", None)
                if isinstance(status_code, int) and 300 <= status_code < 400:
                    raise WebPushException("Push endpoint returned a redirect.", response=response)
            except (WebPushException, requests.RequestException) as error:
                status_code = getattr(getattr(error, "response", None), "status_code", None)
                error_code = (
                    "redirect"
                    if isinstance(status_code, int) and 300 <= status_code < 400
                    else str(status_code or "delivery_error")
                )[:40]
                is_removed_subscription = status_code in {404, 410}
                subscription_was_revoked = (
                    recovery_id is not None and not PushSubscription.objects.filter(pk=subscription.pk).exists()
                )
                ambiguous_recovery_delivery = (
                    recovery_id is not None and status_code is None and not subscription_was_revoked
                )
                if recovery_id is not None and (
                    ambiguous_recovery_delivery
                    or is_removed_subscription
                    or subscription_was_revoked
                    or message.attempts + 1 >= len(RETRY_DELAYS)
                ):
                    subscription_removed, attempts = terminally_fail_account_recovery_push_delivery(
                        recovery_id=recovery_id,
                        subscription_id=subscription.pk,
                        message_id=message.pk,
                        error_code=error_code,
                        remove_subscription=is_removed_subscription,
                        preserve_capability=ambiguous_recovery_delivery,
                    )
                    if subscription_removed:
                        removed += 1
                    else:
                        failed += 1
                    logger.warning(
                        "Push delivery failed",
                        extra={
                            "push_message_id": message.pk,
                            "status_code": status_code,
                            "attempt": attempts,
                        },
                    )
                    continue
                if recovery_id is not None:
                    attempts = retry_account_recovery_push_delivery(
                        recovery_id=recovery_id,
                        subscription_id=subscription.pk,
                        message_id=message.pk,
                        error_code=error_code,
                        next_attempt_at=now + timedelta(seconds=RETRY_DELAYS[message.attempts]),
                    )
                    if attempts is None:
                        failed += 1
                    else:
                        retried += 1
                    continue
                with transaction.atomic():
                    locked_subscription = (
                        PushSubscription.objects.select_for_update().filter(pk=subscription.pk).first()
                    )
                    locked_message = PushMessage.objects.select_for_update().filter(pk=message.pk).first()
                    if locked_message is None:
                        failed += 1
                        continue
                    if (
                        locked_message.status == PushMessage.Status.FAILED
                        and locked_message.last_error_code == "feature_disabled"
                    ):
                        failed += 1
                        continue
                    if is_removed_subscription:
                        if locked_message.account_recovery_id is not None:
                            consume_account_recovery_token(locked_message.account_recovery_id)
                        if locked_subscription is not None:
                            locked_subscription.delete()
                        removed += 1
                        continue
                    locked_message.attempts += 1
                    locked_message.processing_started_at = None
                    locked_message.last_error_code = error_code
                    if locked_message.attempts >= len(RETRY_DELAYS):
                        locked_message.status = PushMessage.Status.FAILED
                        if locked_message.account_recovery_id is not None:
                            consume_account_recovery_token(locked_message.account_recovery_id)
                        failed += 1
                    else:
                        locked_message.status = PushMessage.Status.PENDING
                        locked_message.next_attempt_at = now + timedelta(
                            seconds=RETRY_DELAYS[locked_message.attempts - 1]
                        )
                        retried += 1
                    locked_message.save(
                        update_fields=[
                            "attempts",
                            "last_error_code",
                            "status",
                            "processing_started_at",
                            "next_attempt_at",
                            "updated_at",
                        ]
                    )
                logger.warning(
                    "Push delivery failed",
                    extra={
                        "push_message_id": locked_message.pk,
                        "status_code": status_code,
                        "attempt": locked_message.attempts,
                    },
                )
                continue

            if recovery_id is not None:
                if complete_account_recovery_push_delivery(
                    recovery_id=recovery_id,
                    subscription_id=subscription.pk,
                    message_id=message.pk,
                    sent_at=now,
                ):
                    sent += 1
                else:
                    failed += 1
                continue
            with transaction.atomic():
                locked_subscription = PushSubscription.objects.select_for_update().filter(pk=subscription.pk).first()
                locked_message = PushMessage.objects.select_for_update().filter(pk=message.pk).first()
                if locked_message is None:
                    failed += 1
                    continue
                if (
                    locked_message.status == PushMessage.Status.FAILED
                    and locked_message.last_error_code == "feature_disabled"
                ):
                    failed += 1
                    continue
                if locked_subscription is None:
                    failed += 1
                    continue
                locked_message.status = PushMessage.Status.SENT
                locked_message.processing_started_at = None
                locked_message.sent_at = now
                locked_message.attempts += 1
                locked_message.last_error_code = ""
                locked_message.save(
                    update_fields=[
                        "status",
                        "processing_started_at",
                        "sent_at",
                        "attempts",
                        "last_error_code",
                        "updated_at",
                    ]
                )
                locked_subscription.last_success_at = now
                locked_subscription.failure_count = 0
                locked_subscription.save(update_fields=["last_success_at", "failure_count", "updated_at"])
            sent += 1
    return PushDeliveryResult(sent=sent, retried=retried, failed=failed, removed_subscriptions=removed)


def cleanup_push_messages(*, now: Any | None = None) -> int:
    """Delete completed outbox metadata after the documented retention period."""
    cutoff = (now or timezone.now()) - timedelta(days=30)
    deleted, _details = PushMessage.objects.filter(
        status__in=[PushMessage.Status.SENT, PushMessage.Status.FAILED],
        updated_at__lt=cutoff,
    ).delete()
    return deleted


@transaction.atomic
def queue_information_push_batch(
    *,
    camp: Camp,
    participant_ids: list[int | str],
    title: str,
    body: str,
    target_url: str = "/kiosk/",
) -> int:
    """Enqueue PushMessages for registered devices of selected participants in a camp."""
    p_ids = [int(p_id) for p_id in participant_ids]
    if not p_ids:
        return 0
    from .feature_controls import feature_enabled

    locked_camp = Camp.objects.select_for_update().filter(pk=camp.pk).first()
    if locked_camp is None or not feature_enabled(locked_camp, "notifications"):
        return 0
    camp = locked_camp

    subscriptions = PushSubscription.objects.filter(
        Q(participant_id__in=p_ids) | Q(family_member__guardian_id__in=p_ids, family_member__is_active=True),
        is_active=True,
    )

    created_count = 0
    now = timezone.now()
    batch_ts = int(now.timestamp())
    for subscription in subscriptions:
        dedupe_key = f"info:{camp.pk}:{batch_ts}:{subscription.pk}"
        PushMessage.objects.get_or_create(
            subscription=subscription,
            dedupe_key=dedupe_key,
            defaults={
                "category": "announcement",
                "title": title[:120],
                "body": body[:300],
                "target_url": target_url,
                "scheduled_for": now,
                "next_attempt_at": now,
                "camp": camp,
                "feature_id": "notifications",
            },
        )
        created_count += 1
    return created_count
