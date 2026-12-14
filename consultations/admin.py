from django.contrib import admin
from .models import Student, Lecturer, ConsultationSlot, Booking

admin.site.register([Student, Lecturer, ConsultationSlot, Booking])
