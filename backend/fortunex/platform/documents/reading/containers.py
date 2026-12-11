"""Unpack containers: ZIP archives, e-mails (.eml) and Outlook messages (.msg) (UNPACK stage).

Each member is written to a temporary file and handed to intake as a new file of the same batch.
Limits protect the worker (guide §3): member count, unpacked size, packed-to-unpacked ratio,
nesting depth and encrypted members. E-mail headers and body are kept as context only; they are
never treated as instructions.
"""

from __future__ import annotations

import email
import email.message
import email.policy
import html
import re
import tempfile
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from email.message import EmailMessage
from pathlib import Path

from fortunex.platform.documents.domain.rules import (
    MAX_ARCHIVE_DEPTH,
    MAX_ARCHIVE_MEMBERS,
    MAX_ARCHIVE_UNPACKED,
    FileKind,
    FileRejected,
    check_member_ratio,
    clean_name,
    extension_of,
)
from fortunex.platform.documents.reading.readers import UnreadableFile

CHUNK = 1024 * 1024
MAX_BODY = 20_000


@dataclass(slots=True)
class Member:
    """One file found in a container: either a temporary file to receive, or a refusal."""

    name: str
    path: Path | None = None
    size: int = 0
    rejected: FileRejected | None = None


@dataclass(slots=True)
class EmailInfo:
    sender: str = ""
    subject: str = ""
    message_id: str = ""
    sent: str = ""
    body: str = ""
    notes: list[str] = field(default_factory=list)


def _skip_member(name: str) -> bool:
    base = name.rsplit("/", 1)[-1]
    return not base or base.startswith((".", "~$")) or "__MACOSX/" in name or base.lower() == "thumbs.db"


def _copy_limited(src, dest: Path, limit: int) -> int:
    total = 0
    with open(dest, "wb") as out:
        while chunk := src.read(CHUNK):
            total += len(chunk)
            if total > limit:
                raise FileRejected(
                    "archive_member_too_large", "A file in the archive is larger than it claims."
                )
            out.write(chunk)
    return total


def unpack_zip(path: Path, workdir: Path, depth: int, max_file: int) -> Iterator[Member]:
    """Members of the ZIP at ``path``. ``depth`` is how many archives this one is inside."""
    try:
        archive = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise UnreadableFile("The ZIP archive is damaged and could not be opened.") from exc
    with archive:
        infos = [i for i in archive.infolist() if not i.is_dir() and not _skip_member(i.filename)]
        if len(infos) > MAX_ARCHIVE_MEMBERS:
            raise UnreadableFile(
                f"The archive has more than {MAX_ARCHIVE_MEMBERS} files. Split it into smaller ones."
            )
        unpacked = 0
        for n, info in enumerate(infos):
            name = clean_name(info.filename)
            try:
                if info.flag_bits & 0x1:
                    raise FileRejected(
                        "file_encrypted", f"'{name}' is protected by a password inside the archive."
                    )
                if extension_of(name) == ".zip" and depth + 1 > MAX_ARCHIVE_DEPTH:
                    raise FileRejected(
                        "archive_too_deep", f"'{name}' is an archive inside an archive inside an archive."
                    )
                if info.file_size > max_file:
                    raise FileRejected(
                        "file_too_large", f"'{name}' is larger than the {max_file // CHUNK} MB limit."
                    )
                check_member_ratio(name, info.compress_size, info.file_size)
                unpacked += info.file_size
                if unpacked > MAX_ARCHIVE_UNPACKED:
                    raise UnreadableFile("The archive unpacks to more than 1 GB. Split it into smaller ones.")
                dest = workdir / f"m{n:04d}"
                with archive.open(info) as src:
                    size = _copy_limited(src, dest, min(info.file_size, max_file))
                yield Member(name, dest, size)
            except FileRejected as rejected:
                yield Member(name, rejected=rejected)


def _strip_html(text: str) -> str:
    text = re.sub(r"(?is)<(script|style|head)\b.*?</\1>", " ", text)
    text = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>", "\n", text)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    return "\n".join(ln.strip() for ln in text.splitlines() if ln.strip())


def _attachment_bytes(part: EmailMessage) -> bytes:
    if part.get_content_type() == "message/rfc822":
        inner = part.get_payload(0) if part.is_multipart() else None
        return inner.as_bytes() if isinstance(inner, email.message.Message) else b""
    data = part.get_payload(decode=True)
    return data if isinstance(data, bytes) else b""


