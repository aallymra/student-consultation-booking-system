from datetime import datetime, time, timedelta

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import Prefetch
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date

from .forms import ConsultationDetailsForm
from .models import ConsultationSlot, Booking, RescheduleRequest
from .rescheduling import (
    STUDENT_SCHEDULE_CONFLICT_MESSAGE,
    has_student_schedule_conflict,
    lock_lecturer_schedule,
    lock_student_schedule,
)


@login_required
def lecturer_availability(request):

    if not hasattr(request.user, "lecturer"):
        return redirect("login")

    lecturer = request.user.lecturer
    today = timezone.localdate()

    if request.method == "POST":

        consultation_date = request.POST.get("consultation_date")
        start_time = request.POST.get("start_time")
        end_time = request.POST.get("end_time")

        try:
            date_value = datetime.strptime(
                consultation_date, "%Y-%m-%d"
            ).date()

            start_value = datetime.strptime(
                start_time, "%H:%M"
            ).time()

            end_value = datetime.strptime(
                end_time, "%H:%M"
            ).time()

        except (ValueError, TypeError):
            messages.error(request, "Please enter valid date and time.")
            return redirect("lecturer_availability")

        if date_value < timezone.localdate():
            messages.error(request, "Please select a future date.")
            return redirect("lecturer_availability")

        start_datetime = timezone.make_aware(
            datetime.combine(date_value, start_value)
        )

        end_datetime = timezone.make_aware(
            datetime.combine(date_value, end_value)
        )

        if start_datetime <= timezone.now():
            messages.error(request, "Please select a future date and time.")
            return redirect("lecturer_availability")

        if end_datetime <= start_datetime:
            messages.error(request, "End time must be after start time.")
            return redirect("lecturer_availability")

        with transaction.atomic():
            lock_lecturer_schedule(lecturer.pk)
            overlapping_slots = ConsultationSlot.objects.filter(
                lecturer=lecturer,
                start_time__lt=end_datetime,
                end_time__gt=start_datetime
            )

            if overlapping_slots.exists():
                messages.error(
                    request,
                    "You already have a slot during this time."
                )
                return redirect("lecturer_availability")

            ConsultationSlot.objects.create(
                lecturer=lecturer,
                consultation_date=date_value,
                start_time=start_datetime,
                end_time=end_datetime
            )

        messages.success(request, "Consultation slot added successfully!")
        return redirect(
            f"{request.path}?date={date_value.isoformat()}"
        )

    requested_date = parse_date(request.GET.get("date", ""))
    requested_week = parse_date(request.GET.get("week", ""))

    if requested_week:
        week_start = requested_week - timedelta(
            days=(requested_week.weekday() + 1) % 7
        )
        selected_date = requested_date
        if (
            selected_date is None
            or selected_date < week_start
            or selected_date > week_start + timedelta(days=4)
        ):
            selected_date = week_start
    else:
        selected_date = requested_date or today
        if selected_date.weekday() in (4, 5):
            selected_date += timedelta(days=6 - selected_date.weekday())
        week_start = selected_date - timedelta(
            days=(selected_date.weekday() + 1) % 7
        )

    week_end = week_start + timedelta(days=4)
    active_bookings = Booking.objects.filter(
        status__in=["Pending", "Approved"]
    ).order_by("booking_date")
    slots = ConsultationSlot.objects.filter(
        lecturer=lecturer
    ).order_by(
        "consultation_date",
        "start_time"
    )
    weekly_slots = list(slots.filter(
        consultation_date__range=(week_start, week_end)
    ).prefetch_related(
        Prefetch(
            "booking_set",
            queryset=active_bookings,
            to_attr="active_bookings"
        )
    ).order_by(
        "consultation_date",
        "start_time"
    ))

    weekdays = []
    for day_offset in range(5):
        day = week_start + timedelta(days=day_offset)
        day_slots = [
            slot for slot in weekly_slots
            if slot.consultation_date == day
        ]
        weekdays.append({
            "date": day,
            "slots": day_slots,
            "selected": day == selected_date,
        })

    label_end = week_end
    if week_start.month == label_end.month and week_start.year == label_end.year:
        week_label = (
            f"{week_start.day}–{label_end.day} "
            f"{label_end.strftime('%B %Y')}"
        )
    else:
        week_label = (
            f"{week_start.day} {week_start.strftime('%B %Y')}–"
            f"{label_end.day} {label_end.strftime('%B %Y')}"
        )

    return render(
        request,
        "lecturer/availability.html",
        {
            "slots": slots,
            "weekdays": weekdays,
            "selected_date": selected_date,
            "week_start": week_start,
            "week_end": week_end,
            "week_label": week_label,
            "previous_week": week_start - timedelta(days=7),
            "next_week": week_start + timedelta(days=7),
            "previous_selected_date": selected_date - timedelta(days=7),
            "next_selected_date": selected_date + timedelta(days=7),
            "today": today,
            "selected_slots": next(
                day["slots"] for day in weekdays
                if day["date"] == selected_date
            ),
        }
    )

