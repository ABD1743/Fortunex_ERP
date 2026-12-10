from rest_framework.routers import SimpleRouter

from fortunex.platform.tenancy.api.views import BusinessHolidayViewSet, CompanyViewSet, LocationViewSet

router = SimpleRouter(trailing_slash=False)
router.register("companies", CompanyViewSet, basename="company")
router.register("locations", LocationViewSet, basename="location")
router.register("holidays", BusinessHolidayViewSet, basename="business-holiday")

urlpatterns = router.urls
