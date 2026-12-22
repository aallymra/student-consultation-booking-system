from django.db import models
from django.db.models import Q

from django.contrib.auth.models import User

class Student(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    student_id = models.CharField(max_length=20, unique=True)

class Lecturer(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    lecturer_id = models.CharField(max_length=20, unique=True)
    schedule_lock = models.PositiveBigIntegerField(default=0, editable=False)

class ConsultationSlot(models.Model):
    lecturer = models.ForeignKey(Lecturer, on_delete=models.CASCADE)
    consultation_date = models.DateField()
    start_time = models.DateTimeField()
    end_time = models.DateTimeField()

class Booking(models.Model):
    STATUS = [("Pending", "Pending"), ("Approved", "Approved"), ("Rejected", "Rejected"),("Cancelled", "Cancelled"), ("Completed", "Completed")]
    TYPE = [("Online", "Online"), ("Face-to-face", "Face-to-face")]
    student = models.ForeignKey(Student, on_delete=models.CASCADE)
    slot = models.ForeignKey(ConsultationSlot, on_delete=models.CASCADE)
    booking_date = models.DateTimeField(auto_now_add=True)
    purpose = models.CharField(max_length=200)
    notes = models.TextField(max_length=500, blank=True)
    status = models.CharField(max_length=20, choices=STATUS, default="Pending")
    consultation_type = models.CharField(max_length=20, choices=TYPE, default="Online")
    meeting_link = models.CharField(max_length=200, blank=True)
    location = models.CharField(max_length=200, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["slot"],
                condition=Q(status__in=["Pending", "Approved"]),
                name="uniq_active_booking_slot",
            ),
        ]


class RescheduleRequest(models.Model):
    REQUESTER_CHOICES = [
        ("Student", "Student"),
        ("Lecturer", "Lecturer"),
    ]
    STATUS_CHOICES = [
        ("Pending", "Pending"),
        ("Approved", "Approved"),
        ("Rejected", "Rejected"),
        ("Cancelled", "Cancelled"),
    ]

    booking = models.ForeignKey(
        Booking,
        on_delete=models.CASCADE,
        related_name="reschedule_requests",
    )
    proposed_slot = models.ForeignKey(
        ConsultationSlot,
        on_delete=models.CASCADE,
        related_name="reschedule_requests",
    )
    reason = models.TextField(max_length=500, blank=True)
    requester_role = models.CharField(max_length=10, choices=REQUESTER_CHOICES)
    status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES,
        default="Pending",
    )
    requested_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["booking"],
                condition=Q(status="Pending"),
                name="uniq_resched_booking_pending",
            ),
            models.UniqueConstraint(
                fields=["proposed_slot"],
                condition=Q(status="Pending"),
                name="uniq_resched_slot_pending",
            ),
        ]
        ordering = ["-requested_at"]
