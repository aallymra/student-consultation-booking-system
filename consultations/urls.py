from django.urls import path
from . import views_auth

urlpatterns = [
    path('login/', views_auth.login_view, name='login'),
    path('logout/', views_auth.logout_view, name='logout'),
    path('student/dashboard/', views_auth.student_dashboard, name='student_dashboard'),
    path('lecturer/dashboard/', views_auth.lecturer_dashboard, name='lecturer_dashboard'),
]