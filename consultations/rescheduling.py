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
        or proposed_slot.end_time <= proposed_slot.start_time
    ):
        return False

    overlapping_bookings = Booking.objects.filter(
        slot__lecturer=proposed_slot.lecturer,
        status__in=["Pending", "Approved"],
        slot__start_time__lt=proposed_slot.end_time,
        slot__end_time__gt=proposed_slot.start_time,
    ).exclude(pk=booking.pk)
    if overlapping_bookings.exists():
        return False

    pending_requests = RescheduleRequest.objects.filter(
        proposed_slot__lecturer=proposed_slot.lecturer,
        status="Pending",
        proposed_slot__start_time__lt=proposed_slot.end_time,
        proposed_slot__end_time__gt=proposed_slot.start_time,
    )
    if exclude_request is not None:
        pending_requests = pending_requests.exclude(pk=exclude_request.pk)

    return not pending_requests.exists()
