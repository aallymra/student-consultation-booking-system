from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import Exists, F, OuterRef
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .models import Booking, ConsultationSlot, RescheduleRequest
from .rescheduling import (
    RESCHEDULE_TIME_LIMIT_MESSAGE,
    STUDENT_SCHEDULE_CONFLICT_MESSAGE,
    has_student_schedule_conflict,
    is_reschedule_slot_available,
    is_rescheduling_allowed,
    lock_lecturer_schedule,
    lock_student_schedule,
)


def _requester_role(user):
    if hasattr(user, "student"):
        return "Student"
    if hasattr(user, "lecturer"):
        return "Lecturer"
    return None


def _return_url(role):
    return "my_bookings" if role == "Student" else "lecturer_upcoming_consultations"


def _booking_for_requester(booking_id, request, role, lock=False):
    bookings = Booking.objects.select_related("slot", "slot__lecturer")
    if lock:
        bookings = bookings.select_for_update()
    if role == "Student":
        bookings = bookings.filter(student=request.user.student)
    else:
        bookings = bookings.filter(slot__lecturer=request.user.lecturer)
    return get_object_or_404(bookings, pk=booking_id, status="Approved")


def _available_slots_for_booking(booking, now):
    active_bookings = Booking.objects.filter(
        slot__lecturer=OuterRef("lecturer_id"),
        status__in=["Pending", "Approved"],
        slot__start_time__lt=OuterRef("end_time"),
        slot__end_time__gt=OuterRef("start_time"),
    ).exclude(
        pk=booking.pk,
    )
    pending_reschedule_requests = RescheduleRequest.objects.filter(
        proposed_slot__lecturer=OuterRef("lecturer_id"),
        status="Pending",
        proposed_slot__start_time__lt=OuterRef("end_time"),
        proposed_slot__end_time__gt=OuterRef("start_time"),
    )
    return ConsultationSlot.objects.filter(
        lecturer=booking.slot.lecturer,
        consultation_date__gte=timezone.localdate(),
        start_time__gt=now,
        end_time__gt=F("start_time"),
    ).exclude(
        pk=booking.slot_id,
    ).annotate(
        has_active_booking=Exists(active_bookings),
        has_pending_reschedule=Exists(pending_reschedule_requests),
    ).filter(
        has_active_booking=False,
        has_pending_reschedule=False,
    ).order_by(
        "consultation_date",
        "start_time",
    )


@login_required
def reschedule_booking(request, booking_id):
    role = _requester_role(request.user)
    if role is None:
        return redirect("login")

    booking = _booking_for_requester(booking_id, request, role)
    return_url = _return_url(role)

    if not is_rescheduling_allowed(booking):
        messages.error(request, RESCHEDULE_TIME_LIMIT_MESSAGE)
        return redirect(return_url)

    if RescheduleRequest.objects.filter(
        booking=booking,
        status="Pending",
    ).exists():
        messages.error(request, "A reschedule request is already awaiting approval.")
        return redirect(return_url)

    now = timezone.now()
    available_slots = _available_slots_for_booking(booking, now)

    if request.method == "POST":
        reason = (request.POST.get("reason") or "").strip()
        if not reason:
            messages.error(request, "Please provide a reason for rescheduling.")
            return redirect("reschedule_booking", booking_id=booking.id)
        if len(reason) > 500:
            messages.error(
                request,
                "The reschedule reason must be 500 characters or fewer.",
            )
            return redirect("reschedule_booking", booking_id=booking.id)

        try:
            slot_id = int(request.POST.get("slot_id", ""))
        except (TypeError, ValueError):
            slot_id = None

        try:
            with transaction.atomic():
                lock_lecturer_schedule(booking.slot.lecturer_id)
                lock_student_schedule(booking.student_id)
                booking = _booking_for_requester(
                    booking_id,
                    request,
                    role,
                    lock=True,
                )
                if not is_rescheduling_allowed(booking):
                    messages.error(request, RESCHEDULE_TIME_LIMIT_MESSAGE)
                    return redirect(return_url)

                if RescheduleRequest.objects.filter(
                    booking=booking,
                    status="Pending",
                ).exists():
                    messages.error(
                        request,
                        "A reschedule request is already awaiting approval.",
                    )
                    return redirect(return_url)

                proposed_slot = ConsultationSlot.objects.select_for_update().filter(
                    pk=slot_id,
                    lecturer=booking.slot.lecturer,
                ).first()
                if (
                    proposed_slot is not None
                    and has_student_schedule_conflict(
                        booking.student_id,
                        proposed_slot,
                        exclude_booking=booking,
                    )
                ):
                    messages.error(
                        request,
                        STUDENT_SCHEDULE_CONFLICT_MESSAGE,
                    )
                    return redirect("reschedule_booking", booking_id=booking.id)

                if (
                    proposed_slot is None
                    or not is_reschedule_slot_available(
                        booking,
                        proposed_slot,
                        now=timezone.now(),
                    )
                ):
                    messages.error(
                        request,
                        "That consultation slot is no longer available.",
                    )
                    return redirect("reschedule_booking", booking_id=booking.id)

                if role == "Lecturer":
                    booking.slot = proposed_slot
                    booking.save(update_fields=["slot"])
                    RescheduleRequest.objects.create(
                        booking=booking,
                        proposed_slot=proposed_slot,
                        reason=reason,
                        requester_role=role,
                        status="Approved",
                    )
                else:
                    RescheduleRequest.objects.create(
                        booking=booking,
                        proposed_slot=proposed_slot,
                        reason=reason,
                        requester_role=role,
                    )
        except IntegrityError:
            if role == "Lecturer":
                messages.error(request, "That consultation slot is no longer available.")
            else:
                messages.error(
                    request,
                    "A reschedule request is already awaiting approval for this booking or slot.",
                )
            return redirect(return_url)

        if role == "Student":
            messages.success(
                request,
                "Your reschedule request has been sent to the lecturer.",
            )
        else:
            messages.success(
                request,
                "The consultation was rescheduled successfully.",
            )
        return redirect(return_url)

    return render(
        request,
        "student/reschedule_booking.html",
        {
            "booking": booking,
            "available_slots": available_slots,
            "requester_role": role,
        },
    )


