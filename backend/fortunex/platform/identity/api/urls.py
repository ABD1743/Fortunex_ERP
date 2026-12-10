from django.urls import path

from fortunex.platform.identity.api.views import MeView

urlpatterns = [
    path("me", MeView.as_view(), name="me"),
]
