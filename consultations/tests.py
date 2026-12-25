import re
from datetime import date, datetime, timedelta
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Booking, ConsultationSlot, Lecturer, RescheduleRequest, Student


class LoginCsrfTests(TestCase):
    def setUp(self):
        suffix = uuid4().hex[:8]
        self.student_user = User.objects.create_user(
            username=f"login-student-{suffix}",
            password="test-password",
        )
        Student.objects.create(
            user=self.student_user,
            student_id=f"LS-{suffix}",
        )
        self.lecturer_user = User.objects.create_user(
            username=f"login-lecturer-{suffix}",
            password="test-password",
        )
        Lecturer.objects.create(
            user=self.lecturer_user,
            lecturer_id=f"LL-{suffix}",
        )

    def test_empty_and_invalid_credentials_show_messages(self):
        cases = (
            ("", "test-password", "Please enter both username and password."),
            ("login-student", "", "Please enter both username and password."),
            ("not-a-user", "wrong-password", "Invalid username or password."),
        )

        for username, password, expected_message in cases:
            with self.subTest(username=username, password=bool(password)):
                client = Client(enforce_csrf_checks=True)
                login_page = client.get(reverse("login"))
                token_match = re.search(
                    rb'name="csrfmiddlewaretoken" value="([^"]+)"',
                    login_page.content,
                )
                self.assertIsNotNone(token_match)

                response = client.post(
                    reverse("login"),
                    {
                        "username": username,
                        "password": password,
                        "csrfmiddlewaretoken": token_match.group(1).decode(),
                    },
                )

                self.assertContains(response, expected_message)

    def test_login_csrf_token_accepts_both_user_roles_and_page_is_not_cached(self):
        login_cases = (
            (self.student_user, "student_dashboard"),
            (self.lecturer_user, "lecturer_dashboard"),
        )

        for user, destination in login_cases:
            with self.subTest(role=destination):
                client = Client(enforce_csrf_checks=True)
                login_page = client.get(reverse("login"))

                self.assertEqual(login_page.status_code, 200)
                self.assertIn("no-store", login_page["Cache-Control"])
                self.assertIn("csrftoken", client.cookies)
                token_match = re.search(
                    rb'name="csrfmiddlewaretoken" value="([^"]+)"',
                    login_page.content,
                )
                self.assertIsNotNone(token_match)

                response = client.post(
                    reverse("login"),
                    {
                        "username": user.username,
                        "password": "test-password",
                        "csrfmiddlewaretoken": token_match.group(1).decode(),
                    },
                    follow=True,
                )

                self.assertRedirects(
                    response,
                    reverse(destination),
                )
                self.assertIn("_auth_user_id", client.session)

    def test_login_still_rejects_a_token_from_another_cookie(self):
        token_client = Client(enforce_csrf_checks=True)
        token_page = token_client.get(reverse("login"))
        token_match = re.search(
            rb'name="csrfmiddlewaretoken" value="([^"]+)"',
            token_page.content,
        )
        self.assertIsNotNone(token_match)

        other_client = Client(enforce_csrf_checks=True)
        other_client.get(reverse("login"))
        response = other_client.post(
            reverse("login"),
            {
                "username": self.student_user.username,
                "password": "test-password",
                "csrfmiddlewaretoken": token_match.group(1).decode(),
            },
        )

        self.assertEqual(response.status_code, 403)


class StudentDashboardProfileImageTests(TestCase):
    def test_lecturer_profiles_use_their_separate_images(self):
        suffix = uuid4().hex[:8]
        student_user = User.objects.create_user(
            username=f"dashboard-student-{suffix}",
            password="test-password",
        )
        Student.objects.create(
            user=student_user,
            student_id=f"DS-{suffix}",
        )

        lecturers = (
            ("Jay", "Jereen Johann"),
            ("Dr. Shafika", "Izzati"),
        )
        for index, (first_name, last_name) in enumerate(lecturers):
            user = User.objects.create_user(
                username=f"dashboard-lecturer-{index}-{suffix}",
                first_name=first_name,
                last_name=last_name,
            )
            lecturer = Lecturer.objects.create(
                user=user,
                lecturer_id=f"DL-{index}-{suffix}",
            )
            start_time = timezone.now() + timedelta(days=1, hours=index)
            ConsultationSlot.objects.create(
                lecturer=lecturer,
                consultation_date=start_time.date(),
                start_time=start_time,
                end_time=start_time + timedelta(hours=1),
            )

        self.client.force_login(student_user)
        response = self.client.get(reverse("student_dashboard"))

        profile_images = {
            profile["display_name"]: profile["image"]
            for profile in response.context["lecturer_profiles"]
        }
        self.assertEqual(
            profile_images,
            {
                "Jay Jereen Johann": "images/jay.png",
                "Dr. Shafika Izzati": "images/shafikaizzati.png",
            },
        )


