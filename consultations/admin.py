from django.contrib import admin

from .models import RescheduleRequest, Student, Lecturer, ConsultationSlot, Booking

admin.site.register([Student, Lecturer, ConsultationSlot, RescheduleRequest])


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ("id", "student_id", "slot_id", "consultation_type", "status")
    list_filter = ("consultation_type", "status")