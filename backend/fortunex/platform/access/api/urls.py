from django.urls import path

from fortunex.platform.access.api.views import (
    DelegationListView,
    DelegationOptionsView,
    EndDelegationView,
    TeamListView,
)

urlpatterns = [
    path("teams", TeamListView.as_view(), name="access-teams"),
    path("delegations", DelegationListView.as_view(), name="access-delegations"),
    path("delegations/options", DelegationOptionsView.as_view(), name="access-delegation-options"),
    path("delegations/<uuid:pk>/end", EndDelegationView.as_view(), name="access-delegation-end"),
]
