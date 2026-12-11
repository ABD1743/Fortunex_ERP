from django.urls import path

from fortunex.platform.documents.api import views

urlpatterns = [
    path("", views.DocumentListView.as_view(), name="document-list"),
    path("types", views.DocumentTypeListView.as_view(), name="document-types"),
    path("intake", views.IntakeView.as_view(), name="document-intake"),
    path("intake/<uuid:pk>", views.IntakeDetailView.as_view(), name="document-intake-detail"),
    path("queue", views.QueueView.as_view(), name="document-queue"),
    path("files/<str:token>", views.FileDownloadView.as_view(), name="document-file"),
    path("versions/<uuid:pk>/download-link", views.DownloadLinkView.as_view(), name="document-download-link"),
    path("versions/<uuid:pk>/text", views.VersionTextView.as_view(), name="document-version-text"),
    path("versions/<uuid:pk>/retry", views.VersionRetryView.as_view(), name="document-version-retry"),
    path("<uuid:pk>", views.DocumentDetailView.as_view(), name="document-detail"),
    path("<uuid:pk>/archive", views.DocumentArchiveView.as_view(), name="document-archive"),
    path("<uuid:pk>/versions", views.DocumentNewVersionView.as_view(), name="document-new-version"),
]
