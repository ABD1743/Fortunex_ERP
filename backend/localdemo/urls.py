from django.urls import path

from localdemo import views

urlpatterns = [
    path("entra/<str:tenant>/discovery/v2.0/keys", views.jwks, name="localdemo-jwks"),
    path("people", views.people, name="localdemo-people"),
    path("token", views.token, name="localdemo-token"),
]
