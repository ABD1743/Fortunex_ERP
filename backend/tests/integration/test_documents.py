"""Document intake against PostgreSQL: upload, processing queue (scan → read → classify),
duplicates, versions, containers, review, notifications, row-level security and the API."""

from __future__ import annotations

import io
import zipfile
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from docx import Document as WordDocument
from rest_framework.test import APIClient

from fortunex.platform.documents import intake, pipeline, services
from fortunex.platform.documents.domain.rules import (
    MAX_ATTEMPTS,
    JobStatus,
    Outcome,
    ScanStatus,
    Stage,
    TextStatus,
    TypeSource,
    VersionStatus,
)
from fortunex.platform.documents.models import (
    Document,
    DocumentJob,
    DocumentVersion,
    IntakeBatch,
    StoredFile,
)
from fortunex.platform.documents.notifications import BLOCKED, NEEDS_REVIEW
from fortunex.platform.documents.scanning.base import ScanUnavailable, ScanVerdict
from fortunex.platform.documents.seed import seed_document_types
from fortunex.platform.documents.storage.base import get_store, reset_store_cache
from fortunex.platform.notifications.models import Notification
from fortunex.shared_kernel.application import authorization
from fortunex.shared_kernel.application.context import RequestContext, use_context
from fortunex.shared_kernel.domain.errors import AccessDenied, ValidationFailed
from tests.integration.approvals_support import ctx

pytestmark = pytest.mark.postgres

JOB = RequestContext(correlation_id="job-documents", channel="job")


# --- helpers ---------------------------------------------------------------------------------------
def make_pdf(*lines: str) -> bytes:
    """A small, valid one-page PDF with real text (what pdfplumber reads)."""
    text = (
        "BT /F1 11 Tf 40 800 Td 14 TL "
        + " ".join(
            "(" + ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ") '" for ln in lines
        )
        + " ET"
    )
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(text) + text.encode("latin-1") + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def make_docx(*paragraphs: str) -> bytes:
    doc = WordDocument()
    for p in paragraphs:
        doc.add_paragraph(p)
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


PO_LINES = (
    "PURCHASE ORDER",
    "PO NO: 4501234567",
    "Ship date: 15/05/2027  Delivery terms: FOB Chittagong",
    "Style No: FX-1001  Colour: NAVY  Quantity 12000 pcs  Unit price USD 4.25",
)


def files(*pairs: tuple[str, bytes]) -> list[intake.Incoming]:
    return [intake.Incoming(name, io.BytesIO(data)) for name, data in pairs]


def upload(tenant, *pairs: tuple[str, bytes], user=None, **kwargs) -> IntakeBatch:
    with use_context(ctx(tenant, user or tenant["user"])):
        return intake.receive_upload(ctx(tenant, user or tenant["user"]), files(*pairs), **kwargs)


def process() -> pipeline.WorkResult:
    with use_context(JOB):
        return pipeline.work(duration=0)


def only_version(batch: IntakeBatch) -> DocumentVersion:
    item = batch.items.get()
    assert item.outcome == Outcome.ACCEPTED, item.reason
    assert item.version is not None
    return DocumentVersion.objects.select_related("document", "file").get(pk=item.version_id)


@pytest.fixture
def store(tmp_path: Path) -> Iterator[Path]:
    root = tmp_path / "store"
    reset_store_cache()
    with override_settings(
        FORTUNEX={**settings.FORTUNEX, "DOCUMENT_STORAGE": "local", "DOCUMENT_LOCAL_ROOT": str(root),
                  "DOCUMENT_SCANNER": "none", "DOCUMENT_OCR": "none"}
    ):  # fmt: skip
        yield root
    reset_store_cache()


@pytest.fixture
def types(tenant) -> None:
    seed_document_types(tenant["group"].pk)


class FakeScanner:
    engine = "fake"

    def __init__(self, verdict: ScanVerdict | Exception) -> None:
        self.verdict = verdict

    def scan(self, key: str, path: Path) -> ScanVerdict:
        if isinstance(self.verdict, Exception):
            raise self.verdict
        return self.verdict


