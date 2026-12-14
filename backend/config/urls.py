from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from fortunex.platform.observability.views import liveness, readiness

api_v1 = [
    path("", include("fortunex.platform.identity.api.urls")),
    path("tenancy/", include("fortunex.platform.tenancy.api.urls")),
    path("access/", include("fortunex.platform.access.api.urls")),
    path("approvals/", include("fortunex.platform.approvals.api.urls")),
    path("notifications/", include("fortunex.platform.notifications.api.urls")),
    path("documents/", include("fortunex.platform.documents.api.urls")),
    path("ai/", include("fortunex.platform.ai.api.urls")),
    path("rules/", include("fortunex.platform.rules.api.urls")),
    path("masters/", include("fortunex.modules.masters.api.urls")),
    path("hr/", include("fortunex.modules.hr.api.urls")),
]

urlpatterns = [
    path("health/live", liveness, name="health-live"),
    path("health/ready", readiness, name="health-ready"),
    path("api/v1/", include((api_v1, "v1"))),
    path("api/schema/", SpectacularAPIView.as_view(), name="openapi-schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="openapi-schema"), name="openapi-docs"),
]