@login_required
def lecturer_booking_requests(request):

    if not hasattr(request.user, "lecturer"):
        return redirect("login")

    lecturer = request.user.lecturer
    all_bookings = Booking.objects.filter(
        slot__lecturer=lecturer
    ).select_related(
        "student",
        "student__user",
        "slot"
    )

    status_counts = {
        "All": all_bookings.count(),
        "Pending": all_bookings.filter(status="Pending").count(),
        "Approved": all_bookings.filter(status="Approved").count(),
        "Rejected": all_bookings.filter(status="Rejected").count(),
    }

    active_status = request.GET.get("status", "All")
    if active_status not in status_counts:
        active_status = "All"

    bookings = all_bookings
    if active_status != "All":
        bookings = bookings.filter(status=active_status)
    bookings = bookings.order_by("-booking_date")

    pending_reschedule_requests = RescheduleRequest.objects.filter(
        booking__slot__lecturer=lecturer,
        booking__status="Approved",
        requester_role="Student",
        status="Pending",
    ).select_related(
        "booking",
        "booking__student",
        "booking__student__user",
        "booking__slot",
        "proposed_slot",
    )

    today = timezone.localdate()
    week_start = today - timedelta(days=today.weekday())
    if today.weekday() >= 5:
        week_start += timedelta(days=7)
    week_end = week_start + timedelta(days=4)
    weekly_slots = list(ConsultationSlot.objects.filter(
        lecturer=lecturer,
        consultation_date__range=(week_start, week_end)
    ).order_by("consultation_date", "start_time"))

    weekly_availability = []
    for day_offset in range(5):
        day = week_start + timedelta(days=day_offset)
        day_slots = [
            slot for slot in weekly_slots
            if slot.consultation_date == day
        ]
        weekly_availability.append({
            "date": day,
            "slots": day_slots,
        })

    return render(
        request,
        "lecturer/booking_requests.html",
        {
            "bookings": bookings,
            "status_counts": status_counts,
            "status_tabs": [
                {"value": "All", "label": "All", "count": status_counts["All"]},
                {
                    "value": "Pending",
                    "label": "Pending",
                    "count": status_counts["Pending"],
                },
                {
                    "value": "Approved",
                    "label": "Approved",
                    "count": status_counts["Approved"],
                },
                {
                    "value": "Rejected",
                    "label": "Rejected",
                    "count": status_counts["Rejected"],
                },
            ],
            "active_status": active_status,
            "weekly_availability": weekly_availability,
            "pending_reschedule_requests": pending_reschedule_requests,
        }
    )


@login_required
def update_booking_status(request, booking_id):

    if not hasattr(request.user, "lecturer"):
        return redirect("login")

    if request.method != "POST":
        return redirect("lecturer_booking_requests")

    lecturer = request.user.lecturer

    booking = get_object_or_404(
        Booking,
        id=booking_id,
        slot__lecturer=lecturer
    )

    new_status = request.POST.get("status")

    if booking.status != "Pending":
        messages.error(request, "This request has already been processed.")
        return redirect("lecturer_booking_requests")

    if new_status not in ["Approved", "Rejected"]:
        messages.error(request, "Invalid booking status.")
        return redirect("lecturer_booking_requests")

    if new_status == "Approved":
        try:
            with transaction.atomic():
                lock_lecturer_schedule(lecturer.pk)
                lock_student_schedule(booking.student_id)
                ConsultationSlot.objects.select_for_update().get(
                    pk=booking.slot_id
                )
                booking = Booking.objects.select_for_update().get(
                    pk=booking.pk,
                    slot_id=booking.slot_id,
                )
                if booking.status != "Pending":
                    messages.error(
                        request,
                        "This request has already been processed.",
                    )
                    return redirect("lecturer_booking_requests")

                if has_student_schedule_conflict(
                    booking.student_id,
                    booking.slot,
                    exclude_booking=booking,
                ):
                    messages.error(
                        request,
                        STUDENT_SCHEDULE_CONFLICT_MESSAGE,
                    )
                    return redirect("lecturer_booking_requests")

                another_booking = Booking.objects.filter(
                    slot=booking.slot,
                    status__in=["Pending", "Approved"]
                ).exclude(id=booking.id).exists()
                pending_reschedule = RescheduleRequest.objects.filter(
                    proposed_slot=booking.slot,
                    status="Pending"
                ).exists()
                if another_booking or pending_reschedule:
                    messages.error(request, "This slot is no longer available.")
                    return redirect("lecturer_booking_requests")

                booking.status = "Approved"
                booking.save(update_fields=["status"])
        except IntegrityError:
            messages.error(request, "This slot is no longer available.")
            return redirect("lecturer_booking_requests")

        messages.success(request, "Booking request approved successfully.")
        return redirect("lecturer_booking_requests")

    booking.status = new_status
    booking.save()

    messages.success(
        request,
        f"Booking request {new_status.lower()} successfully."
    )

    return redirect("lecturer_booking_requests")

