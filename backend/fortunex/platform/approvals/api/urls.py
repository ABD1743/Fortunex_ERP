from django.urls import path
from rest_framework.routers import SimpleRouter

from fortunex.platform.approvals.api.views import ApprovalPolicyViewSet, ApprovalRequestViewSet, InboxView

router = SimpleRouter(trailing_slash=False)
router.register("requests", ApprovalRequestViewSet, basename="approval-request")
router.register("policies", ApprovalPolicyViewSet, basename="approval-policy")

urlpatterns = [path("inbox", InboxView.as_view(), name="approval-inbox"), *router.urls]