# --- the main flow ---------------------------------------------------------------------------------
def test_upload_scan_read_and_classify_a_buyer_po(tenant, store, types):
    batch = upload(tenant, ("PO 4501234567.pdf", make_pdf(*PO_LINES)))
    assert (batch.file_count, batch.accepted_count) == (1, 1)
    version = only_version(batch)
    assert version.status == VersionStatus.RECEIVED
    assert version.file.scan_status == ScanStatus.PENDING
    assert get_store().exists(version.file.storage_key)
    assert DocumentJob.objects.get(version=version).stage == Stage.SCAN

    result = process()
    assert (result.done, result.failed) == (3, 0)  # SCAN, READ, CLASSIFY

    version.refresh_from_db()
    version.file.refresh_from_db()
    document = Document.objects.select_related("doc_type").get(pk=version.document_id)
    assert version.status == VersionStatus.READY
    assert version.file.scan_status == ScanStatus.CLEAN
    assert version.file.text_status == TextStatus.DONE
    assert version.file.page_count == 1
    assert version.detected_type == "BUYER_PO"
    assert document.doc_type.code == "BUYER_PO"
    assert document.type_source == TypeSource.RULES
    assert "PO:4501234567" in document.references
    assert document.current_version_id == version.pk
    assert list(DocumentJob.objects.filter(version=version).values_list("status", flat=True).distinct()) == [
        JobStatus.DONE
    ]


def test_same_file_twice_is_a_duplicate(tenant, store, types):
    first = only_version(upload(tenant, ("po.pdf", make_pdf(*PO_LINES))))
    again = upload(tenant, ("copy of po.pdf", make_pdf(*PO_LINES)))
    item = again.items.get()
    assert item.outcome == Outcome.DUPLICATE
    assert item.duplicate_of_id == first.pk
    assert again.duplicate_count == 1
    assert Document.objects.count() == 1


def test_same_content_in_another_company_reuses_the_stored_file(tenant, store, types):
    from fortunex.platform.identity.models import UserCompanyAccess

    UserCompanyAccess.objects.create(user=tenant["user"], company=tenant["ig"])
    fx = only_version(upload(tenant, ("po.pdf", make_pdf(*PO_LINES))))
    ig_ctx = replace(
        ctx(tenant, tenant["user"]),
        company_ids=(tenant["fx"].pk, tenant["ig"].pk),
        active_company_id=tenant["ig"].pk,
    )
    with use_context(ig_ctx):
        ig_batch = intake.receive_upload(ig_ctx, files(("po.pdf", make_pdf(*PO_LINES))))
    ig = only_version(ig_batch)
    assert ig.document.company_id == tenant["ig"].pk
    assert ig.file_id == fx.file_id  # stored and scanned once per group
    assert StoredFile.objects.count() == 1


def test_same_po_number_in_a_different_file_needs_review(tenant, store, types):
    upload(tenant, ("po.pdf", make_pdf(*PO_LINES)))
    process()
    revised = make_pdf(*PO_LINES, "Revised: quantity changed to 13000 pcs")
    second = only_version(upload(tenant, ("po rev.pdf", revised)))
    process()
    second.refresh_from_db()
    assert second.status == VersionStatus.NEEDS_REVIEW
    assert second.possible_duplicate_of is not None
    assert "Possible duplicate" in second.status_reason
    note = Notification.objects.get(recipient=tenant["user"], type_code=NEEDS_REVIEW)
    assert note.link == f"/documents/{second.document_id}"


def test_unclear_document_needs_review_and_a_person_chooses_the_type(tenant, store, types):
    version = only_version(upload(tenant, ("minutes.docx", make_docx("Weekly meeting minutes."))))
    process()
    version.refresh_from_db()
    assert version.status == VersionStatus.NEEDS_REVIEW
    assert Notification.objects.filter(recipient=tenant["user"], type_code=NEEDS_REVIEW).count() == 1

    document = Document.objects.get(pk=version.document_id)
    with use_context(ctx(tenant, tenant["user"])):
        changed = services.update_document(
            document.pk, services.DocumentChange(row_version=document.row_version, doc_type="OTHER")
        )
    assert changed.doc_type is not None
    assert changed.doc_type.code == "OTHER"
    assert changed.type_source == TypeSource.USER
    version.refresh_from_db()
    assert version.status == VersionStatus.READY


