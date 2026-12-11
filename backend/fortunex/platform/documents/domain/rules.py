"""Document intake rules without framework code: states, file kinds, content sniffing, limits,
file-name cleaning and retry timing (guide §3)."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum


class Source(StrEnum):
    UPLOAD = "UPLOAD"
    EMAIL = "EMAIL"
    ARCHIVE = "ARCHIVE"  # a member of a ZIP or an attachment of an uploaded e-mail
    API = "API"


class Outcome(StrEnum):
    ACCEPTED = "ACCEPTED"
    DUPLICATE = "DUPLICATE"
    REJECTED = "REJECTED"


class ScanStatus(StrEnum):
    PENDING = "PENDING"
    CLEAN = "CLEAN"
    INFECTED = "INFECTED"
    ERROR = "ERROR"


class TextStatus(StrEnum):
    PENDING = "PENDING"
    DONE = "DONE"
    NEEDS_OCR = "NEEDS_OCR"  # scanned pages and no OCR service configured
    NONE = "NONE"  # nothing to read (container, unsupported legacy format)
    FAILED = "FAILED"


class VersionStatus(StrEnum):
    RECEIVED = "RECEIVED"
    SCANNING = "SCANNING"
    PROCESSING = "PROCESSING"
    READY = "READY"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    UNPACKED = "UNPACKED"  # a ZIP or e-mail whose files became documents of their own
    INFECTED = "INFECTED"
    FAILED = "FAILED"


#: Statuses a version no longer leaves by itself.
FINAL_VERSION_STATUSES = frozenset(
    {VersionStatus.READY, VersionStatus.NEEDS_REVIEW, VersionStatus.UNPACKED, VersionStatus.INFECTED}
)


class DocumentStatus(StrEnum):
    ACTIVE = "ACTIVE"
    ARCHIVED = "ARCHIVED"


class TypeSource(StrEnum):
    RULES = "RULES"  # this module's classifier
    AI = "AI"  # the AI Platform Core classifier
    USER = "USER"  # chosen or confirmed by a person


class Stage(StrEnum):
    SCAN = "SCAN"
    UNPACK = "UNPACK"
    READ = "READ"
    CLASSIFY = "CLASSIFY"


class JobStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    DONE = "DONE"
    FAILED = "FAILED"


class FileKind(StrEnum):
    PDF = "PDF"
    XLSX = "XLSX"  # .xlsx / .xlsm
    XLS = "XLS"
    DOCX = "DOCX"
    DOC = "DOC"
    CSV = "CSV"
    RTF = "RTF"
    ZIP = "ZIP"
    EML = "EML"
    MSG = "MSG"
    IMAGE = "IMAGE"


#: Allowed extensions and the kind each must really be.
EXTENSIONS: dict[str, FileKind] = {
    ".pdf": FileKind.PDF,
    ".xlsx": FileKind.XLSX,
    ".xlsm": FileKind.XLSX,
    ".xls": FileKind.XLS,
    ".docx": FileKind.DOCX,
    ".doc": FileKind.DOC,
    ".csv": FileKind.CSV,
    ".rtf": FileKind.RTF,
    ".zip": FileKind.ZIP,
    ".eml": FileKind.EML,
    ".msg": FileKind.MSG,
    ".jpg": FileKind.IMAGE,
    ".jpeg": FileKind.IMAGE,
    ".png": FileKind.IMAGE,
    ".tif": FileKind.IMAGE,
    ".tiff": FileKind.IMAGE,
    ".bmp": FileKind.IMAGE,
    ".heic": FileKind.IMAGE,
    ".heif": FileKind.IMAGE,
}

CONTAINER_KINDS = frozenset({FileKind.ZIP, FileKind.EML, FileKind.MSG})

CONTENT_TYPES: dict[FileKind, str] = {
    FileKind.PDF: "application/pdf",
    FileKind.XLSX: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    FileKind.XLS: "application/vnd.ms-excel",
    FileKind.DOCX: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    FileKind.DOC: "application/msword",
    FileKind.CSV: "text/csv",
    FileKind.RTF: "application/rtf",
    FileKind.ZIP: "application/zip",
    FileKind.EML: "message/rfc822",
    FileKind.MSG: "application/vnd.ms-outlook",
}
IMAGE_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".bmp": "image/bmp",
    ".heic": "image/heic",
    ".heif": "image/heif",
}

MAX_FILES_PER_REQUEST = 20
MAX_NAME = 200
MAX_REASON = 500
MAX_ERROR = 300
SHA256 = re.compile(r"^[0-9a-f]{64}$")

# Archive limits (guide §3)
MAX_ARCHIVE_MEMBERS = 1000
MAX_ARCHIVE_UNPACKED = 1024 * 1024 * 1024
MAX_MEMBER_RATIO = 200
RATIO_CHECK_FROM = 1024 * 1024  # small members may compress very well legitimately
MAX_ARCHIVE_DEPTH = 1

# Reading limits
MAX_PAGES = 400
MAX_SHEET_ROWS = 20_000
MAX_SHEET_COLS = 80
MAX_TEXT_CHARS = 2_000_000
MIN_PAGE_TEXT = 25  # fewer characters on a page that has images → the page is scanned

#: Wait before attempt n+1 after a failure; the last entry is used once the list runs out.
RETRY_DELAYS = (
    timedelta(minutes=1),
    timedelta(minutes=5),
    timedelta(minutes=15),
    timedelta(hours=1),
    timedelta(hours=4),
)
MAX_ATTEMPTS = 6
LEASE = timedelta(minutes=15)
#: How long a pending Defender verdict is waited for, checked every minute.
SCAN_VERDICT_WAIT = timedelta(minutes=30)
SCAN_POLL = timedelta(minutes=1)


def retry_delay(attempts: int) -> timedelta:
    """Wait after the ``attempts``-th failed try (1-based)."""
    if attempts < 1:
        raise ValueError("attempts must be at least 1")
    return RETRY_DELAYS[min(attempts, len(RETRY_DELAYS)) - 1]


class FileRejected(Exception):
    """A file that cannot be accepted. ``code`` is stable for the API; ``message`` is for people."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_UNSAFE = re.compile(r'[\\/:*?"<>|]+')


