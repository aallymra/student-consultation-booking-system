from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .forms import ConsultationDetailsForm
from .models import Booking, ConsultationSlot, Lecturer, Student


class ConsultationTypeTests(TestCase):
    def setUp(self):
        self.student_user = User.objects.create_user(username="type-student")
        Student.objects.create(user=self.student_user, student_id="TYPE-S1")
        lecturer_user = User.objects.create_user(username="type-lecturer")
        lecturer = Lecturer.objects.create(user=lecturer_user, lecturer_id="TYPE-L1")
        start = timezone.now() + timedelta(days=2)
        self.slot = ConsultationSlot.objects.create(
            lecturer=lecturer,
            consultation_date=timezone.localtime(start).date(),
            start_time=start,
            end_time=start + timedelta(hours=1),
        )
        self.client.force_login(self.student_user)

    def request_booking(self, consultation_type):
        return self.client.post(
            reverse("request_consultation", args=[self.slot.id]),
            {"purpose": "Project discussion", "consultation_type": consultation_type},
        )

    def test_online_type_is_saved(self):
        self.request_booking("Online")
        self.assertEqual(Booking.objects.get().consultation_type, "Online")

    def test_face_to_face_type_is_saved(self):
        self.request_booking("Face-to-face")
        self.assertEqual(Booking.objects.get().consultation_type, "Face-to-face")

    def test_invalid_type_is_rejected(self):
        self.request_booking("Phone")
        self.assertFalse(Booking.objects.exists())

    def test_online_requires_meeting_link(self):
        form = ConsultationDetailsForm({}, instance=Booking(consultation_type="Online"))
        self.assertFalse(form.is_valid())
        self.assertIn("meeting_link", form.errors)

    def test_face_to_face_requires_location(self):
        form = ConsultationDetailsForm({}, instance=Booking(consultation_type="Face-to-face"))
        self.assertFalse(form.is_valid())
        self.assertIn("location", form.errors)