def test_type_chosen_at_upload_is_kept(tenant, store, types):
    version = only_version(upload(tenant, ("notes.docx", make_docx("Some notes.")), doc_type="TECH_PACK"))
    process()
    version.refresh_from_db()
    document = Document.objects.select_related("doc_type").get(pk=version.document_id)
    assert document.doc_type.code == "TECH_PACK"
    assert document.type_source == TypeSource.USER
    assert version.status == VersionStatus.READY


def test_new_version_of_a_document(tenant, store, types):
    first = only_version(upload(tenant, ("po.pdf", make_pdf(*PO_LINES))))
    process()
    document = Document.objects.get(pk=first.document_id)
    user_ctx = ctx(tenant, tenant["user"])
    with use_context(user_ctx):
        same = intake.receive_new_version(user_ctx, document, files(("po.pdf", make_pdf(*PO_LINES)))[0])
        assert same.reason_code == "version_identical"
        item = intake.receive_new_version(
            user_ctx, document, files(("po v2.pdf", make_pdf(*PO_LINES, "v2")))[0], "Buyer revision"
        )
    assert item.outcome == Outcome.ACCEPTED
    document.refresh_from_db()
    assert document.version_count == 2
    assert document.current_version_id == item.version_id
    assert item.version.version_no == 2
    assert item.version.comment == "Buyer revision"


def test_bad_files_are_refused_with_a_reason(tenant, store, types):
    batch = upload(
        tenant,
        ("setup.exe", b"MZ\x90\x00"),
        ("invoice.pdf", b"MZ\x90\x00" + b"\x00" * 64),
        ("empty.csv", b""),
        ("ok.csv", b"Style,Qty\nFX-1001,10\n"),
    )
    codes = dict(batch.items.values_list("original_name", "reason_code"))
    assert codes["setup.exe"] == "file_type_not_allowed"
    assert codes["invoice.pdf"] == "file_content_mismatch"
    assert codes["empty.csv"] == "file_empty"
    assert codes["ok.csv"] == ""
    assert (batch.accepted_count, batch.rejected_count) == (1, 3)


def test_zip_is_unpacked_into_documents(tenant, store, types):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("PO/po.pdf", make_pdf(*PO_LINES))
        z.writestr("order.csv", "Buyer PO,Style,Colour,Size,Qty\n4501234567,FX-1001,NAVY,M,10\n")
        z.writestr("tool.exe", b"MZ")
    archive = only_version(upload(tenant, ("documents.zip", buffer.getvalue())))
    process()
    archive.refresh_from_db()
    assert archive.status == VersionStatus.UNPACKED
    children = DocumentVersion.objects.filter(parent=archive).select_related("document__doc_type")
    assert {v.original_name for v in children} == {"po.pdf", "order.csv"}
    assert {v.document.doc_type.code for v in children if v.document.doc_type} == {
        "BUYER_PO",
        "SALES_ORDER_EXCEL",
    }
    refused = archive.document.versions.none()
    assert refused is not None
    batch = IntakeBatch.objects.get(items__version=archive)
    assert batch.items.filter(original_name="tool.exe", outcome=Outcome.REJECTED).exists()
    assert process().done == 0  # running again does nothing (idempotent)


def test_infected_file_is_blocked_and_never_served(tenant, store, types, monkeypatch):
    monkeypatch.setattr(
        pipeline, "get_scanner", lambda: FakeScanner(ScanVerdict("INFECTED", "fake", "EICAR"))
    )
    version = only_version(upload(tenant, ("po.pdf", make_pdf(*PO_LINES))))
    process()
    version.refresh_from_db()
    version.file.refresh_from_db()
    assert version.status == VersionStatus.INFECTED
    assert version.file.scan_status == ScanStatus.INFECTED
    assert not DocumentJob.objects.filter(version=version, stage=Stage.READ).exists()
    assert Notification.objects.filter(recipient=tenant["user"], type_code=BLOCKED).exists()
    with use_context(ctx(tenant, tenant["user"])), pytest.raises(AccessDenied):
        services.download_link(version.pk)


