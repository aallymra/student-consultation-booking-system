from datetime import timedelta

from django.db.models import F
from django.utils import timezone

from .models import Booking, Lecturer, RescheduleRequest, Student


RESCHEDULE_TIME_LIMIT = timedelta(hours=2)
RESCHEDULE_TIME_LIMIT_MESSAGE = (
    "Rescheduling is not allowed within 2 hours of the consultation."
)
STUDENT_SCHEDULE_CONFLICT_MESSAGE = (
    "You already have another consultation during this time."
)


def lock_lecturer_schedule(lecturer_id):
    updated = Lecturer.objects.filter(pk=lecturer_id).update(
        schedule_lock=F("schedule_lock") + 1,
    )
    if not updated:
        raise Lecturer.DoesNotExist(f"Lecturer {lecturer_id} does not exist.")


def lock_student_schedule(student_id):
    Student.objects.select_for_update().get(pk=student_id)


def is_rescheduling_allowed(booking, now=None):
    now = now or timezone.now()
    return booking.slot.start_time - now >= RESCHEDULE_TIME_LIMIT


def has_student_schedule_conflict(student_id, proposed_slot, exclude_booking=None):
    overlapping_bookings = Booking.objects.filter(
        student_id=student_id,
        status__in=["Pending", "Approved"],
        slot__start_time__lt=proposed_slot.end_time,
        slot__end_time__gt=proposed_slot.start_time,
    )
    if exclude_booking is not None:
        overlapping_bookings = overlapping_bookings.exclude(
            pk=exclude_booking.pk,
        )
    return overlapping_bookings.exists()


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

    return not has_schedule_conflict(
        proposed_slot,
        exclude_booking=booking,
        exclude_request=exclude_request,
    )


def has_schedule_conflict(
    proposed_slot,
    exclude_booking=None,
    exclude_request=None,
):
    overlapping_bookings = Booking.objects.filter(
        slot__lecturer_id=proposed_slot.lecturer_id,
        status__in=["Pending", "Approved"],
        slot__start_time__lt=proposed_slot.end_time,
        slot__end_time__gt=proposed_slot.start_time,
    )
    if exclude_booking is not None:
        overlapping_bookings = overlapping_bookings.exclude(pk=exclude_booking.pk)
    if overlapping_bookings.exists():
        return True

    pending_requests = RescheduleRequest.objects.filter(
        proposed_slot__lecturer_id=proposed_slot.lecturer_id,
        status="Pending",
        proposed_slot__start_time__lt=proposed_slot.end_time,
        proposed_slot__end_time__gt=proposed_slot.start_time,
    )
    if exclude_request is not None:
        pending_requests = pending_requests.exclude(pk=exclude_request.pk)

    return pending_requests.exists()