@login_required
def review_reschedule_request(request, request_id):
    if request.method != "POST":
        role = _requester_role(request.user)
        return redirect(_return_url(role) if role else "login")

    role = _requester_role(request.user)
    if role is None:
        return redirect("login")

    decision = request.POST.get("decision")
    if decision not in ["Approve", "Reject"]:
        messages.error(request, "Invalid reschedule response.")
        return redirect(_return_url(role))

    request_filter = {
        "pk": request_id,
        "status": "Pending",
        "requester_role": "Lecturer" if role == "Student" else "Student",
    }
    if role == "Student":
        request_filter["booking__student"] = request.user.student
        return_url = "my_bookings"
    else:
        request_filter["booking__slot__lecturer"] = request.user.lecturer
        return_url = "lecturer_booking_requests"

    reschedule_request = get_object_or_404(
        RescheduleRequest.objects.select_related(
            "booking",
            "booking__slot",
            "proposed_slot",
        ),
        **request_filter,
    )

    with transaction.atomic():
        lock_lecturer_schedule(reschedule_request.booking.slot.lecturer_id)
        lock_student_schedule(reschedule_request.booking.student_id)
        reschedule_request = get_object_or_404(
            RescheduleRequest.objects.select_for_update().select_related(
                "booking",
                "booking__slot",
                "proposed_slot",
            ),
            **request_filter,
        )
        booking = Booking.objects.select_for_update().select_related("slot").get(
            pk=reschedule_request.booking_id
        )

        if booking.status != "Approved":
            reschedule_request.status = "Cancelled"
            reschedule_request.save(update_fields=["status"])
            messages.error(request, "This booking is no longer eligible for rescheduling.")
            return redirect(return_url)

        if decision == "Reject":
            reschedule_request.status = "Rejected"
            reschedule_request.save(update_fields=["status"])
            messages.success(request, "The reschedule request was rejected.")
            return redirect(return_url)

        if not is_rescheduling_allowed(booking):
            reschedule_request.status = "Cancelled"
            reschedule_request.save(update_fields=["status"])
            messages.error(request, RESCHEDULE_TIME_LIMIT_MESSAGE)
            return redirect(return_url)

        proposed_slot = ConsultationSlot.objects.select_for_update().get(
            pk=reschedule_request.proposed_slot_id
        )
        if has_student_schedule_conflict(
            booking.student_id,
            proposed_slot,
            exclude_booking=booking,
        ):
            reschedule_request.status = "Rejected"
            reschedule_request.save(update_fields=["status"])
            messages.error(
                request,
                STUDENT_SCHEDULE_CONFLICT_MESSAGE,
            )
            return redirect(return_url)

        if not is_reschedule_slot_available(
            booking,
            proposed_slot,
            exclude_request=reschedule_request,
        ):
            reschedule_request.status = "Rejected"
            reschedule_request.save(update_fields=["status"])
            messages.error(
                request,
                "The proposed slot is no longer available. The original booking is unchanged.",
            )
            return redirect(return_url)

        booking.slot = proposed_slot
        booking.save(update_fields=["slot"])
        reschedule_request.status = "Approved"
        reschedule_request.save(update_fields=["status"])

    messages.success(request, "The consultation was rescheduled successfully.")
    return redirect(return_url)
