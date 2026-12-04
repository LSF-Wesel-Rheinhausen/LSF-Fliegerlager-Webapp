from datetime import time
from unittest.mock import patch

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from pywebpush import WebPushException

from billing.feature_controls import suppress_queued_feature_messages
from billing.models import CampFeatureOverride, PushMessage, PushSubscription, Shift, ShiftAssignment
from billing.notifications import (
    generate_scheduled_notifications,
    queue_participant_notification,
    send_due_push_messages,
)
from tests.factories import CampFactory, ParticipantFactory


@pytest.mark.django_db
@pytest.mark.parametrize("raises", [False, True])
@patch("billing.notifications.webpush")
def test_disabling_feature_during_delivery_stays_terminal_after_result_and_reenable(webpush, raises, settings):
    settings.WEB_PUSH_ENABLED = True
    participant = ParticipantFactory()
    camp = participant.camp
    subscription = PushSubscription.objects.create(
        participant=participant,
        endpoint="https://push.example.test/disabled-in-flight",
        p256dh="public-key",
        auth="auth-key",
        categories=["shifts"],
    )
    assert (
        queue_participant_notification(
            participant,
            category="shifts",
            title="Dienst",
            body="Erinnerung",
            target_url="/kiosk/shifts/",
            dedupe_key=f"in-flight-{raises}",
        )
        == 1
    )
    message = PushMessage.objects.get(subscription=subscription)

    def disable_during_request(**_kwargs):
        CampFeatureOverride.objects.update_or_create(camp=camp, feature_id="shifts", defaults={"enabled": False})
        assert suppress_queued_feature_messages(camp, {"shifts"}) == 1
        if raises:
            raise WebPushException("temporary failure")
        return None

    webpush.side_effect = disable_during_request
    result = send_due_push_messages()

    assert result.failed == 1
    message.refresh_from_db()
    assert message.status == PushMessage.Status.FAILED
    assert message.last_error_code == "feature_disabled"

    CampFeatureOverride.objects.filter(camp=camp, feature_id="shifts").update(enabled=True)
    webpush.reset_mock()
    assert send_due_push_messages().failed == 0
    webpush.assert_not_called()
    message.refresh_from_db()
    assert message.status == PushMessage.Status.FAILED


@pytest.mark.django_db
def test_scheduled_shift_reminders_load_participant_camp_without_per_assignment_queries(settings):
    settings.WEB_PUSH_ENABLED = False
    camp = CampFactory()
    now = timezone.make_aware(timezone.datetime(2026, 7, 20, 11, 0))
    for participant_index in range(2):
        participant = ParticipantFactory(camp=camp)
        shift = Shift.objects.create(
            camp=camp,
            name=f"Dienst {participant_index}",
            date=now.date(),
            start_time=time(12, 0),
            required_slots=1,
        )
        ShiftAssignment.objects.create(shift=shift, participant=participant)

    with CaptureQueriesContext(connection) as queries:
        generate_scheduled_notifications(now=now)

    camp_selects = [
        query["sql"]
        for query in queries.captured_queries
        if 'FROM "billing_camp"' in query["sql"] and query["sql"].lstrip().upper().startswith("SELECT")
    ]
    # One camp scan serves meal reminders; the assignment loop must not fetch
    # the participant's camp once for each row.
    assert len(camp_selects) == 1
