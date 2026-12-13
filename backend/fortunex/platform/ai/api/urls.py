from django.urls import path

from fortunex.platform.ai.api import views

urlpatterns = [
    path("status", views.AiStatusView.as_view(), name="ai-status"),
    path("runs", views.RunListView.as_view(), name="ai-runs"),
    path("versions/<uuid:pk>/extract", views.VersionExtractView.as_view(), name="ai-version-extract"),
    path("drafts", views.DraftListView.as_view(), name="ai-drafts"),
    path("drafts/<uuid:pk>", views.DraftDetailView.as_view(), name="ai-draft-detail"),
    path("drafts/<uuid:pk>/submit", views.DraftSubmitView.as_view(), name="ai-draft-submit"),
    path("drafts/<uuid:pk>/recheck", views.DraftRecheckView.as_view(), name="ai-draft-recheck"),
    path("drafts/<uuid:pk>/reject", views.DraftRejectView.as_view(), name="ai-draft-reject"),
    path("settings", views.CompanySettingView.as_view(), name="ai-settings"),
    path("policies", views.PolicyListView.as_view(), name="ai-policies"),
    path("policies/<str:doc_type>", views.PolicyDetailView.as_view(), name="ai-policy-detail"),
]
