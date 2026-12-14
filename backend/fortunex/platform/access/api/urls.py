from django.urls import path

from fortunex.platform.access.api.views import TeamListView

urlpatterns = [path("teams", TeamListView.as_view(), name="access-teams")]