def test_scanner_outage_is_retried_then_fails_safe(tenant, store, types, monkeypatch):
    monkeypatch.setattr(pipeline, "get_scanner", lambda: FakeScanner(ScanUnavailable("down")))
    version = only_version(upload(tenant, ("po.pdf", make_pdf(*PO_LINES))))
    assert process().retried == 1
    job = DocumentJob.objects.get(version=version)
    assert (job.status, job.attempts) == (JobStatus.PENDING, 1)
    DocumentJob.objects.filter(pk=job.pk).update(attempts=MAX_ATTEMPTS - 1, next_attempt_at=job.created_at)
    assert process().failed == 1
    version.refresh_from_db()
    assert version.status == VersionStatus.FAILED
    assert Notification.objects.filter(recipient=tenant["user"], type_code=BLOCKED).exists()

    monkeypatch.setattr(pipeline, "get_scanner", lambda: FakeScanner(ScanVerdict("CLEAN", "fake", "ok")))
    with use_context(ctx(tenant, tenant["user"])):
        services.retry(version.pk)
    assert process().failed == 0
    version.refresh_from_db()
    assert version.status == VersionStatus.READY


def test_download_link_and_text(tenant, store, types):
    version = only_version(upload(tenant, ("po.pdf", make_pdf(*PO_LINES))))
    with use_context(ctx(tenant, tenant["user"])), pytest.raises(Exception, match="not been scanned"):
        services.download_link(version.pk)
    process()
    with use_context(ctx(tenant, tenant["user"])):
        link = services.download_link(version.pk)
        preview = services.text_preview(version.pk)
    grant = services.redeem_link(link.token)
    assert grant.file_name == "po.pdf"
    assert grant.content_type == "application/pdf"
    assert "PURCHASE ORDER" in preview.pages[0]["text"]
    with pytest.raises(Exception):  # noqa: B017,PT011 (any tampering is refused)
        services.redeem_link(link.token[:-2] + "xx")


def test_upload_needs_an_active_company(tenant, store, types):
    no_company = replace(ctx(tenant, tenant["user"]), active_company_id=None)
    with use_context(no_company), pytest.raises(ValidationFailed):
        intake.receive_upload(no_company, files(("a.csv", b"a,b\n")))


# --- row-level security ----------------------------------------------------------------------------
def test_documents_are_company_scoped_and_files_group_scoped(tenant, store, types, as_app_role):
    upload(tenant, ("po.pdf", make_pdf(*PO_LINES)))
    fx_ctx = ctx(tenant, tenant["user"])
    ig_ctx = replace(fx_ctx, company_ids=(tenant["ig"].pk,), active_company_id=tenant["ig"].pk)
    with as_app_role(fx_ctx):
        assert Document.objects.count() == 1
        assert DocumentVersion.objects.count() == 1
        assert DocumentJob.objects.count() == 1
    with as_app_role(ig_ctx):
        assert Document.objects.count() == 0
        assert DocumentVersion.objects.count() == 0
        assert IntakeBatch.objects.count() == 0
        assert DocumentJob.objects.count() == 0
        assert StoredFile.objects.count() == 1  # content is shared within the group
    with as_app_role(None):
        assert StoredFile.objects.count() == 0
        assert Document.objects.count() == 0


