from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.utils import timezone
from django.db import IntegrityError, transaction
from django.db.models import Exists, F, OuterRef, Prefetch
from django.contrib import messages

from .models import ConsultationSlot, Booking, Lecturer, RescheduleRequest
from .rescheduling import (
    STUDENT_SCHEDULE_CONFLICT_MESSAGE,
    has_schedule_conflict,
    has_student_schedule_conflict,
    lock_lecturer_schedule,
    lock_student_schedule,
)


@login_required
def view_available_slots(request):

    if not hasattr(request.user, "student"):
        return redirect("login")

    today = timezone.localdate()
    now = timezone.now()

    lecturers = Lecturer.objects.select_related(
        "user"
    ).all()

    selected_lecturer_id = request.GET.get("lecturer")

    selected_lecturer = None

    if selected_lecturer_id:
        selected_lecturer = get_object_or_404(
            Lecturer,
            id=selected_lecturer_id
        )
    elif lecturers.exists():
        selected_lecturer = lecturers.first()

    active_bookings = Booking.objects.filter(
        slot__lecturer_id=OuterRef("lecturer_id"),
        status__in=["Pending", "Approved"],
        slot__start_time__lt=OuterRef("end_time"),
        slot__end_time__gt=OuterRef("start_time"),
    )
    pending_reschedule_requests = RescheduleRequest.objects.filter(
        proposed_slot__lecturer_id=OuterRef("lecturer_id"),
        status="Pending",
        proposed_slot__start_time__lt=OuterRef("end_time"),
        proposed_slot__end_time__gt=OuterRef("start_time"),
    )

    available_slots = ConsultationSlot.objects.annotate(
        is_booked=Exists(active_bookings),
        has_pending_reschedule=Exists(pending_reschedule_requests)
    ).filter(
        consultation_date__gte=today,
        start_time__gt=now,
        end_time__gt=F("start_time"),
        is_booked=False,
        has_pending_reschedule=False
    )

    if selected_lecturer:
        available_slots = available_slots.filter(
            lecturer=selected_lecturer
        )
    else:
        available_slots = available_slots.none()

    available_slots = available_slots.select_related(
        "lecturer",
        "lecturer__user"
    ).order_by(
        "consultation_date",
        "start_time"
    )

    context = {
        "lecturers": lecturers,
        "selected_lecturer": selected_lecturer,
        "available_slots": available_slots,
    }

    return render(
        request,
        "student/available_slots.html",
        context
    )

@login_required
def request_consultation(request, slot_id):

    if not hasattr(request.user, "student"):
        return redirect("login")

    slot = get_object_or_404(
        ConsultationSlot,
        id=slot_id
    )

    if (
        slot.consultation_date < timezone.localdate()
        or slot.start_time <= timezone.now()
    ):
        messages.error(
            request,
            "This consultation slot has already passed."
        )
        return redirect("available_slots")

    if request.method == "POST":

        purpose = request.POST.get("purpose", "").strip()
        notes = request.POST.get("notes", "").strip()
        consultation_type = request.POST.get("consultation_type")

        if not purpose:
            messages.error(request, "Please enter the consultation purpose.")
            return redirect("available_slots")

        if consultation_type not in ["Online", "Face-to-face"]:
            messages.error(request, "Invalid consultation type.")
            return redirect("available_slots")

        try:
            with transaction.atomic():
                lecturer_id = slot.lecturer_id
                lock_lecturer_schedule(lecturer_id)
                student_id = request.user.student.pk
                lock_student_schedule(student_id)
                slot = get_object_or_404(
                    ConsultationSlot.objects.select_for_update(),
                    id=slot_id,
                    lecturer_id=lecturer_id,
                )
                if (
                    slot.consultation_date < timezone.localdate()
                    or slot.start_time <= timezone.now()
                ):
                    messages.error(
                        request,
                        "This consultation slot has already passed."
                    )
                    return redirect("available_slots")

                if has_student_schedule_conflict(student_id, slot):
                    messages.error(
                        request,
                        STUDENT_SCHEDULE_CONFLICT_MESSAGE,
                    )
                    return redirect("available_slots")

                if has_schedule_conflict(slot):
                    messages.error(request, "This slot is no longer available.")
                    return redirect("available_slots")

                Booking.objects.create(
                    student_id=student_id,
                    slot=slot,
                    purpose=purpose,
                    notes=notes,
                    consultation_type=consultation_type
                )
        except IntegrityError:
            messages.error(request, "This slot is no longer available.")
            return redirect("available_slots")

        messages.success(request, "Consultation request submitted successfully!")
        return redirect("available_slots")

    return render(
        request,
        "student/request_consultation.html",
        {"slot": slot}
    )

@login_required
def view_my_bookings(request):

    if not hasattr(request.user, "student"):
        return redirect("login")

    pending_reschedule_requests = RescheduleRequest.objects.filter(
        status="Pending"
    ).select_related("proposed_slot")
    lecturer_reschedules = RescheduleRequest.objects.filter(
        status="Approved",
        requester_role="Lecturer",
    ).select_related("proposed_slot").order_by("-requested_at")

    my_bookings = Booking.objects.filter(
        student=request.user.student
    ).select_related(
        "slot",
        "slot__lecturer",
        "slot__lecturer__user"
    ).prefetch_related(
        Prefetch(
            "reschedule_requests",
            queryset=pending_reschedule_requests,
            to_attr="pending_reschedule_requests",
        ),
        Prefetch(
            "reschedule_requests",
            queryset=lecturer_reschedules,
            to_attr="lecturer_reschedules",
        ),
    ).order_by("-booking_date")

    context = {
        "my_bookings": my_bookings
    }

    return render(
        request,
        "student/my_bookings.html",
        context
    )

@login_required
def cancel_consultation(request, booking_id):

    if not hasattr(request.user, "student"):
        return redirect("login")

    if request.method == "POST":

        booking = get_object_or_404(
            Booking,
            id=booking_id,
            student=request.user.student
        )

        if booking.status not in ["Pending", "Approved"]:
            messages.error(
                request,
                "This booking cannot be cancelled."
            )
            return redirect("my_bookings")

        booking.status = "Cancelled"
        booking.save()
        RescheduleRequest.objects.filter(
            booking=booking,
            status="Pending"
        ).update(status="Cancelled")

        messages.success(
            request,
            "Consultation booking cancelled successfully!"
        )

        return redirect("my_bookings")

    return redirect("my_bookings")