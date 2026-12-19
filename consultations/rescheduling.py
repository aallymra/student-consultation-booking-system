from datetime import timedelta

from django.utils import timezone

from .models import Booking, RescheduleRequest


RESCHEDULE_TIME_LIMIT = timedelta(hours=2)
RESCHEDULE_TIME_LIMIT_MESSAGE = (
    "Rescheduling is not allowed within 2 hours of the consultation."
)


def is_rescheduling_allowed(booking, now=None):
    now = now or timezone.now()
    return booking.slot.start_time - now >= RESCHEDULE_TIME_LIMIT


def is_reschedule_slot_available(
    booking,
    proposed_slot,
    exclude_request=None,
    now=None,
):
    now = now or timezone.now()

    if (
        proposed_slot.lecturer_id != booking.slot.lecturer_id
        or proposed_slot.pk == booking.slot_id
        or proposed_slot.start_time <= now
    ):
        return False

    if Booking.objects.filter(
        slot=proposed_slot,
        status__in=["Pending", "Approved"],
    ).exists():
        return False

    pending_requests = RescheduleRequest.objects.filter(
        proposed_slot=proposed_slot,
        status="Pending",
    )
    if exclude_request is not None:
        pending_requests = pending_requests.exclude(pk=exclude_request.pk)

    return not pending_requests.exists()