def clean_name(name: str) -> str:
    """A display-safe file name: no path, no control characters, at most ``MAX_NAME`` characters,
    the extension kept. Never used as a storage key."""
    text = unicodedata.normalize("NFC", str(name or ""))
    text = text.replace("\\", "/").rsplit("/", 1)[-1]
    text = _CONTROL.sub("", text)
    text = _UNSAFE.sub("_", text).strip(" .")
    if not text:
        return "file"
    if len(text) > MAX_NAME:
        stem, dot, ext = text.rpartition(".")
        ext = ext if dot and len(ext) <= 10 else ""
        keep = MAX_NAME - (len(ext) + 1 if ext else 0)
        text = (stem if dot else text)[:keep].rstrip(" .") + (f".{ext}" if ext else "")
    return text


def extension_of(name: str) -> str:
    _, dot, ext = name.rpartition(".")
    return f".{ext.lower()}" if dot and ext else ""


def kind_for_name(name: str) -> FileKind:
    ext = extension_of(name)
    kind = EXTENSIONS.get(ext)
    if kind is None:
        allowed = ", ".join(sorted(EXTENSIONS))
        raise FileRejected(
            "file_type_not_allowed", f"Files of type '{ext or 'none'}' are not accepted ({allowed})."
        )
    return kind


def content_type_for(kind: FileKind, name: str) -> str:
    if kind is FileKind.IMAGE:
        return IMAGE_TYPES.get(extension_of(name), "application/octet-stream")
    return CONTENT_TYPES[kind]


@dataclass(frozen=True, slots=True)
class Sniffed:
    """What the first bytes say the file is."""

    container: str  # pdf | zip | ole | rtf | image | text | email | unknown
    detail: str = ""


_IMAGE_SIGNATURES = (
    (b"\xff\xd8\xff", "jpeg"),
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"II*\x00", "tiff"),
    (b"MM\x00*", "tiff"),
    (b"BM", "bmp"),
)
_HEIF_BRANDS = (b"heic", b"heix", b"hevc", b"heim", b"heis", b"mif1", b"msf1")
_EMAIL_HEADER = re.compile(
    rb"^(Received|Return-Path|From|To|Subject|Date|Message-ID|MIME-Version|Delivered-To|X-[\w-]+|"
    rb"Content-Type|Reply-To|Sender|DKIM-Signature|ARC-[\w-]+|Authentication-Results):",
    re.I | re.M,
)


