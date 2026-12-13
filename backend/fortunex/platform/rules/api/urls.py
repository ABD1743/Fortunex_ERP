from django.urls import path

from fortunex.platform.rules.api import views

urlpatterns = [
    path("", views.RuleListView.as_view(), name="rule-list"),
    path("<str:code>", views.RuleSettingView.as_view(), name="rule-setting"),
]
