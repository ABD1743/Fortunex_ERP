from django.urls import path

from fortunex.platform.identity.api.views import ChangePasswordView, MeView, SignInView, SignOutView

urlpatterns = [
    path("me", MeView.as_view(), name="me"),
    path("auth/sign-in", SignInView.as_view(), name="sign-in"),
    path("auth/change-password", ChangePasswordView.as_view(), name="change-password"),
    path("auth/sign-out", SignOutView.as_view(), name="sign-out"),
]
