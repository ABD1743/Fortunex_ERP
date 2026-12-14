from django.urls import path

from fortunex.modules.hr.api import views

urlpatterns = [
    path("employees", views.EmployeeListView.as_view(), name="hr-employees"),
    path("departments", views.DepartmentListView.as_view(), name="hr-departments"),
    path("employees/<uuid:pk>/first-password", views.FirstPasswordView.as_view(), name="hr-first-password"),
]