@login_required
def lecturer_upcoming_consultations(request):

    if not hasattr(request.user, "lecturer"):
        return redirect("login")

    lecturer = request.user.lecturer
    now = timezone.now()
    expired_approved_bookings = Booking.objects.filter(
        slot__lecturer=lecturer,
        status="Approved",
        slot__end_time__lt=now - timedelta(hours=24),
    )
    RescheduleRequest.objects.filter(
        booking__in=expired_approved_bookings,
        status="Pending",
    ).update(status="Cancelled")
    expired_approved_bookings.update(status="Completed")

    pending_reschedule_requests = RescheduleRequest.objects.filter(
        status="Pending"
    )
    consultations = Booking.objects.filter(
        slot__lecturer=lecturer,
        status="Approved",
    ).select_related(
        "student",
        "student__user",
        "slot"
    ).prefetch_related(
        Prefetch(
            "reschedule_requests",
            queryset=pending_reschedule_requests,
            to_attr="pending_reschedule_requests",
        )
    ).order_by(
        "slot__consultation_date",
        "slot__start_time"
    )
    consultations = list(consultations)
    for booking in consultations:
        booking.completion_available = (
            booking.slot.end_time
            <= now
            <= booking.slot.end_time + timedelta(hours=24)
        )

    selected_booking = None
    if "details" in request.GET:
        selected_id = request.GET.get("details", "")
        if selected_id.isdecimal():
            selected_booking = next(
                (
                    booking
                    for booking in consultations
                    if booking.pk == int(selected_id)
                ),
                None,
            )
        if selected_booking is None:
            messages.error(
                request,
                "Choose one of your approved consultations to provide details.",
            )

    pending_count = Booking.objects.filter(
        slot__lecturer=lecturer,
        status="Pending"
    ).count()

    return render(
        request,
        "lecturer/upcoming_consultations.html",
        {
            "consultations": consultations,
            "selected_booking": selected_booking,
            "pending_count": pending_count,
        }
    )
@login_required
def update_consultation_details(request, booking_id):

    if not hasattr(request.user, "lecturer"):
        return redirect("login")

    if request.method != "POST":
        return redirect("lecturer_upcoming_consultations")

    lecturer = request.user.lecturer

    booking = get_object_or_404(
        Booking,
        id=booking_id,
        slot__lecturer=lecturer,
        status="Approved"
    )

    form = ConsultationDetailsForm(request.POST, instance=booking)
    if not form.is_valid():
        messages.error(
            request,
            "Please correct the consultation details: "
            + form.errors.as_text().replace("\n", " "),
        )
        return redirect(
            f"{reverse('lecturer_upcoming_consultations')}"
            f"?details={booking.pk}#consultation-details-form"
        )

    form.save()

    messages.success(
        request,
        "Consultation details updated successfully!"
    )

    return redirect(
        f"{reverse('lecturer_upcoming_consultations')}"
        f"?details={booking.pk}#consultation-details-form"
    )

@login_required
def complete_consultation(request, booking_id):

    if not hasattr(request.user, "lecturer"):
        return redirect("login")

    if request.method != "POST":
        return redirect("lecturer_upcoming_consultations")

    lecturer = request.user.lecturer

    booking = get_object_or_404(
        Booking,
        id=booking_id,
        slot__lecturer=lecturer,
    )

    if booking.status != "Approved":
        messages.error(
            request,
            "Only approved consultations can be marked as completed."
        )
        return redirect("lecturer_upcoming_consultations")

    now = timezone.now()
    completion_deadline = booking.slot.end_time + timedelta(hours=24)
    if now < booking.slot.end_time or now > completion_deadline:
        messages.error(
            request,
            "This consultation can be marked as completed from its end time until 24 hours later."
        )
        return redirect("lecturer_upcoming_consultations")

    booking.status = "Completed"
    booking.save(update_fields=["status"])
    RescheduleRequest.objects.filter(
        booking=booking,
        status="Pending"
    ).update(status="Cancelled")

    messages.success(
        request,
        "Consultation marked as completed successfully!"
    )

    return redirect("lecturer_upcoming_consultations")