def unpack_eml(path: Path, workdir: Path, max_file: int) -> tuple[EmailInfo, list[Member]]:
    with open(path, "rb") as f:
        message = email.message_from_binary_file(f, policy=email.policy.default)
    if not isinstance(message, EmailMessage):
        raise UnreadableFile("The e-mail could not be read.")
    info = EmailInfo(
        sender=str(message.get("From", ""))[:254],
        subject=str(message.get("Subject", ""))[:300],
        message_id=str(message.get("Message-ID", "")).strip()[:300],
        sent=str(message.get("Date", ""))[:60],
    )
    body = message.get_body(preferencelist=("plain", "html"))
    if body is not None:
        content = body.get_content()
        info.body = (_strip_html(content) if body.get_content_type() == "text/html" else content)[:MAX_BODY]
    members: list[Member] = []
    for n, part in enumerate(message.iter_attachments()):
        name = clean_name(part.get_filename() or f"attachment-{n + 1}")
        if part.get_content_type() == "message/rfc822" and extension_of(name) != ".eml":
            name = f"{name}.eml"
        payload = _attachment_bytes(part)
        if not payload:
            info.notes.append(f"'{name}' is empty and was skipped.")
            continue
        if len(payload) > max_file:
            members.append(
                Member(name, rejected=FileRejected("file_too_large", f"'{name}' is larger than the limit."))
            )
            continue
        dest = workdir / f"a{n:04d}"
        dest.write_bytes(payload)
        members.append(Member(name, dest, len(payload)))
    return info, members


# --- Outlook .msg (MAPI properties in an OLE2 compound file) ---------------------------------------
def _msg_string(ole, prefix: str, prop: str) -> str:
    for suffix, encoding in (("001F", "utf-16-le"), ("001E", "cp1252")):
        stream = f"{prefix}__substg1.0_{prop}{suffix}"
        if ole.exists(stream):
            return ole.openstream(stream).read().decode(encoding, errors="replace").rstrip("\x00")
    return ""


def unpack_msg(path: Path, workdir: Path, max_file: int) -> tuple[EmailInfo, list[Member]]:
    import olefile

    if not olefile.isOleFile(str(path)):
        raise UnreadableFile("The Outlook message could not be read.")
    with olefile.OleFileIO(str(path)) as ole:
        info = EmailInfo(
            sender=(_msg_string(ole, "", "0C1F") or _msg_string(ole, "", "0065"))[:254],
            subject=_msg_string(ole, "", "0037")[:300],
            message_id=_msg_string(ole, "", "1035")[:300],
            body=_msg_string(ole, "", "1000")[:MAX_BODY],
        )
        if not info.body:
            html_stream = "__substg1.0_10130102"
            if ole.exists(html_stream):
                info.body = _strip_html(ole.openstream(html_stream).read().decode("utf-8", "replace"))[
                    :MAX_BODY
                ]
        storages = sorted(
            {
                e[0]
                for e in ole.listdir(streams=True, storages=True)
                if e and e[0].startswith("__attach_version1.0_#")
            }
        )
        members: list[Member] = []
        for n, storage in enumerate(storages):
            prefix = f"{storage}/"
            name = clean_name(
                _msg_string(ole, prefix, "3707") or _msg_string(ole, prefix, "3704") or f"attachment-{n + 1}"
            )
            data_stream = f"{prefix}__substg1.0_37010102"
            if not ole.exists(data_stream):
                info.notes.append(
                    f"'{name}' is an attached message or link and was not unpacked; forward it separately."
                )
                continue
            size = ole.get_size(data_stream)
            if size > max_file:
                members.append(
                    Member(
                        name, rejected=FileRejected("file_too_large", f"'{name}' is larger than the limit.")
                    )
                )
                continue
            if size == 0:
                info.notes.append(f"'{name}' is empty and was skipped.")
                continue
            dest = workdir / f"a{n:04d}"
            with ole.openstream(data_stream) as src:
                _copy_limited(src, dest, max_file)
            members.append(Member(name, dest, size))
    return info, members


def unpack(
    path: Path, kind: FileKind, depth: int, max_file: int
) -> tuple[EmailInfo | None, Iterator[Member], Path]:
    """Members of any container, written under a new temporary folder (returned; the caller removes it)."""
    workdir = Path(tempfile.mkdtemp(prefix="fx-unpack-"))
    if kind is FileKind.ZIP:
        return None, unpack_zip(path, workdir, depth, max_file), workdir
    if kind is FileKind.EML:
        info, members = unpack_eml(path, workdir, max_file)
    elif kind is FileKind.MSG:
        info, members = unpack_msg(path, workdir, max_file)
    else:
        raise ValueError(f"{kind} is not a container")
    return info, iter(members), workdir