def sniff(head: bytes) -> Sniffed:
    """Identify a file from its first bytes (at least 4 KB should be given)."""
    # Exact signatures first: a ZIP may hold an uncompressed PDF whose header is in its first KB.
    if head.startswith(b"PK\x03\x04") or head.startswith(b"PK\x05\x06"):
        return Sniffed("zip")
    if head.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return Sniffed("ole")
    if head.startswith(b"%PDF-") or head[:1024].find(b"%PDF-") >= 0:
        return Sniffed("pdf")  # some generators put a few bytes before the header
    if head.lstrip().startswith(b"{\\rtf"):
        return Sniffed("rtf")
    for signature, detail in _IMAGE_SIGNATURES:
        if head.startswith(signature):
            return Sniffed("image", detail)
    if len(head) >= 12 and head[4:8] == b"ftyp" and head[8:12] in _HEIF_BRANDS:
        return Sniffed("image", "heif")
    if b"\x00" in head[:4096]:
        return Sniffed("unknown")
    if len(_EMAIL_HEADER.findall(head[:8192])) >= 2:
        return Sniffed("email")
    return Sniffed("text")


#: Which sniffed containers each kind may be. Office Open XML parts are checked separately.
_EXPECTED: dict[FileKind, frozenset[str]] = {
    FileKind.PDF: frozenset({"pdf"}),
    FileKind.XLSX: frozenset({"zip"}),
    FileKind.DOCX: frozenset({"zip"}),
    FileKind.ZIP: frozenset({"zip"}),
    FileKind.XLS: frozenset({"ole", "text"}),  # old ERP reports are HTML or text saved as .xls
    FileKind.DOC: frozenset({"ole"}),
    FileKind.MSG: frozenset({"ole"}),
    FileKind.RTF: frozenset({"rtf"}),
    FileKind.CSV: frozenset({"text"}),
    FileKind.EML: frozenset({"email", "text"}),
    FileKind.IMAGE: frozenset({"image"}),
}
_IMAGE_EXTENSIONS = {"jpeg": {".jpg", ".jpeg"}, "png": {".png"}, "tiff": {".tif", ".tiff"}, "bmp": {".bmp"},
                     "heif": {".heic", ".heif"}}  # fmt: skip


def check_content(kind: FileKind, name: str, sniffed: Sniffed) -> None:
    """Refuse a file whose content is not what its extension says (e.g. an executable named .pdf)."""
    if sniffed.container not in _EXPECTED[kind]:
        raise FileRejected(
            "file_content_mismatch",
            f"'{name}' is not really a {extension_of(name)} file. Open it in its program and save it again.",
        )
    if kind is FileKind.IMAGE and extension_of(name) not in _IMAGE_EXTENSIONS.get(sniffed.detail, set()):
        raise FileRejected(
            "file_content_mismatch", f"'{name}' is a {sniffed.detail.upper()} image with another extension."
        )


def check_ooxml_parts(kind: FileKind, name: str, part_names: set[str]) -> None:
    """An .xlsx must contain a workbook, a .docx a Word document; a plain ZIP is neither."""
    if "[Content_Types].xml" not in part_names:
        if kind is FileKind.ZIP:
            return
        raise FileRejected("file_content_mismatch", f"'{name}' is a ZIP archive, not an Office file.")
    if kind is FileKind.ZIP:
        return  # an Office file renamed .zip is still readable as an archive; nothing to unpack usefully
    if "EncryptedPackage" in part_names:
        raise FileRejected(
            "file_encrypted", f"'{name}' has a password. Save a copy without it and upload that."
        )
    want = "xl/workbook.xml" if kind is FileKind.XLSX else "word/document.xml"
    if want not in part_names:
        what = "an Excel workbook" if kind is FileKind.XLSX else "a Word document"
        raise FileRejected("file_content_mismatch", f"'{name}' is not {what}.")


def check_ole_streams(kind: FileKind, name: str, stream_names: set[str]) -> None:
    """OLE2 files: the streams tell a workbook, a Word document and an Outlook message apart."""
    if "EncryptedPackage" in stream_names or "EncryptionInfo" in stream_names:
        raise FileRejected(
            "file_encrypted", f"'{name}' has a password. Save a copy without it and upload that."
        )
    expected = {
        FileKind.XLS: {"Workbook", "Book"},
        FileKind.DOC: {"WordDocument"},
        FileKind.MSG: {"__properties_version1.0"},
    }.get(kind, set())
    if not expected & stream_names:
        raise FileRejected("file_content_mismatch", f"'{name}' is not really a {extension_of(name)} file.")


def check_member_ratio(name: str, packed: int, unpacked: int) -> None:
    if unpacked >= RATIO_CHECK_FROM and packed > 0 and unpacked / packed > MAX_MEMBER_RATIO:
        raise FileRejected(
            "archive_bomb", f"'{name}' unpacks to far more than its packed size and was refused."
        )