@login_required
def edit_availability(request, slot_id):

    if not hasattr(request.user, "lecturer"):
        return redirect("login")

    lecturer = request.user.lecturer

    slot = get_object_or_404(
        ConsultationSlot,
        id=slot_id,
        lecturer=lecturer
    )

    # Prevent editing slots with active bookings
    active_booking = Booking.objects.filter(
        slot=slot,
        status__in=["Pending", "Approved"]
    ).exists()
    pending_reschedule = RescheduleRequest.objects.filter(
        proposed_slot=slot,
        status="Pending"
    ).exists()

    if active_booking or pending_reschedule:
        messages.error(
            request,
            "This slot cannot be edited because it has an active booking or reschedule request."
        )
        return redirect("lecturer_availability")

    if request.method == "POST":

        consultation_date = request.POST.get("consultation_date")
        start_time = request.POST.get("start_time")
        end_time = request.POST.get("end_time")

        try:
            date_value = datetime.strptime(
                consultation_date, "%Y-%m-%d"
            ).date()

            start_value = datetime.strptime(
                start_time, "%H:%M"
            ).time()

            end_value = datetime.strptime(
                end_time, "%H:%M"
            ).time()

        except (ValueError, TypeError):
            messages.error(request, "Please enter valid date and time.")
            return redirect("lecturer_availability")

        if date_value < timezone.localdate():
            messages.error(request, "Please select a future date.")
            return redirect("lecturer_availability")

        start_datetime = timezone.make_aware(
            datetime.combine(date_value, start_value)
        )

        end_datetime = timezone.make_aware(
            datetime.combine(date_value, end_value)
        )

        if start_datetime <= timezone.now():
            messages.error(request, "Please select a future date and time.")
            return redirect("lecturer_availability")

        if end_datetime <= start_datetime:
            messages.error(
                request,
                "End time must be after start time."
            )
            return redirect("lecturer_availability")

        with transaction.atomic():
            lock_lecturer_schedule(lecturer.pk)
            slot = get_object_or_404(
                ConsultationSlot.objects.select_for_update(),
                id=slot_id,
                lecturer=lecturer,
            )
            active_booking = Booking.objects.filter(
                slot=slot,
                status__in=["Pending", "Approved"]
            ).exists()
            pending_reschedule = RescheduleRequest.objects.filter(
                proposed_slot=slot,
                status="Pending"
            ).exists()
            if active_booking or pending_reschedule:
                messages.error(
                    request,
                    "This slot cannot be edited because it has an active booking or reschedule request."
                )
                return redirect("lecturer_availability")

            overlapping_slots = ConsultationSlot.objects.filter(
                lecturer=lecturer,
                start_time__lt=end_datetime,
                end_time__gt=start_datetime
            ).exclude(id=slot.id)

            if overlapping_slots.exists():
                messages.error(
                    request,
                    "You already have another slot during this time."
                )
                return redirect("lecturer_availability")

            slot.consultation_date = date_value
            slot.start_time = start_datetime
            slot.end_time = end_datetime
            slot.save()

        messages.success(
            request,
            "Consultation slot updated successfully!"
        )

        return redirect("lecturer_availability")

    return render(
        request,
        "lecturer/edit_availability.html",
        {"slot": slot}
    )
@login_required
def delete_availability(request, slot_id):

    if not hasattr(request.user, "lecturer"):
        return redirect("login")

    if request.method != "POST":
        return redirect("lecturer_availability")

    lecturer = request.user.lecturer

    with transaction.atomic():
        lock_lecturer_schedule(lecturer.pk)
        slot = get_object_or_404(
            ConsultationSlot.objects.select_for_update(),
            id=slot_id,
            lecturer=lecturer,
        )
        active_booking = Booking.objects.filter(
            slot=slot,
            status__in=["Pending", "Approved"]
        ).exists()
        pending_reschedule = RescheduleRequest.objects.filter(
            proposed_slot=slot,
            status="Pending"
        ).exists()

        if active_booking or pending_reschedule:
            messages.error(
                request,
                "This slot cannot be deleted because it has an active booking or reschedule request."
            )
            return redirect("lecturer_availability")

        slot.delete()

    messages.success(
        request,
        "Consultation slot deleted successfully!"
    )

    return redirect("lecturer_availability")