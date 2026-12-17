from django.urls import path
from . import views_auth, views_student

urlpatterns = [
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