# --- API -------------------------------------------------------------------------------------------
def test_api_upload_list_detail_download(tenant, store, types, api):
    client = api(tenant["user"])
    company = {"HTTP_X_COMPANY_ID": str(tenant["fx"].pk)}
    reply = client.post(
        "/api/v1/documents/intake",
        {"files": [SimpleUploadedFile("PO 4501234567.pdf", make_pdf(*PO_LINES), "application/pdf"),
                   SimpleUploadedFile("virus.exe", b"MZ", "application/octet-stream")],
         "comment": "From the buyer"},
        format="multipart",
        **company,
    )  # fmt: skip
    assert reply.status_code == 201, reply.json()
    body = reply.json()
    assert (body["accepted_count"], body["rejected_count"]) == (1, 1)
    document_id = next(i["version"]["document_id"] for i in body["items"] if i["version"])
    process()

    listed = client.get("/api/v1/documents/?doc_type=BUYER_PO", **company).json()
    assert [d["id"] for d in listed["results"]] == [document_id]
    assert client.get("/api/v1/documents/?search=4501234567", **company).json()["count"] == 1

    detail = client.get(f"/api/v1/documents/{document_id}", **company).json()
    assert detail["doc_type"] == "BUYER_PO"
    assert detail["versions"][0]["comment"] == "From the buyer"
    version_id = detail["versions"][0]["id"]

    link = client.post(f"/api/v1/documents/versions/{version_id}/download-link", **company).json()
    download = APIClient().get(link["url"])  # a browser follows the link without the bearer token
    assert download.status_code == 200
    assert b"".join(download.streaming_content).startswith(b"%PDF-")
    assert download["Content-Disposition"].startswith("attachment")
    assert download["X-Content-Type-Options"] == "nosniff"
    assert "sandbox" in download["Content-Security-Policy"]
    assert APIClient().get(link["url"][:-3] + "abc").status_code == 404

    text = client.get(f"/api/v1/documents/versions/{version_id}/text", **company).json()
    assert text["pages"][0]["method"] == "TEXT"

    renamed = client.patch(
        f"/api/v1/documents/{document_id}",
        {"title": "Buyer PO 4501234567", "row_version": detail["row_version"]},
        format="json",
        **company,
    )
    assert renamed.status_code == 200
    stale = client.patch(
        f"/api/v1/documents/{document_id}",
        {"title": "x", "row_version": detail["row_version"]},
        format="json",
        **company,
    )
    assert stale.status_code == 409
    archived = client.post(
        f"/api/v1/documents/{document_id}/archive",
        {"row_version": renamed.json()["row_version"]},
        format="json",
        **company,
    )
    assert archived.json()["status"] == "ARCHIVED"

    history = client.get("/api/v1/documents/intake", **company).json()
    assert history["count"] == 1
    types_ = client.get("/api/v1/documents/types", **company).json()
    assert "BUYER_PO" in {t["code"] for t in types_}


def test_api_refuses_oversized_uploads_before_reading_them(tenant, store, types, api):
    client = api(tenant["user"])
    with override_settings(FORTUNEX={**settings.FORTUNEX, "DOCUMENT_MAX_REQUEST_MB": 0}):
        reply = client.post(
            "/api/v1/documents/intake",
            {"files": [SimpleUploadedFile("a.csv", b"Style,Qty\nFX,1\n", "text/csv")]},
            format="multipart",
        )
    assert reply.status_code == 413
    assert IntakeBatch.objects.count() == 0


def test_api_queue_needs_permission(tenant, store, types, api):
    client = api(tenant["user"])
    assert client.get("/api/v1/documents/queue").status_code == 403

    class AllowManage:
        def has_permission(self, ctx, permission, *, company_id=None):
            return permission == "documents.manage"

    authorization.set_permission_checker(AllowManage())
    try:
        upload(tenant, ("a.csv", b"Style,Qty\nFX,1\n"))
        reply = client.get("/api/v1/documents/queue?status=PENDING")
        assert reply.status_code == 200
        assert reply.json()["count"] == 1
    finally:
        authorization.set_permission_checker(authorization.DenyAllChecker())


def test_api_cannot_see_another_companys_document(tenant, store, types, api):
    upload(tenant, ("po.pdf", make_pdf(*PO_LINES)))
    document = Document.objects.get()
    from fortunex.platform.identity.models import User, UserCompanyAccess

    outsider = User.objects.create_user(
        email="ig@fortunex.example", display_name="IG user", group=tenant["group"]
    )
    UserCompanyAccess.objects.create(user=outsider, company=tenant["ig"], is_default=True)
    assert api(outsider).get(f"/api/v1/documents/{document.pk}").status_code == 404