class ConsultationDetailsTests(TestCase):
    def setUp(self):
        suffix = uuid4().hex[:8]
        self.student_user = User.objects.create_user(
            username=f"details-student-{suffix}",
        )
        self.student = Student.objects.create(
            user=self.student_user,
            student_id=f"CDS-{suffix}",
        )
        self.lecturer_user = User.objects.create_user(
            username=f"details-lecturer-{suffix}",
        )
        self.lecturer = Lecturer.objects.create(
            user=self.lecturer_user,
            lecturer_id=f"CDL-{suffix}",
        )
        self.other_lecturer_user = User.objects.create_user(
            username=f"other-lecturer-{suffix}",
        )
        self.other_lecturer = Lecturer.objects.create(
            user=self.other_lecturer_user,
            lecturer_id=f"ODL-{suffix}",
        )
        start_time = timezone.now() + timedelta(days=1)
        slot = ConsultationSlot.objects.create(
            lecturer=self.lecturer,
            consultation_date=start_time.date(),
            start_time=start_time,
            end_time=start_time + timedelta(hours=1),
        )
        self.booking = Booking.objects.create(
            student=self.student,
            slot=slot,
            purpose="Project discussion",
            consultation_type="Online",
            status="Approved",
        )
        self.client.force_login(self.lecturer_user)

    def details_url(self):
        return reverse(
            "update_consultation_details",
            args=[self.booking.id],
        )

    def test_details_can_be_saved_updated_and_retrieved(self):
        response = self.client.post(
            self.details_url(),
            {
                "meeting_link": "https://meet.example.com/first",
                "location": "",
                "notes": "Bring a first draft.",
            },
            follow=True,
        )
        self.assertContains(response, "Consultation details updated successfully!")
        self.booking.refresh_from_db()
        self.assertEqual(
            self.booking.meeting_link,
            "https://meet.example.com/first",
        )
        self.assertEqual(self.booking.location, "")
        self.assertEqual(self.booking.notes, "Bring a first draft.")

        response = self.client.post(
            self.details_url(),
            {
                "meeting_link": "https://meet.example.com/updated",
                "location": "",
                "notes": "Bring the final draft.",
            },
            follow=True,
        )
        self.assertContains(response, "Consultation details updated successfully!")
        self.booking.refresh_from_db()
        self.assertEqual(
            self.booking.meeting_link,
            "https://meet.example.com/updated",
        )
        self.assertEqual(self.booking.notes, "Bring the final draft.")

        response = self.client.get(
            reverse("lecturer_upcoming_consultations"),
            {"details": self.booking.id},
        )
        self.assertContains(response, "https://meet.example.com/updated")
        self.assertContains(response, "Bring the final draft.")

        self.booking.consultation_type = "Face-to-face"
        self.booking.save(update_fields=["consultation_type"])
        response = self.client.post(
            self.details_url(),
            {
                "meeting_link": "",
                "location": "Room 12, Block A",
                "notes": "Bring the final draft to the office.",
            },
            follow=True,
        )
        self.assertContains(response, "Consultation details updated successfully!")
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.meeting_link, "")
        self.assertEqual(self.booking.location, "Room 12, Block A")
        self.assertEqual(
            self.booking.notes,
            "Bring the final draft to the office.",
        )

        response = self.client.get(
            reverse("lecturer_upcoming_consultations"),
            {"details": self.booking.id},
        )
        self.assertContains(response, "Room 12, Block A")
        self.assertContains(response, "Bring the final draft to the office.")

    def test_invalid_details_show_errors_without_changing_saved_data(self):
        response = self.client.post(
            self.details_url(),
            {
                "meeting_link": "not-a-url",
                "location": "",
                "notes": "Updated notes",
            },
            follow=True,
        )

        self.assertContains(response, "Please correct the consultation details")
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.meeting_link, "")
        self.assertEqual(self.booking.notes, "")

    def test_lecturer_cannot_update_another_lecturers_booking(self):
        slot = ConsultationSlot.objects.create(
            lecturer=self.other_lecturer,
            consultation_date=self.booking.slot.consultation_date,
            start_time=self.booking.slot.start_time + timedelta(hours=2),
            end_time=self.booking.slot.end_time + timedelta(hours=2),
        )
        other_booking = Booking.objects.create(
            student=self.student,
            slot=slot,
            purpose="Other lecturer's discussion",
            status="Approved",
        )

        self.assertEqual(
            self.client.post(
                reverse("update_consultation_details", args=[other_booking.id]),
                {
                    "meeting_link": "https://meet.example.com/unauthorized",
                    "notes": "Should not be saved.",
                },
            ).status_code,
            404,
        )
        other_booking.refresh_from_db()
        self.assertEqual(other_booking.meeting_link, "")
        self.assertEqual(other_booking.notes, "")

    def test_selecting_and_saving_details_targets_only_selected_booking(self):
        second_user = User.objects.create_user(
            username=f"second-details-student-{uuid4().hex[:8]}",
            first_name="Second",
            last_name="Student",
        )
        second_student = Student.objects.create(
            user=second_user,
            student_id=f"SCD-{uuid4().hex[:8]}",
        )
        start_time = self.booking.slot.start_time + timedelta(hours=2)
        second_slot = ConsultationSlot.objects.create(
            lecturer=self.lecturer,
            consultation_date=start_time.date(),
            start_time=start_time,
            end_time=start_time + timedelta(hours=1),
        )
        second_booking = Booking.objects.create(
            student=second_student,
            slot=second_slot,
            purpose="Second discussion",
            consultation_type="Face-to-face",
            location="Old location",
            notes="Second booking notes",
            status="Approved",
        )
        self.booking.meeting_link = "https://meet.example.com/first"
        self.booking.notes = "First booking notes"
        self.booking.save(update_fields=["meeting_link", "notes"])

        response = self.client.get(
            reverse("lecturer_upcoming_consultations"),
            {"details": second_booking.id},
        )

        self.assertEqual(response.context["selected_booking"], second_booking)
        self.assertContains(response, "Second Student")
        self.assertContains(response, "Face-to-face")
        self.assertContains(response, "Old location")
        self.assertContains(response, "Second booking notes")
        self.assertNotContains(response, "First booking notes")

        response = self.client.post(
            reverse(
                "update_consultation_details",
                args=[second_booking.id],
            ),
            {
                "meeting_link": "",
                "location": "New location",
                "notes": "Updated second booking notes",
            },
            follow=True,
        )

        self.assertContains(response, "Consultation details updated successfully!")
        self.assertEqual(
            response.redirect_chain[-1][0],
            f"{reverse('lecturer_upcoming_consultations')}"
            f"?details={second_booking.id}#consultation-details-form",
        )
        self.booking.refresh_from_db()
        second_booking.refresh_from_db()
        self.assertEqual(
            self.booking.meeting_link,
            "https://meet.example.com/first",
        )
        self.assertEqual(self.booking.notes, "First booking notes")
        self.assertEqual(second_booking.location, "New location")
        self.assertEqual(
            second_booking.notes,
            "Updated second booking notes",
        )
        self.assertEqual(response.context["selected_booking"], second_booking)

    def test_non_approved_booking_cannot_be_selected_for_details(self):
        pending_slot = ConsultationSlot.objects.create(
            lecturer=self.lecturer,
            consultation_date=self.booking.slot.consultation_date,
            start_time=self.booking.slot.start_time + timedelta(hours=2),
            end_time=self.booking.slot.end_time + timedelta(hours=2),
        )
        pending_booking = Booking.objects.create(
            student=self.student,
            slot=pending_slot,
            purpose="Pending discussion",
            status="Pending",
        )

        response = self.client.get(
            reverse("lecturer_upcoming_consultations"),
            {"details": pending_booking.id},
            follow=True,
        )

        self.assertContains(
            response,
            "Choose one of your approved consultations to provide details.",
        )
        self.assertIsNone(response.context["selected_booking"])


