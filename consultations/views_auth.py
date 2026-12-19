from django.contrib import messages
from django.utils import timezone
from .models import Booking, ConsultationSlot


from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib import messages

def login_view(request):
    if request.method == 'POST':
        username = request.POST.get("username")
        password = request.POST.get("password")
        user = authenticate(request, username=username, password=password)
        if user is not None:
            if hasattr(user, "student"):
                # Redirect to student dashboard
                login(request, user)
                return redirect("student_dashboard")

            elif hasattr(user, "lecturer"):
                # Redirect to lecturer dashboard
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
    return render(request, "student/dashboard.html")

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

    return render(
        request,
        "lecturer/dashboard.html",
        context
    )

@login_required
def logout_view(request):
    if request.method == 'POST':
        logout(request)
        return redirect("login")
    return redirect("login")