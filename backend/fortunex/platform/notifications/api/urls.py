from django.urls import path

from fortunex.platform.notifications.api import views

urlpatterns = [
    path("", views.NotificationListView.as_view(), name="notification-list"),
    path("summary", views.SummaryView.as_view(), name="notification-summary"),
    path("read-all", views.MarkAllReadView.as_view(), name="notification-read-all"),
    path("preferences", views.PreferencesView.as_view(), name="notification-preferences"),
    path("deliveries", views.DeliveryLogView.as_view(), name="notification-deliveries"),
    path("<uuid:pk>/read", views.MarkReadView.as_view(), name="notification-read"),
]