class CompleteConsultationTests(TestCase):
    def setUp(self):
        suffix = uuid4().hex[:8]
        self.student_user = User.objects.create_user(
            username=f"complete-student-{suffix}",
        )
        self.student = Student.objects.create(
            user=self.student_user,
            student_id=f"CS-{suffix}",
        )
        self.lecturer_user = User.objects.create_user(
            username=f"complete-lecturer-{suffix}",
        )
        self.lecturer = Lecturer.objects.create(
            user=self.lecturer_user,
            lecturer_id=f"CL-{suffix}",
        )
        self.other_lecturer_user = User.objects.create_user(
            username=f"other-complete-lecturer-{suffix}",
        )
        self.other_lecturer = Lecturer.objects.create(
            user=self.other_lecturer_user,
            lecturer_id=f"OCL-{suffix}",
        )
        self.client.force_login(self.lecturer_user)

    def create_booking(self, status="Approved", lecturer=None):
        now = timezone.now()
        start_time = now - timedelta(hours=26)
        slot = ConsultationSlot.objects.create(
            lecturer=lecturer or self.lecturer,
            consultation_date=start_time.date(),
            start_time=start_time,
            end_time=start_time + timedelta(hours=1),
        )
        return Booking.objects.create(
            student=self.student,
            slot=slot,
            purpose="Project discussion",
            status=status,
        )

    def post_completion(self, booking, at):
        with patch(
            "consultations.views_lecturer.timezone.now",
            return_value=at,
        ):
            return self.client.post(
                reverse("complete_consultation", args=[booking.id]),
                follow=True,
            )

    def test_completion_is_rejected_before_end_time_and_button_is_disabled(self):
        booking = self.create_booking()

        response = self.post_completion(
            booking,
            booking.slot.end_time - timedelta(microseconds=1),
        )

        self.assertContains(response, "from its end time until 24 hours later")
        self.assertContains(
            response,
            "Available after the consultation end time",
        )
        booking.refresh_from_db()
        self.assertEqual(booking.status, "Approved")

    def test_completion_is_allowed_at_consultation_end_time(self):
        booking = self.create_booking()

        response = self.post_completion(booking, booking.slot.end_time)

        self.assertContains(response, "marked as completed successfully")
        booking.refresh_from_db()
        self.assertEqual(booking.status, "Completed")

    def test_completion_is_allowed_exactly_24_hours_after_end(self):
        booking = self.create_booking()
        completion_available_at = booking.slot.end_time + timedelta(hours=24)

        response = self.post_completion(booking, completion_available_at)

        self.assertContains(response, "marked as completed successfully")
        booking.refresh_from_db()
        self.assertEqual(booking.status, "Completed")

    def test_manual_completion_is_rejected_more_than_24_hours_after_end(self):
        booking = self.create_booking()
        request_time = booking.slot.end_time + timedelta(hours=24, seconds=1)

        with patch(
            "consultations.views_lecturer.timezone.now",
            return_value=request_time,
        ):
            response = self.client.post(
                reverse("complete_consultation", args=[booking.id]),
            )

        self.assertEqual(response.status_code, 302)
        booking.refresh_from_db()
        self.assertEqual(booking.status, "Approved")

    def test_opening_upcoming_page_completes_expired_bookings_and_cancels_requests(self):
        booking = self.create_booking()
        proposed_start = booking.slot.end_time + timedelta(days=1)
        proposed_slot = ConsultationSlot.objects.create(
            lecturer=self.lecturer,
            consultation_date=proposed_start.date(),
            start_time=proposed_start,
            end_time=proposed_start + timedelta(hours=1),
        )
        reschedule_request = RescheduleRequest.objects.create(
            booking=booking,
            proposed_slot=proposed_slot,
            requester_role="Student",
            status="Pending",
        )
        request_time = booking.slot.end_time + timedelta(hours=24, seconds=1)

        with patch(
            "consultations.views_lecturer.timezone.now",
            return_value=request_time,
        ):
            response = self.client.get(
                reverse("lecturer_upcoming_consultations"),
            )

        booking.refresh_from_db()
        reschedule_request.refresh_from_db()
        self.assertEqual(booking.status, "Completed")
        self.assertEqual(reschedule_request.status, "Cancelled")
        self.assertNotIn(booking, response.context["consultations"])

    def test_upcoming_page_keeps_booking_approved_at_24_hour_boundary(self):
        booking = self.create_booking()
        request_time = booking.slot.end_time + timedelta(hours=24)

        with patch(
            "consultations.views_lecturer.timezone.now",
            return_value=request_time,
        ):
            response = self.client.get(
                reverse("lecturer_upcoming_consultations"),
            )

        booking.refresh_from_db()
        self.assertEqual(booking.status, "Approved")
        self.assertIn(booking, response.context["consultations"])
        self.assertTrue(response.context["consultations"][0].completion_available)

    def test_other_lecturer_cannot_complete_booking(self):
        booking = self.create_booking(lecturer=self.other_lecturer)
        completion_available_at = booking.slot.end_time + timedelta(hours=24)

        response = self.post_completion(booking, completion_available_at)

        self.assertEqual(response.status_code, 404)
        booking.refresh_from_db()
        self.assertEqual(booking.status, "Approved")

    def test_non_approved_bookings_cannot_be_completed(self):
        for status in ("Pending", "Rejected", "Cancelled", "Completed"):
            with self.subTest(status=status):
                booking = self.create_booking(status=status)
                completion_available_at = (
                    booking.slot.end_time + timedelta(hours=24)
                )

                response = self.post_completion(
                    booking,
                    completion_available_at,
                )

                self.assertContains(
                    response,
                    "Only approved consultations can be marked as completed.",
                )
                booking.refresh_from_db()
                self.assertEqual(booking.status, status)


