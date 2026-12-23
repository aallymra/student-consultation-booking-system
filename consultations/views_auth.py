from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.utils import timezone
from django.views.decorators.cache import never_cache

from .models import Booking, ConsultationSlot, Lecturer


@never_cache
def login_view(request):
    if request.method == 'POST':
        username = (request.POST.get("username") or "").strip()
        password = request.POST.get("password") or ""

        if not username or not password:
            messages.error(request, "Please enter both username and password.")
            return render(request, "auth/login.html")

        user = authenticate(
            request,
            username=username,
            password=password
        )

        if user is not None:
            if hasattr(user, "student"):
                login(request, user)
                return redirect("student_dashboard")

            elif hasattr(user, "lecturer"):
                login(request, user)
                return redirect("lecturer_dashboard")

            else:
                messages.error(request, "Your account has no assigned role.")

        else:
            messages.error(request, "Invalid username or password.")

    return render(request, "auth/login.html")


@login_required
def student_dashboard(request):
    if not hasattr(request.user, "student"):
        return redirect("login")

    student = request.user.student
    today = timezone.localdate()

    # Count pending booking requests
    pending_count = Booking.objects.filter(
        student=student,
        status="Pending"
    ).count()

    # Count upcoming approved consultations
    upcoming_count = Booking.objects.filter(
        student=student,
        status="Approved",
        slot__consultation_date__gte=today
    ).count()

    # Get lecturers who have created upcoming consultation slots
    lecturer_ids = ConsultationSlot.objects.filter(
        consultation_date__gte=today
    ).values_list(
        "lecturer_id",
        flat=True
    ).distinct()

    lecturers = Lecturer.objects.select_related("user").filter(
        id__in=lecturer_ids
    )

    lecturer_profiles = []

    for lecturer in lecturers:
        username = lecturer.user.username
        display_name = lecturer.user.get_full_name() or username

        if username == "JareenJohan" or display_name == "Jay Jereen Johann":
            image = "images/jay.png"
            expertise = ("Data Science", "Machine Learning")

        elif username == "shafika_izzati" or display_name == "Dr. Shafika Izzati":
            image = "images/shafikaizzati.png"
            expertise = ("Software Engineering", "Web Development")

        else:
            image = "images/profile-lecturer.png"
            expertise = ()

        lecturer_profiles.append({
            "lecturer": lecturer,
            "display_name": display_name,
            "expertise": expertise,
            "image": image,
        })

    context = {
        "lecturer_profiles": lecturer_profiles,
        "pending_count": pending_count,
        "upcoming_count": upcoming_count,
    }

    return render(request, "student/dashboard.html", context)


@login_required
def lecturer_dashboard(request):
    if not hasattr(request.user, "lecturer"):
        return redirect("login")

    lecturer = request.user.lecturer
    today = timezone.localdate()

    # Count pending booking requests
    pending_bookings = Booking.objects.filter(
        slot__lecturer=lecturer,
        status="Pending"
    )

    pending_count = pending_bookings.count()

    # Get upcoming approved consultations
    upcoming_consultations = Booking.objects.filter(
        slot__lecturer=lecturer,
        status="Approved",
        slot__consultation_date__gte=today
    ).select_related(
        "student",
        "student__user",
        "slot"
    ).order_by(
        "slot__consultation_date",
        "slot__start_time"
    )

    upcoming_count = upcoming_consultations.count()

    # Count days with availability
    availability_days = ConsultationSlot.objects.filter(
        lecturer=lecturer,
        consultation_date__gte=today
    ).values(
        "consultation_date"
    ).distinct().count()

    context = {
        "pending_count": pending_count,
        "upcoming_count": upcoming_count,
        "availability_days": availability_days,
        "pending_bookings": pending_bookings.select_related(
            "student",
            "student__user",
            "slot"
        ).order_by("-booking_date")[:5],
        "next_consultation": upcoming_consultations.first(),
    }

    return render(request, "lecturer/dashboard.html", context)


@login_required
def logout_view(request):
    if request.method == 'POST':
        logout(request)
        return redirect("login")

    return redirect("login")