from django.apps import AppConfig


class AiConfig(AppConfig):
    name = "fortunex.platform.ai"
    label = "ai"
    verbose_name = "AI Platform Core"

    def ready(self) -> None:
        from fortunex.platform.ai import order_rules, review, worker  # noqa: F401 - order_rules registers rules
        from fortunex.platform.documents.events import DocumentTypeConfirmed, DocumentVersionProcessed
        from fortunex.shared_kernel.application.events import subscribe

        review.install()
        subscribe(DocumentVersionProcessed, worker.on_version_processed)
        subscribe(DocumentTypeConfirmed, worker.on_type_confirmed)