class RescheduleWorkflowTests(TestCase):
    def setUp(self):
        suffix = uuid4().hex[:8]
        self.student_user = User.objects.create_user(
            username=f"student-{suffix}",
            password="test-password",
        )
        self.student = Student.objects.create(
            user=self.student_user,
            student_id=f"S-{suffix}",
        )
        self.lecturer_user = User.objects.create_user(
            username=f"lecturer-{suffix}",
            password="test-password",
        )
        self.lecturer = Lecturer.objects.create(
            user=self.lecturer_user,
            lecturer_id=f"L-{suffix}",
        )
        self.now = timezone.now()
        self.student_client = self.client_class()
        self.student_client.force_login(self.student_user)
        self.lecturer_client = self.client_class()
        self.lecturer_client.force_login(self.lecturer_user)

    def create_slot(self, start_time, lecturer=None):
        end_time = start_time + timedelta(minutes=30)
        return ConsultationSlot.objects.create(
            lecturer=lecturer or self.lecturer,
            consultation_date=start_time.date(),
            start_time=start_time,
            end_time=end_time,
        )

    def create_slot_interval(self, start_time, end_time, lecturer):
        return ConsultationSlot.objects.create(
            lecturer=lecturer,
            consultation_date=start_time.date(),
            start_time=start_time,
            end_time=end_time,
        )

    def create_other_lecturer(self):
        suffix = uuid4().hex[:8]
        user = User.objects.create_user(
            username=f"other-lecturer-{suffix}",
            password="test-password",
        )
        lecturer = Lecturer.objects.create(
            user=user,
            lecturer_id=f"L-{suffix}",
        )
        client = self.client_class()
        client.force_login(user)
        return lecturer, client

    def create_approved_booking(self, start_time):
        slot = self.create_slot(start_time)
        return Booking.objects.create(
            student=self.student,
            slot=slot,
            purpose="Project discussion",
            status="Approved",
        )

    def post_request(
        self,
        client,
        booking,
        proposed_slot,
        now=None,
        reason="Schedule change",
        follow=False,
    ):
        current_time = now or self.now
        with patch(
            "consultations.views_rescheduling.timezone.now",
            return_value=current_time,
        ):
            return client.post(
                reverse("reschedule_booking", args=[booking.id]),
                {"slot_id": proposed_slot.id, "reason": reason},
                follow=follow,
            )

    def post_booking_request(self, client, slot, follow=True):
        return client.post(
            reverse("request_consultation", args=[slot.id]),
            {
                "purpose": "Project discussion",
                "consultation_type": "Online",
            },
            follow=follow,
        )

    def test_lecturer_can_approve_pending_booking(self):
        slot = self.create_slot(self.now + timedelta(hours=5))
        booking = Booking.objects.create(
            student=self.student,
            slot=slot,
            purpose="Project discussion",
            status="Pending",
        )

        response = self.lecturer_client.post(
            reverse("update_booking_status", args=[booking.id]),
            {"status": "Approved"},
            follow=True,
        )

        self.assertRedirects(
            response,
            reverse("lecturer_booking_requests"),
        )
        booking.refresh_from_db()
        self.assertEqual(booking.status, "Approved")

    def test_lecturer_can_reject_pending_booking(self):
        slot = self.create_slot(self.now + timedelta(hours=5))
        booking = Booking.objects.create(
            student=self.student,
            slot=slot,
            purpose="Project discussion",
            status="Pending",
        )

        response = self.lecturer_client.post(
            reverse("update_booking_status", args=[booking.id]),
            {"status": "Rejected"},
            follow=True,
        )

        self.assertRedirects(
            response,
            reverse("lecturer_booking_requests"),
        )
        booking.refresh_from_db()
        self.assertEqual(booking.status, "Rejected")

    def test_lecturer_cannot_update_processed_booking(self):
        statuses = ("Approved", "Rejected", "Cancelled", "Completed")
        for index, status in enumerate(statuses):
            with self.subTest(status=status):
                slot = self.create_slot(
                    self.now + timedelta(hours=5 + index)
                )
                booking = Booking.objects.create(
                    student=self.student,
                    slot=slot,
                    purpose="Project discussion",
                    status=status,
                )

                new_status = "Rejected" if status == "Approved" else "Approved"
                response = self.lecturer_client.post(
                    reverse("update_booking_status", args=[booking.id]),
                    {"status": new_status},
                    follow=True,
                )

                self.assertContains(
                    response,
                    "This request has already been processed.",
                )
                booking.refresh_from_db()
                self.assertEqual(booking.status, status)

    def test_student_can_cancel_pending_booking(self):
        slot = self.create_slot(self.now + timedelta(hours=5))
        booking = Booking.objects.create(
            student=self.student,
            slot=slot,
            purpose="Project discussion",
            status="Pending",
        )

        response = self.student_client.post(
            reverse("cancel_consultation", args=[booking.id]),
            follow=True,
        )

        self.assertRedirects(response, reverse("my_bookings"))
        booking.refresh_from_db()
        self.assertEqual(booking.status, "Cancelled")

    def test_update_booking_status_rejects_invalid_status_values(self):
        for new_status in ("Cancelled", "Completed", "Unknown", ""):
            with self.subTest(status=new_status):
                slot = self.create_slot(
                    self.now + timedelta(hours=5, minutes=len(new_status))
                )
                booking = Booking.objects.create(
                    student=self.student,
                    slot=slot,
                    purpose="Project discussion",
                    status="Pending",
                )

                response = self.lecturer_client.post(
                    reverse("update_booking_status", args=[booking.id]),
                    {"status": new_status},
                    follow=True,
                )

                self.assertContains(
                    response,
                    "Invalid booking status.",
                )
                booking.refresh_from_db()
                self.assertEqual(booking.status, "Pending")

    def test_other_lecturer_cannot_approve_or_reject_booking(self):
        other_lecturer, other_lecturer_client = self.create_other_lecturer()
        for new_status in ("Approved", "Rejected"):
            with self.subTest(status=new_status):
                slot = self.create_slot(
                    self.now + timedelta(
                        hours=5,
                        minutes=5 if new_status == "Approved" else 10,
                    ),
                    lecturer=self.lecturer,
                )
                booking = Booking.objects.create(
                    student=self.student,
                    slot=slot,
                    purpose="Project discussion",
                    status="Pending",
                )

                response = other_lecturer_client.post(
                    reverse("update_booking_status", args=[booking.id]),
                    {"status": new_status},
                )

                self.assertEqual(response.status_code, 404)
                booking.refresh_from_db()
                self.assertEqual(booking.status, "Pending")

    def test_student_cannot_cancel_another_students_booking(self):
        other_student_user = User.objects.create_user(
            username=f"other-student-{uuid4().hex[:8]}",
            password="test-password",
        )
        other_student = Student.objects.create(
            user=other_student_user,
            student_id=f"S-{uuid4().hex[:8]}",
        )
        slot = self.create_slot(self.now + timedelta(hours=5))
        booking = Booking.objects.create(
            student=other_student,
            slot=slot,
            purpose="Project discussion",
            status="Approved",
        )

        response = self.student_client.post(
            reverse("cancel_consultation", args=[booking.id]),
        )

        self.assertEqual(response.status_code, 404)
        booking.refresh_from_db()
        self.assertEqual(booking.status, "Approved")

    def test_student_cannot_cancel_inactive_booking_statuses(self):
        for status in ("Rejected", "Cancelled", "Completed"):
            with self.subTest(status=status):
                slot = self.create_slot(
                    self.now + timedelta(
                        hours=5,
                        minutes=5 if status == "Rejected"
                        else 10 if status == "Cancelled"
                        else 15,
                    )
                )
                booking = Booking.objects.create(
                    student=self.student,
                    slot=slot,
                    purpose="Project discussion",
                    status=status,
                )

                response = self.student_client.post(
                    reverse("cancel_consultation", args=[booking.id]),
                    follow=True,
                )

                self.assertContains(
                    response,
                    "This booking cannot be cancelled.",
                )
                booking.refresh_from_db()
                self.assertEqual(booking.status, status)

    def test_student_request_does_not_change_booking_until_lecturer_approves(self):
        booking = self.create_approved_booking(
            self.now + timedelta(hours=5)
        )
        proposed_slot = self.create_slot(self.now + timedelta(days=2))

        response = self.post_request(
            self.student_client,
            booking,
            proposed_slot,
            reason="I have a timetable conflict.",
        )

        self.assertRedirects(response, reverse("my_bookings"))
        booking.refresh_from_db()
        self.assertNotEqual(booking.slot_id, proposed_slot.id)
        reschedule_request = RescheduleRequest.objects.get(booking=booking)
        self.assertEqual(reschedule_request.requester_role, "Student")
        self.assertEqual(reschedule_request.status, "Pending")
        self.assertEqual(reschedule_request.reason, "I have a timetable conflict.")
        lecturer_response = self.lecturer_client.get(
            reverse("lecturer_booking_requests")
        )
        self.assertContains(lecturer_response, "Reschedule Requests")
        self.assertContains(lecturer_response, "I have a timetable conflict.")
        self.assertContains(lecturer_response, "Approve")

        response = self.lecturer_client.post(
            reverse(
                "review_reschedule_request",
                args=[reschedule_request.id],
            ),
            {"decision": "Approve"},
        )

        self.assertRedirects(response, reverse("lecturer_booking_requests"))
        booking.refresh_from_db()
        self.assertEqual(booking.slot_id, proposed_slot.id)
        reschedule_request.refresh_from_db()
        self.assertEqual(reschedule_request.status, "Approved")

    def test_rejection_keeps_original_booking_unchanged(self):
        booking = self.create_approved_booking(
            self.now + timedelta(hours=5)
        )
        original_slot_id = booking.slot_id
        proposed_slot = self.create_slot(self.now + timedelta(days=2))
        self.post_request(self.student_client, booking, proposed_slot)
        reschedule_request = RescheduleRequest.objects.get(booking=booking)

        self.lecturer_client.post(
            reverse(
                "review_reschedule_request",
                args=[reschedule_request.id],
            ),
            {"decision": "Reject"},
        )

        booking.refresh_from_db()
        reschedule_request.refresh_from_db()
        self.assertEqual(booking.slot_id, original_slot_id)
        self.assertEqual(reschedule_request.status, "Rejected")

    def test_lecturer_reschedules_booking_immediately_without_student_approval(self):
        booking = self.create_approved_booking(
            self.now + timedelta(hours=5)
        )
        booking.notes = "Bring project notes"
        booking.consultation_type = "Face-to-face"
        booking.location = "Room 12"
        booking.save(update_fields=["notes", "consultation_type", "location"])
        proposed_slot = self.create_slot(self.now + timedelta(days=2))

        response = self.post_request(
            self.lecturer_client,
            booking,
            proposed_slot,
            reason="A department meeting was scheduled.",
        )

        self.assertRedirects(
            response,
            reverse("lecturer_upcoming_consultations"),
        )
        booking.refresh_from_db()
        self.assertEqual(booking.slot_id, proposed_slot.id)
        self.assertEqual(booking.status, "Approved")
        self.assertEqual(booking.student, self.student)
        self.assertEqual(booking.purpose, "Project discussion")
        self.assertEqual(booking.notes, "Bring project notes")
        self.assertEqual(booking.consultation_type, "Face-to-face")
        self.assertEqual(booking.location, "Room 12")
        reschedule_record = RescheduleRequest.objects.get(booking=booking)
        self.assertEqual(reschedule_record.requester_role, "Lecturer")
        self.assertEqual(reschedule_record.status, "Approved")
        self.assertEqual(
            reschedule_record.reason,
            "A department meeting was scheduled.",
        )

        student_response = self.student_client.get(reverse("my_bookings"))
        self.assertContains(
            student_response,
            proposed_slot.consultation_date.strftime("%d %b %Y"),
        )
        self.assertContains(
            student_response,
            "Lecturer rescheduling reason: A department meeting was scheduled.",
        )
        self.assertNotContains(student_response, "Approve change")

    def test_rescheduling_requires_a_reason_for_both_roles(self):
        student_booking = self.create_approved_booking(
            self.now + timedelta(hours=5)
        )
        student_proposal = self.create_slot(self.now + timedelta(days=2))
        response = self.post_request(
            self.student_client,
            student_booking,
            student_proposal,
            reason="   ",
            now=self.now,
            follow=True,
        )

        self.assertContains(response, "Please provide a reason for rescheduling.")
        student_booking.refresh_from_db()
        self.assertNotEqual(student_booking.slot_id, student_proposal.id)
        self.assertFalse(
            RescheduleRequest.objects.filter(booking=student_booking).exists()
        )

        lecturer_booking = self.create_approved_booking(
            self.now + timedelta(hours=6)
        )
        lecturer_proposal = self.create_slot(self.now + timedelta(days=3))
        response = self.post_request(
            self.lecturer_client,
            lecturer_booking,
            lecturer_proposal,
            reason="",
            now=self.now,
            follow=True,
        )

        self.assertContains(response, "Please provide a reason for rescheduling.")
        lecturer_booking.refresh_from_db()
        self.assertNotEqual(lecturer_booking.slot_id, lecturer_proposal.id)
        self.assertFalse(
            RescheduleRequest.objects.filter(booking=lecturer_booking).exists()
        )

    def test_rejected_request_does_not_block_an_overlapping_new_proposal(self):
        first_booking = self.create_approved_booking(
            self.now + timedelta(hours=5)
        )
        first_proposal = self.create_slot(self.now + timedelta(days=2))
        self.post_request(
            self.student_client,
            first_booking,
            first_proposal,
        )
        rejected_request = RescheduleRequest.objects.get(booking=first_booking)
        rejected_request.status = "Rejected"
        rejected_request.save(update_fields=["status"])

        second_booking = self.create_approved_booking(
            self.now + timedelta(hours=6)
        )
        overlapping_proposal = self.create_slot(
            first_proposal.start_time + timedelta(minutes=15)
        )
        response = self.post_request(
            self.lecturer_client,
            second_booking,
            overlapping_proposal,
        )

        self.assertRedirects(
            response,
            reverse("lecturer_upcoming_consultations"),
        )
        second_booking.refresh_from_db()
        self.assertEqual(second_booking.slot_id, overlapping_proposal.id)

    def test_normal_booking_cannot_overlap_a_pending_reschedule_proposal(self):
        booking = self.create_approved_booking(
            self.now + timedelta(hours=5)
        )
        proposed_slot = self.create_slot(self.now + timedelta(days=2))
        self.post_request(self.student_client, booking, proposed_slot)
        overlapping_slot = self.create_slot(
            proposed_slot.start_time + timedelta(minutes=15)
        )

        response = self.student_client.post(
            reverse("request_consultation", args=[overlapping_slot.id]),
            {
                "purpose": "Project discussion",
                "consultation_type": "Online",
            },
            follow=True,
        )

        self.assertContains(response, "This slot is no longer available.")
        self.assertFalse(Booking.objects.filter(slot=overlapping_slot).exists())

    def test_second_student_cannot_book_same_slot(self):
        slot = self.create_slot(self.now + timedelta(days=2))
        self.post_booking_request(self.student_client, slot)

        suffix = uuid4().hex[:8]
        second_user = User.objects.create_user(username=f"second-{suffix}")
        Student.objects.create(user=second_user, student_id=f"S2-{suffix}")
        second_client = self.client_class()
        second_client.force_login(second_user)

        response = self.post_booking_request(second_client, slot)

        self.assertContains(response, "This slot is no longer available.")
        self.assertEqual(Booking.objects.filter(slot=slot).count(), 1)
        booking = Booking.objects.get(slot=slot)
        self.assertEqual(booking.student, self.student)
        self.assertEqual(booking.status, "Pending")
        
    def test_student_cannot_book_overlapping_slot_with_different_lecturer(self):
        other_lecturer, _ = self.create_other_lecturer()
        start_time = self.now + timedelta(days=2)
        existing_slot = self.create_slot_interval(
            start_time,
            start_time + timedelta(hours=1),
            self.lecturer,
        )
        Booking.objects.create(
            student=self.student,
            slot=existing_slot,
            purpose="Existing consultation",
            status="Approved",
        )
        proposed_slot = self.create_slot_interval(
            start_time + timedelta(minutes=30),
            start_time + timedelta(hours=2),
            other_lecturer,
        )

        response = self.post_booking_request(self.student_client, proposed_slot)

        self.assertContains(
            response,
            "You already have another consultation during this time.",
        )
        self.assertFalse(Booking.objects.filter(slot=proposed_slot).exists())

    def test_student_can_book_non_overlapping_slot_with_different_lecturer(self):
        other_lecturer, _ = self.create_other_lecturer()
        start_time = self.now + timedelta(days=2)
        existing_slot = self.create_slot(start_time)
        Booking.objects.create(
            student=self.student,
            slot=existing_slot,
            purpose="Existing consultation",
            status="Approved",
        )
        proposed_slot = self.create_slot(
            start_time + timedelta(hours=1),
            lecturer=other_lecturer,
        )

        response = self.post_booking_request(self.student_client, proposed_slot)

        self.assertNotContains(
            response,
            "You already have another consultation during this time.",
        )
        self.assertTrue(Booking.objects.filter(slot=proposed_slot).exists())

    def test_pending_and_approved_bookings_block_but_inactive_statuses_do_not(self):
        other_lecturer, _ = self.create_other_lecturer()
        base_time = self.now + timedelta(days=2)

        for index, status in enumerate(
            ("Pending", "Approved", "Cancelled", "Rejected", "Completed")
        ):
            with self.subTest(status=status):
                start_time = base_time + timedelta(days=index)
                existing_slot = self.create_slot(start_time)
                Booking.objects.create(
                    student=self.student,
                    slot=existing_slot,
                    purpose="Existing consultation",
                    status=status,
                )
                proposed_slot = self.create_slot(
                    start_time,
                    lecturer=other_lecturer,
                )

                response = self.post_booking_request(
                    self.student_client,
                    proposed_slot,
                )

                if status in ("Pending", "Approved"):
                    self.assertContains(
                        response,
                        "You already have another consultation during this time.",
                    )
                    self.assertFalse(
                        Booking.objects.filter(slot=proposed_slot).exists()
                    )
                else:
                    self.assertNotContains(
                        response,
                        "You already have another consultation during this time.",
                    )
                    self.assertTrue(
                        Booking.objects.filter(slot=proposed_slot).exists()
                    )

    def test_student_overlap_check_handles_contained_intervals(self):
        other_lecturer, _ = self.create_other_lecturer()
        base_time = self.now + timedelta(days=2)
        intervals = (
            (
                base_time,
                base_time + timedelta(hours=1),
                base_time + timedelta(minutes=15),
                base_time + timedelta(minutes=45),
            ),
            (
                base_time + timedelta(days=1, minutes=15),
                base_time + timedelta(days=1, minutes=45),
                base_time + timedelta(days=1),
                base_time + timedelta(days=1, hours=1),
            ),
        )

        for existing_start, existing_end, proposed_start, proposed_end in intervals:
            with self.subTest(
                existing_start=existing_start,
                proposed_start=proposed_start,
            ):
                existing_slot = self.create_slot_interval(
                    existing_start,
                    existing_end,
                    self.lecturer,
                )
                Booking.objects.create(
                    student=self.student,
                    slot=existing_slot,
                    purpose="Existing consultation",
                    status="Pending",
                )
                proposed_slot = self.create_slot_interval(
                    proposed_start,
                    proposed_end,
                    other_lecturer,
                )

                response = self.post_booking_request(
                    self.student_client,
                    proposed_slot,
                )

                self.assertContains(
                    response,
                    "You already have another consultation during this time.",
                )
                self.assertFalse(
                    Booking.objects.filter(slot=proposed_slot).exists()
                )

    def test_lecturer_cannot_approve_booking_conflicting_with_student_schedule(self):
        other_lecturer, other_lecturer_client = self.create_other_lecturer()
        start_time = self.now + timedelta(days=2)
        existing_slot = self.create_slot(start_time)
        Booking.objects.create(
            student=self.student,
            slot=existing_slot,
            purpose="Existing consultation",
            status="Approved",
        )
        proposed_slot = self.create_slot(start_time, lecturer=other_lecturer)
        pending_booking = Booking.objects.create(
            student=self.student,
            slot=proposed_slot,
            purpose="Pending consultation",
            status="Pending",
        )

        response = other_lecturer_client.post(
            reverse("update_booking_status", args=[pending_booking.id]),
            {"status": "Approved"},
            follow=True,
        )

        self.assertContains(
            response,
            "You already have another consultation during this time.",
        )
        pending_booking.refresh_from_db()
        self.assertEqual(pending_booking.status, "Pending")

    def test_student_reschedule_request_rejects_overlapping_student_schedule(self):
        other_lecturer, _ = self.create_other_lecturer()
        booking = self.create_approved_booking(
            self.now + timedelta(hours=5)
        )
        proposed_start = self.now + timedelta(days=2)
        proposed_slot = self.create_slot(proposed_start)
        conflicting_slot = self.create_slot(
            proposed_start,
            lecturer=other_lecturer,
        )
        Booking.objects.create(
            student=self.student,
            slot=conflicting_slot,
            purpose="Conflicting consultation",
            status="Approved",
        )
        original_slot_id = booking.slot_id

        response = self.post_request(
            self.student_client,
            booking,
            proposed_slot,
            follow=True,
        )

        self.assertContains(
            response,
            "You already have another consultation during this time.",
        )
        booking.refresh_from_db()
        self.assertEqual(booking.slot_id, original_slot_id)
        self.assertFalse(
            RescheduleRequest.objects.filter(booking=booking).exists()
        )

    def test_lecturer_reschedule_rejects_overlapping_student_schedule(self):
        other_lecturer, _ = self.create_other_lecturer()
        booking = self.create_approved_booking(
            self.now + timedelta(hours=5)
        )
        proposed_start = self.now + timedelta(days=2)
        proposed_slot = self.create_slot(proposed_start)
        conflicting_slot = self.create_slot(
            proposed_start,
            lecturer=other_lecturer,
        )
        Booking.objects.create(
            student=self.student,
            slot=conflicting_slot,
            purpose="Conflicting consultation",
            status="Approved",
        )
        original_slot_id = booking.slot_id

        response = self.post_request(
            self.lecturer_client,
            booking,
            proposed_slot,
            follow=True,
        )

        self.assertContains(
            response,
            "You already have another consultation during this time.",
        )
        booking.refresh_from_db()
        self.assertEqual(booking.slot_id, original_slot_id)
        self.assertFalse(
            RescheduleRequest.objects.filter(booking=booking).exists()
        )

    def test_student_cannot_accept_lecturer_reschedule_with_overlap(self):
        other_lecturer, _ = self.create_other_lecturer()
        booking = self.create_approved_booking(
            self.now + timedelta(hours=5)
        )
        proposed_start = self.now + timedelta(days=2)
        proposed_slot = self.create_slot(proposed_start)
        reschedule_request = RescheduleRequest.objects.create(
            booking=booking,
            proposed_slot=proposed_slot,
            requester_role="Lecturer",
        )
        conflicting_slot = self.create_slot(
            proposed_start,
            lecturer=other_lecturer,
        )
        Booking.objects.create(
            student=self.student,
            slot=conflicting_slot,
            purpose="Conflicting consultation",
            status="Approved",
        )
        original_slot_id = booking.slot_id

        response = self.student_client.post(
            reverse(
                "review_reschedule_request",
                args=[reschedule_request.id],
            ),
            {"decision": "Approve"},
            follow=True,
        )

        self.assertContains(
            response,
            "You already have another consultation during this time.",
        )
        booking.refresh_from_db()
        reschedule_request.refresh_from_db()
        self.assertEqual(booking.slot_id, original_slot_id)
        self.assertEqual(reschedule_request.status, "Rejected")

    def test_past_time_today_cannot_be_booked(self):
        past_slot = self.create_slot(
            timezone.localtime(self.now) - timedelta(minutes=5)
        )

        with patch(
            "consultations.views_student.timezone.now",
            return_value=self.now,
        ):
            response = self.student_client.post(
                reverse("request_consultation", args=[past_slot.id]),
                {
                    "purpose": "Project discussion",
                    "consultation_type": "Online",
                },
                follow=True,
            )

        self.assertContains(response, "This consultation slot has already passed.")
        self.assertFalse(Booking.objects.filter(slot=past_slot).exists())

    def test_lecturer_rescheduling_rejects_overlapping_active_booking(self):
        booking = self.create_approved_booking(
            self.now + timedelta(hours=5)
        )
        proposed_slot = self.create_slot(self.now + timedelta(days=2))
        conflicting_slot = ConsultationSlot.objects.create(
            lecturer=self.lecturer,
            consultation_date=proposed_slot.consultation_date,
            start_time=proposed_slot.start_time + timedelta(minutes=15),
            end_time=proposed_slot.end_time + timedelta(minutes=15),
        )
        other_student_user = User.objects.create_user(
            username=f"other-{uuid4().hex[:8]}",
        )
        other_student = Student.objects.create(
            user=other_student_user,
            student_id=f"S-{uuid4().hex[:8]}",
        )
        Booking.objects.create(
            student=other_student,
            slot=conflicting_slot,
            purpose="Conflicting consultation",
            status="Approved",
        )

        response = self.lecturer_client.post(
            reverse("reschedule_booking", args=[booking.id]),
            {"slot_id": proposed_slot.id, "reason": "Schedule change"},
            follow=True,
        )

        self.assertContains(
            response,
            "That consultation slot is no longer available.",
        )
        booking.refresh_from_db()
        self.assertNotEqual(booking.slot_id, proposed_slot.id)
        self.assertFalse(
            RescheduleRequest.objects.filter(booking=booking).exists()
        )

    def test_two_hour_boundary_is_inclusive_for_both_roles(self):
        booking = self.create_approved_booking(
            self.now + timedelta(hours=2)
        )
        proposed_slot = self.create_slot(self.now + timedelta(days=2))

        response = self.post_request(
            self.student_client,
            booking,
            proposed_slot,
            now=self.now,
        )

        self.assertRedirects(response, reverse("my_bookings"))
        self.assertTrue(
            RescheduleRequest.objects.filter(booking=booking).exists()
        )

        lecturer_boundary_booking = self.create_approved_booking(
            self.now + timedelta(hours=2)
        )
        lecturer_boundary_proposal = self.create_slot(
            self.now + timedelta(days=3)
        )
        self.post_request(
            self.lecturer_client,
            lecturer_boundary_booking,
            lecturer_boundary_proposal,
            now=self.now,
        )
        self.assertTrue(
            RescheduleRequest.objects.filter(
                booking=lecturer_boundary_booking
            ).exists()
        )

        lecturer_booking = self.create_approved_booking(
            self.now + timedelta(hours=2) - timedelta(seconds=1)
        )
        lecturer_proposal = self.create_slot(self.now + timedelta(days=4))
        with patch(
            "consultations.views_rescheduling.timezone.now",
            return_value=self.now,
        ):
            response = self.lecturer_client.post(
                reverse("reschedule_booking", args=[lecturer_booking.id]),
                {"slot_id": lecturer_proposal.id},
                follow=True,
            )

        self.assertContains(
            response,
            "Rescheduling is not allowed within 2 hours of the consultation.",
        )
        self.assertFalse(
            RescheduleRequest.objects.filter(booking=lecturer_booking).exists()
        )

        student_booking = self.create_approved_booking(
            self.now + timedelta(hours=2) - timedelta(seconds=1)
        )
        student_proposal = self.create_slot(self.now + timedelta(days=5))
        response = self.post_request(
            self.student_client,
            student_booking,
            student_proposal,
            now=self.now,
        )
        self.assertRedirects(response, reverse("my_bookings"))
        self.assertFalse(
            RescheduleRequest.objects.filter(booking=student_booking).exists()
        )

    def test_approval_is_also_blocked_after_two_hour_window(self):
        consultation_start = self.now + timedelta(hours=3)
        booking = self.create_approved_booking(consultation_start)
        original_slot_id = booking.slot_id
        proposed_slot = self.create_slot(self.now + timedelta(days=2))

        request_time = consultation_start - timedelta(hours=2)
        self.post_request(
            self.student_client,
            booking,
            proposed_slot,
            now=request_time,
        )
        reschedule_request = RescheduleRequest.objects.get(booking=booking)

        with patch(
            "consultations.views_rescheduling.timezone.now",
            return_value=consultation_start - timedelta(hours=1),
        ):
            response = self.lecturer_client.post(
                reverse(
                    "review_reschedule_request",
                    args=[reschedule_request.id],
                ),
                {"decision": "Approve"},
                follow=True,
            )

        self.assertContains(
            response,
            "Rescheduling is not allowed within 2 hours of the consultation.",
        )
        booking.refresh_from_db()
        reschedule_request.refresh_from_db()
        self.assertEqual(booking.slot_id, original_slot_id)
        self.assertEqual(reschedule_request.status, "Cancelled")

    def test_unavailable_proposed_slot_is_rejected(self):
        booking = self.create_approved_booking(
            self.now + timedelta(hours=5)
        )
        proposed_slot = self.create_slot(self.now + timedelta(days=2))
        other_student_user = User.objects.create_user(
            username=f"other-{uuid4().hex[:8]}",
        )
        other_student = Student.objects.create(
            user=other_student_user,
            student_id=f"S-{uuid4().hex[:8]}",
        )
        Booking.objects.create(
            student=other_student,
            slot=proposed_slot,
            purpose="Already booked",
            status="Approved",
        )

        response = self.student_client.post(
            reverse("reschedule_booking", args=[booking.id]),
            {"slot_id": proposed_slot.id, "reason": "Schedule change"},
            follow=True,
        )

        self.assertContains(response, "That consultation slot is no longer available.")
        self.assertFalse(
            RescheduleRequest.objects.filter(booking=booking).exists()
        )

    def test_my_bookings_actions_follow_booking_status(self):
        approved = self.create_approved_booking(
            self.now + timedelta(hours=5)
        )
        pending = Booking.objects.create(
            student=self.student,
            slot=self.create_slot(self.now + timedelta(days=3)),
            purpose="Pending consultation",
            status="Pending",
        )
        rejected = Booking.objects.create(
            student=self.student,
            slot=self.create_slot(self.now + timedelta(days=4)),
            purpose="Rejected consultation",
            status="Rejected",
        )

        response = self.student_client.get(reverse("my_bookings"))

        self.assertContains(response, "View Details", count=3)
        self.assertContains(response, "Reschedule", count=1)
        self.assertContains(response, "Cancel", count=2)
        self.assertContains(
            response,
            reverse("reschedule_booking", args=[approved.id]),
        )
        self.assertContains(
            response,
            reverse("cancel_consultation", args=[approved.id]),
        )
        self.assertContains(
            response,
            reverse("cancel_consultation", args=[pending.id]),
        )
        self.assertNotContains(
            response,
            reverse("reschedule_booking", args=[pending.id]),
        )
        self.assertNotContains(
            response,
            reverse("reschedule_booking", args=[rejected.id]),
        )
        self.assertNotContains(
            response,
            reverse("cancel_consultation", args=[rejected.id]),
        )

    def test_approved_booking_can_be_cancelled_independently(self):
        booking = self.create_approved_booking(
            self.now + timedelta(hours=5)
        )

        response = self.student_client.post(
            reverse("cancel_consultation", args=[booking.id]),
            follow=True,
        )

        self.assertRedirects(response, reverse("my_bookings"))
        booking.refresh_from_db()
        self.assertEqual(booking.status, "Cancelled")

    def test_reschedule_form_only_lists_free_slots_for_booking_lecturer(self):
        booking = self.create_approved_booking(
            self.now + timedelta(hours=5)
        )
        available_slot = self.create_slot(self.now + timedelta(days=2))
        booked_slot = self.create_slot(self.now + timedelta(days=3))
        other_student_user = User.objects.create_user(
            username=f"other-{uuid4().hex[:8]}",
        )
        other_student = Student.objects.create(
            user=other_student_user,
            student_id=f"S-{uuid4().hex[:8]}",
        )
        Booking.objects.create(
            student=other_student,
            slot=booked_slot,
            purpose="Already booked",
            status="Pending",
        )
        other_lecturer_user = User.objects.create_user(
            username=f"other-lecturer-{uuid4().hex[:8]}",
        )
        other_lecturer = Lecturer.objects.create(
            user=other_lecturer_user,
            lecturer_id=f"L-{uuid4().hex[:8]}",
        )
        other_lecturer_slot = self.create_slot(
            self.now + timedelta(days=4),
            lecturer=other_lecturer,
        )

        response = self.student_client.get(
            reverse("reschedule_booking", args=[booking.id])
        )

        self.assertContains(response, "Current Booking")
        self.assertContains(response, "Proposed New Consultation")
        self.assertContains(response, "Reason for Rescheduling")
        self.assertContains(response, f'value="{available_slot.id}"')
        self.assertNotContains(response, f'value="{booked_slot.id}"')
        self.assertNotContains(response, f'value="{other_lecturer_slot.id}"')

    def test_edit_availability_page_keeps_existing_slot_fields(self):
        slot = self.create_slot(self.now + timedelta(days=2))

        response = self.lecturer_client.get(
            reverse("edit_availability", args=[slot.id])
        )

        self.assertContains(response, "Edit Consultation Slot")
        self.assertContains(response, 'name="consultation_date"')
        self.assertContains(response, 'name="start_time"')
        self.assertContains(response, 'name="end_time"')
        self.assertContains(response, reverse("lecturer_availability"))

    def test_availability_actions_follow_slot_booking_status(self):
        test_start = self.now.replace(
            hour=10,
            minute=0,
            second=0,
            microsecond=0,
        )
        days_until_sunday = (6 - test_start.weekday()) % 7 or 7
        approved = self.create_approved_booking(
            test_start + timedelta(days=days_until_sunday)
        )
        pending_slot = self.create_slot(
            test_start + timedelta(days=days_until_sunday + 1)
        )
        Booking.objects.create(
            student=self.student,
            slot=pending_slot,
            purpose="Pending consultation",
            status="Pending",
        )
        open_slot = self.create_slot(
            test_start + timedelta(days=days_until_sunday + 2)
        )

        approved_response = self.lecturer_client.get(
            reverse("lecturer_availability"),
            {"date": approved.slot.consultation_date.isoformat()},
        )
        self.assertContains(
            approved_response,
            f'href="{reverse("reschedule_booking", args=[approved.id])}">Reschedule</a>',
        )
        self.assertNotContains(approved_response, ">View</a>")

        pending_response = self.lecturer_client.get(
            reverse("lecturer_availability"),
            {"date": pending_slot.consultation_date.isoformat()},
        )
        self.assertContains(
            pending_response,
            f'href="{reverse("lecturer_booking_requests")}">Review</a>',
        )

        open_response = self.lecturer_client.get(
            reverse("lecturer_availability"),
            {"date": open_slot.consultation_date.isoformat()},
        )
        self.assertContains(
            open_response,
            f'href="{reverse("edit_availability", args=[open_slot.id])}">Edit</a>',
        )
        self.assertContains(
            open_response,
            f'action="{reverse("delete_availability", args=[open_slot.id])}"',
        )

    def test_availability_week_shows_sunday_through_thursday_across_year(self):
        thursday = date(2026, 1, 1)
        friday = date(2026, 1, 2)
        thursday_start = timezone.make_aware(datetime(2026, 1, 1, 10))
        thursday_slot = ConsultationSlot.objects.create(
            lecturer=self.lecturer,
            consultation_date=thursday,
            start_time=thursday_start,
            end_time=thursday_start + timedelta(hours=1),
        )
        friday_start = timezone.make_aware(datetime(2026, 1, 2, 10))
        friday_slot = ConsultationSlot.objects.create(
            lecturer=self.lecturer,
            consultation_date=friday,
            start_time=friday_start,
            end_time=friday_start + timedelta(hours=1),
        )

        response = self.lecturer_client.get(
            reverse("lecturer_availability"),
            {"week": thursday.isoformat()},
        )

        self.assertEqual(len(response.context["weekdays"]), 5)
        self.assertContains(response, '<a class="availability-day', count=5)
        self.assertEqual(
            [day["date"] for day in response.context["weekdays"]],
            [
                date(2025, 12, 28),
                date(2025, 12, 29),
                date(2025, 12, 30),
                date(2025, 12, 31),
                thursday,
            ],
        )
        self.assertEqual(response.context["week_start"], date(2025, 12, 28))
        self.assertEqual(response.context["week_end"], thursday)
        self.assertEqual(
            response.context["week_label"],
            "28 December 2025–1 January 2026",
        )
        self.assertEqual(
            response.context["weekdays"][-1]["slots"],
            [thursday_slot],
        )
        self.assertContains(response, "Sun 28 Dec")
        self.assertContains(response, "Thu 1 Jan")
        self.assertNotContains(response, "Fri 2 Jan")
        self.assertNotContains(response, "Sat 3 Jan")

        friday_slot.refresh_from_db()
        self.assertEqual(friday_slot.consultation_date, friday)

        next_response = self.lecturer_client.get(
            reverse("lecturer_availability"),
            {
                "week": response.context["next_week"].isoformat(),
                "date": response.context["next_selected_date"].isoformat(),
            },
        )
        self.assertEqual(next_response.context["week_start"], date(2026, 1, 4))
        self.assertEqual(next_response.context["week_end"], date(2026, 1, 8))
        self.assertContains(next_response, '<a class="availability-day', count=5)
        self.assertEqual(
            [day["date"] for day in next_response.context["weekdays"]][0],
            date(2026, 1, 4),
        )

        previous_response = self.lecturer_client.get(
            reverse("lecturer_availability"),
            {
                "week": next_response.context["previous_week"].isoformat(),
                "date": next_response.context["previous_selected_date"].isoformat(),
            },
        )
        self.assertEqual(previous_response.context["week_start"], date(2025, 12, 28))
        self.assertContains(previous_response, '<a class="availability-day', count=5)
