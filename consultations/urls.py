from . import views_lecturer
from . import views_auth, views_student, views_lecturer
from . import views_rescheduling
from django.urls import path


urlpatterns = [
    path(
        'reschedule/<int:booking_id>/',
        views_rescheduling.reschedule_booking,
        name='reschedule_booking'
    ),
    path(
        'reschedule-request/<int:request_id>/respond/',
        views_rescheduling.review_reschedule_request,
        name='review_reschedule_request'
    ),
    path(
    'lecturer/delete-availability/<int:slot_id>/',
    views_lecturer.delete_availability,
    name='delete_availability'
),
path(
    'lecturer/edit-availability/<int:slot_id>/',
    views_lecturer.edit_availability,
    name='edit_availability'
),

path(
    'lecturer/complete-consultation/<int:booking_id>/',
    views_lecturer.complete_consultation,
    name='complete_consultation'
),
path(
    'lecturer/update-consultation-details/<int:booking_id>/',
    views_lecturer.update_consultation_details,
    name='update_consultation_details'
),

    path(
    'lecturer/booking-requests/',
    views_lecturer.lecturer_booking_requests,
    name='lecturer_booking_requests'
),

path(
    'lecturer/upcoming-consultations/',
    views_lecturer.lecturer_upcoming_consultations,
    name='lecturer_upcoming_consultations'
),

path(
    'lecturer/update-booking/<int:booking_id>/',
    views_lecturer.update_booking_status,
    name='update_booking_status'
),
    path(
    'lecturer/my-availability/',
    views_lecturer.lecturer_availability,
    name='lecturer_availability'
),
    path('login/', views_auth.login_view, name='login'),
    path('logout/', views_auth.logout_view, name='logout'),

    path(
        'student/dashboard/',
        views_auth.student_dashboard,
        name='student_dashboard'
    ),

    path(
        'lecturer/dashboard/',
        views_auth.lecturer_dashboard,
        name='lecturer_dashboard'
    ),

    path(
        'student/available-slots/',
        views_student.view_available_slots,
        name='available_slots'
    ),

    path(
    'student/request-consultation/<int:slot_id>/',
    views_student.request_consultation,
    name='request_consultation'
    ),

    path(
    'student/my-bookings/',
    views_student.view_my_bookings,
    name='my_bookings'
    ),

    path(
    'student/cancel-consultation/<int:booking_id>/',
    views_student.cancel_consultation,
    name='cancel_consultation'
    ),

]
