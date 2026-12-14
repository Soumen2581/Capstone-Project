"""Validate, sanitize, persist, and load private task input attachments."""

from __future__ import annotations

import asyncio
import csv
import hashlib
import io
import unicodedata
import uuid
import warnings
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from fastapi import UploadFile
from openpyxl import load_workbook  # type: ignore[import-untyped]
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import ArtifactKind
from app.models.network import ArtifactBlobRecord, ArtifactRecord, TaskAttachmentRecord
from app.models.workflow import TaskRecord
from app.schemas.attachments import AttachmentType, AttachmentView, TaskAttachmentPayload

DEFAULT_MAX_FILES_PER_TASK = 5
DEFAULT_MAX_TOTAL_BYTES = 25 * 1024 * 1024
DEFAULT_MAX_UNBOUND_FILES = 10
DEFAULT_MAX_UNBOUND_BYTES = 50 * 1024 * 1024
_READ_CHUNK_BYTES = 1024 * 1024
_MAX_IMAGE_PIXELS = 25_000_000
_MAX_ARCHIVE_MEMBERS = 5_000
_MAX_ARCHIVE_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
_MAX_ARCHIVE_RATIO = 200
_MAX_SHEET_ROWS = 1_000
_MAX_SHEET_COLUMNS = 100
_PROMPT_BOUNDARY_MARKERS = (
    "BEGIN_UNTRUSTED_ATTACHMENT",
    "END_UNTRUSTED_ATTACHMENT",
)


class AttachmentError(ValueError):
    """Base class for safe, user-facing attachment failures."""


class AttachmentTooLargeError(AttachmentError):
    pass


class UnsupportedAttachmentError(AttachmentError):
    pass


class AttachmentNotFoundError(AttachmentError):
    pass


class AttachmentInUseError(AttachmentError):
    pass


@dataclass(frozen=True, slots=True)
class PreparedAttachment:
    filename: str
    content_type: str
    attachment_type: AttachmentType
    extension: str
    data: bytes
    extracted_text: str | None
    metadata: dict[str, object]


async def create_uploaded_attachment(
    session: AsyncSession,
    upload: UploadFile,
    *,
    owner_id: str,
    max_bytes: int,
    extract_max_chars: int,
) -> AttachmentView:
    """Read a bounded upload, sanitize it, and persist bytes separately from metadata."""
    filename = sanitize_filename(upload.filename)
    data = await _read_bounded(upload, max_bytes=max_bytes)
    prepared = await asyncio.to_thread(
        prepare_attachment,
        filename,
        upload.content_type,
        data,
        extract_max_chars,
        max_bytes,
    )
    await _enforce_unbound_upload_quota(session, owner_id, len(prepared.data))
    digest = hashlib.sha256(prepared.data).hexdigest()
    record = ArtifactRecord(
        kind=ArtifactKind.FILE,
        created_by=owner_id,
        owner_id=owner_id,
        workflow_id=None,
        uri="attachment://pending",
        content_type=prepared.content_type,
        title=prepared.filename,
        extra={
            "source": "upload",
            "filename": prepared.filename,
            "attachment_type": prepared.attachment_type,
            "extension": prepared.extension,
            "metadata": prepared.metadata,
        },
        size_bytes=len(prepared.data),
    )
    session.add(record)
    await session.flush()
    record.uri = f"attachment://{record.id}"
    blob = ArtifactBlobRecord(
        artifact_id=record.id,
        data=prepared.data,
        sha256=digest,
        extracted_text=prepared.extracted_text,
    )
    session.add(blob)
    await session.flush()
    return attachment_view(record, blob)


async def _enforce_unbound_upload_quota(
    session: AsyncSession, owner_id: str, incoming_bytes: int
) -> None:
    """Bound retry/orphan storage without limiting files already attached to tasks."""
    # Serialise uploads for one owner so parallel requests cannot all pass the same
    # aggregate check and then exceed the quota. PostgreSQL advisory locks are scoped
    # to the current transaction and do not block uploads by other owners.
    lock_key = int.from_bytes(hashlib.sha256(owner_id.encode()).digest()[:8], "big") & (
        (1 << 63) - 1
    )
    await session.execute(select(func.pg_advisory_xact_lock(lock_key)))
    statement = (
        select(
            func.count(ArtifactRecord.id),
            func.coalesce(func.sum(ArtifactRecord.size_bytes), 0),
        )
        # Only real uploads have a blob row. The legacy artifact API accepts caller-
        # supplied URIs, so counting metadata-only rows would let someone reserve the
        # private attachment namespace and exhaust another owner's quota.
        .join(
            ArtifactBlobRecord,
            ArtifactBlobRecord.artifact_id == ArtifactRecord.id,
        )
        .outerjoin(
            TaskAttachmentRecord,
            TaskAttachmentRecord.artifact_id == ArtifactRecord.id,
        )
        .where(
            ArtifactRecord.owner_id == owner_id,
            ArtifactRecord.uri.like("attachment://%"),
            TaskAttachmentRecord.artifact_id.is_(None),
        )
    )
    count, total_bytes = (await session.execute(statement)).one()
    if int(count or 0) >= DEFAULT_MAX_UNBOUND_FILES:
        raise AttachmentTooLargeError(
            "too many unassigned uploads; use or delete an existing file before uploading another"
        )
    if int(total_bytes or 0) + incoming_bytes > DEFAULT_MAX_UNBOUND_BYTES:
        raise AttachmentTooLargeError(
            "unassigned uploads exceed 50 MiB; use or delete an existing file before retrying"
        )


async def list_uploaded_attachments(
    session: AsyncSession, owner_id: str, *, limit: int = 50
) -> list[AttachmentView]:
    statement = (
        select(ArtifactRecord, ArtifactBlobRecord)
        .join(ArtifactBlobRecord, ArtifactBlobRecord.artifact_id == ArtifactRecord.id)
        .where(
            ArtifactRecord.owner_id == owner_id,
            ArtifactRecord.uri.like("attachment://%"),
        )
        .order_by(ArtifactRecord.created_at.desc())
        .limit(max(1, min(limit, 100)))
    )
    rows = (await session.execute(statement)).all()
    return [attachment_view(record, blob) for record, blob in rows]


async def get_owned_attachment(
    session: AsyncSession,
    attachment_id: uuid.UUID,
    owner_id: str,
    *,
    full: bool = False,
) -> tuple[AttachmentView, TaskAttachmentPayload]:
    statement = (
        select(ArtifactRecord, ArtifactBlobRecord)
        .join(ArtifactBlobRecord, ArtifactBlobRecord.artifact_id == ArtifactRecord.id)
        .where(
            ArtifactRecord.id == attachment_id,
            ArtifactRecord.owner_id == owner_id,
            ArtifactRecord.uri.like("attachment://%"),
        )
    )
    row = (await session.execute(statement)).one_or_none()
    if row is None:
        raise AttachmentNotFoundError("attachment not found")
    record, blob = row
    view = attachment_view(record, blob)
    return view, _payload(record, blob, full=full)


async def delete_uploaded_attachment(
    session: AsyncSession, attachment_id: uuid.UUID, owner_id: str
) -> None:
    view, _ = await get_owned_attachment(session, attachment_id, owner_id)
    binding = await session.scalar(
        select(TaskAttachmentRecord.artifact_id).where(TaskAttachmentRecord.artifact_id == view.id)
    )
    if binding is not None:
        raise AttachmentInUseError("attachment is already used by a task")
    record = await session.get(ArtifactRecord, attachment_id)
    if record is None:  # pragma: no cover - guarded by owned lookup
        raise AttachmentNotFoundError("attachment not found")
    await session.delete(record)
    await session.flush()


async def validate_and_bind_task_attachments(
    session: AsyncSession,
    task_id: uuid.UUID,
    attachment_ids: list[uuid.UUID] | tuple[uuid.UUID, ...],
    owner_id: str,
    *,
    max_files: int = DEFAULT_MAX_FILES_PER_TASK,
    max_total_bytes: int = DEFAULT_MAX_TOTAL_BYTES,
) -> tuple[AttachmentView, ...]:
    """Validate ownership and bind an ordered set of inputs to a durable task."""
    ordered_ids = tuple(dict.fromkeys(attachment_ids))
    if not ordered_ids:
        return ()
    if len(ordered_ids) != len(attachment_ids):
        raise AttachmentError("attachment ids must be unique")
    if len(ordered_ids) > max_files:
        raise AttachmentError(f"a task can include at most {max_files} attachments")

    task = await session.get(TaskRecord, task_id)
    if task is None or task.owner_id != owner_id:
        raise AttachmentNotFoundError("task not found")

    statement = (
        select(ArtifactRecord, ArtifactBlobRecord)
        .join(ArtifactBlobRecord, ArtifactBlobRecord.artifact_id == ArtifactRecord.id)
        .where(
            ArtifactRecord.id.in_(ordered_ids),
            ArtifactRecord.owner_id == owner_id,
            ArtifactRecord.uri.like("attachment://%"),
        )
    )
    rows = (await session.execute(statement)).all()
    by_id = {record.id: (record, blob) for record, blob in rows}
    if any(attachment_id not in by_id for attachment_id in ordered_ids):
        # Deliberately hide whether the id exists for another operator.
        raise AttachmentNotFoundError("attachment not found")
    total_bytes = sum(by_id[attachment_id][0].size_bytes for attachment_id in ordered_ids)
    if total_bytes > max_total_bytes:
        limit_mib = max_total_bytes / (1024 * 1024)
        raise AttachmentTooLargeError(f"attachments exceed the {limit_mib:g} MiB task limit")

    await session.execute(
        delete(TaskAttachmentRecord).where(TaskAttachmentRecord.task_id == task_id)
    )
    for position, attachment_id in enumerate(ordered_ids):
        session.add(
            TaskAttachmentRecord(
                task_id=task_id,
                artifact_id=attachment_id,
                position=position,
            )
        )
    await session.flush()
    return tuple(attachment_view(*by_id[attachment_id]) for attachment_id in ordered_ids)


async def load_task_attachments(
    session: AsyncSession, task_id: uuid.UUID, *, full: bool = True
) -> tuple[TaskAttachmentPayload, ...]:
    """Load ordered task inputs; only image bytes are exposed to the model layer."""
    statement = (
        select(ArtifactRecord, ArtifactBlobRecord)
        .join(TaskAttachmentRecord, TaskAttachmentRecord.artifact_id == ArtifactRecord.id)
        .join(ArtifactBlobRecord, ArtifactBlobRecord.artifact_id == ArtifactRecord.id)
        .where(TaskAttachmentRecord.task_id == task_id)
        .order_by(TaskAttachmentRecord.position.asc())
    )
    rows = (await session.execute(statement)).all()
    return tuple(_payload(record, blob, full=full) for record, blob in rows)


def attachment_view(record: ArtifactRecord, blob: ArtifactBlobRecord) -> AttachmentView:
    extra = dict(record.extra or {})
    metadata = extra.get("metadata")
    return AttachmentView(
        id=record.id,
        filename=str(extra.get("filename") or record.title),
        content_type=record.content_type or "application/octet-stream",
        attachment_type=_attachment_type(extra.get("attachment_type")),
        size_bytes=record.size_bytes,
        sha256=blob.sha256,
        metadata=dict(metadata) if isinstance(metadata, dict) else {},
        created_at=record.created_at,
    )


def sanitize_filename(filename: str | None) -> str:
    normalised = unicodedata.normalize("NFKC", filename or "upload")
    leaf = _safe_label(Path(normalised.replace("\\", "/")).name, max_length=120)
    if not leaf or leaf in {".", ".."}:
        leaf = "upload"
    stem, suffix = Path(leaf).stem[:100].strip(), Path(leaf).suffix[:12].lower()
    return f"{stem or 'upload'}{suffix}"[:120]


def _safe_label(value: str, *, max_length: int) -> str:
    """Collapse controls and bidi formatting so labels stay one honest visual line."""
    normalised = unicodedata.normalize("NFKC", value)
    pieces: list[str] = []
    for character in normalised:
        # Convert line breaks and other whitespace to a separator before filtering
        # control characters. Otherwise ``"north\nsouth"`` becomes the misleading
        # single token ``"northsouth"``.
        if character.isspace():
            pieces.append(" ")
        elif unicodedata.category(character) not in {"Cc", "Cf", "Cs"}:
            pieces.append(character)
    visible = "".join(pieces)
    for marker in _PROMPT_BOUNDARY_MARKERS:
        visible = visible.replace(marker, marker.replace("_", "-"))
    return " ".join(visible.split()).strip(" .")[:max_length]


def prepare_attachment(
    filename: str,
    declared_content_type: str | None,
    data: bytes,
    extract_max_chars: int,
    max_bytes: int,
) -> PreparedAttachment:
    if not data:
        raise AttachmentError("file is empty")
    if len(data) > max_bytes:
        raise AttachmentTooLargeError("file exceeds the 10 MiB upload limit")

    suffix = Path(filename).suffix.lower()
    if (
        data.startswith(b"\x89PNG\r\n\x1a\n")
        or data.startswith(b"\xff\xd8\xff")
        or (len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP")
    ):
        prepared = _prepare_image(filename, data)
    elif data.startswith(b"PK\x03\x04"):
        prepared = _prepare_xlsx(filename, data, extract_max_chars)
    elif suffix == ".csv":
        prepared = _prepare_csv(filename, data, extract_max_chars)
    else:
        raise UnsupportedAttachmentError("supported files are PNG, JPEG, WebP, CSV, and XLSX")

    _validate_declared_type(declared_content_type, prepared.content_type)
    if len(prepared.data) > max_bytes:
        raise AttachmentTooLargeError("sanitized file exceeds the 10 MiB upload limit")
    return prepared


async def _read_bounded(upload: UploadFile, *, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    size = 0
    while chunk := await upload.read(_READ_CHUNK_BYTES):
        size += len(chunk)
        if size > max_bytes:
            raise AttachmentTooLargeError("file exceeds the 10 MiB upload limit")
        chunks.append(chunk)
    return b"".join(chunks)


def _prepare_image(filename: str, data: bytes) -> PreparedAttachment:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as source:
                source_format = str(source.format or "").upper()
                if source_format not in {"PNG", "JPEG", "WEBP"}:
                    raise UnsupportedAttachmentError("supported images are PNG, JPEG, and WebP")
                width, height = source.size
                if width <= 0 or height <= 0 or width * height > _MAX_IMAGE_PIXELS:
                    raise AttachmentError("image dimensions are not supported")
                # Inspect cheap header metadata before decoding. Pillow's built-in bomb
                # threshold is intentionally broader than this service's 25 MP cap.
                source.load()
                image = ImageOps.exif_transpose(source)
                expected_suffixes = {
                    "PNG": {".png"},
                    "JPEG": {".jpg", ".jpeg"},
                    "WEBP": {".webp"},
                }[source_format]
                if Path(filename).suffix.lower() not in expected_suffixes:
                    raise UnsupportedAttachmentError("filename extension does not match image data")
                output = io.BytesIO()
                if source_format == "JPEG":
                    image.convert("RGB").save(output, format="JPEG", quality=92, optimize=True)
                    content_type, extension = "image/jpeg", "jpg"
                elif source_format == "WEBP":
                    mode = "RGBA" if "A" in image.getbands() else "RGB"
                    image.convert(mode).save(output, format="WEBP", lossless=True, method=4)
                    content_type, extension = "image/webp", "webp"
                else:
                    mode = "RGBA" if "A" in image.getbands() else "RGB"
                    image.convert(mode).save(output, format="PNG", optimize=True)
                    content_type, extension = "image/png", "png"
    except (
        UnidentifiedImageError,
        OSError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as exc:
        raise AttachmentError("image is invalid or unsafe") from exc

    return PreparedAttachment(
        filename=filename,
        content_type=content_type,
        attachment_type="image",
        extension=extension,
        data=output.getvalue(),
        extracted_text=None,
        metadata={"width": width, "height": height},
    )


def _prepare_xlsx(filename: str, data: bytes, max_chars: int) -> PreparedAttachment:
    if Path(filename).suffix.lower() != ".xlsx":
        raise UnsupportedAttachmentError("filename extension does not match spreadsheet data")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > _MAX_ARCHIVE_MEMBERS:
                raise AttachmentError("spreadsheet archive has too many entries")
            total_uncompressed = 0
            names: set[str] = set()
            for entry in entries:
                path = PurePosixPath(entry.filename)
                if path.is_absolute() or ".." in path.parts or entry.flag_bits & 0x1:
                    raise AttachmentError("spreadsheet archive is unsafe")
                total_uncompressed += entry.file_size
                if total_uncompressed > _MAX_ARCHIVE_UNCOMPRESSED_BYTES:
                    raise AttachmentError("spreadsheet expands beyond the safe limit")
                compressed = max(1, entry.compress_size)
                if (
                    entry.file_size > 1_000_000
                    and entry.file_size / compressed > _MAX_ARCHIVE_RATIO
                ):
                    raise AttachmentError("spreadsheet compression ratio is unsafe")
                names.add(entry.filename)
            if not {"[Content_Types].xml", "xl/workbook.xml"} <= names:
                raise UnsupportedAttachmentError("file is not a valid XLSX workbook")
            if any(name.startswith("xl/externalLinks/") for name in names):
                raise AttachmentError("workbooks with external links are not supported")
            if any(name.lower().endswith("vbaproject.bin") for name in names):
                raise AttachmentError("macro-enabled workbooks are not supported")
    except zipfile.BadZipFile as exc:
        raise AttachmentError("spreadsheet is not a valid XLSX archive") from exc

    try:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True, keep_links=False)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        raise AttachmentError("spreadsheet could not be read") from exc

    sheet_names: list[str] = []
    lines = [f"# Spreadsheet: {filename}"]
    sampled_rows = 0
    truncated = False
    try:
        for sheet in workbook.worksheets:
            sheet_name = _safe_label(sheet.title, max_length=120) or "Sheet"
            sheet_names.append(sheet_name)
            lines.append(f"## Sheet: {sheet_name}")
            for row_index, row in enumerate(
                sheet.iter_rows(max_row=_MAX_SHEET_ROWS, max_col=_MAX_SHEET_COLUMNS), start=1
            ):
                values = [_cell_text(cell.value) for cell in row]
                while values and not values[-1]:
                    values.pop()
                if not values:
                    continue
                sampled_rows += 1
                lines.append(f"{row_index}: " + " | ".join(values))
                if _rendered_length(lines) >= max_chars:
                    truncated = True
                    break
            if truncated:
                break
    finally:
        workbook.close()

    extracted = _bounded_text(lines, max_chars=max_chars, truncated=truncated)
    return PreparedAttachment(
        filename=filename,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        attachment_type="spreadsheet",
        extension="xlsx",
        data=data,
        extracted_text=extracted,
        metadata={
            "sheet_names": sheet_names,
            "sampled_rows": sampled_rows,
            "truncated": truncated,
        },
    )


def _prepare_csv(filename: str, data: bytes, max_chars: int) -> PreparedAttachment:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise AttachmentError("CSV must be UTF-8 encoded") from exc
    if "\x00" in text:
        raise AttachmentError("CSV contains invalid null bytes")
    try:
        reader = csv.reader(io.StringIO(text, newline=""))
        lines = [f"# CSV: {filename}"]
        sampled_rows = 0
        truncated = False
        max_columns = 0
        for row_index, row in enumerate(reader, start=1):
            if row_index > _MAX_SHEET_ROWS:
                truncated = True
                break
            values = [_cell_text(value) for value in row[:_MAX_SHEET_COLUMNS]]
            max_columns = max(max_columns, len(values))
            sampled_rows += 1
            lines.append(f"{row_index}: " + " | ".join(values))
            if len(row) > _MAX_SHEET_COLUMNS or _rendered_length(lines) >= max_chars:
                truncated = True
                break
    except csv.Error as exc:
        raise AttachmentError("CSV could not be parsed") from exc
    if sampled_rows == 0:
        raise AttachmentError("CSV is empty")
    normalised = text.encode("utf-8")
    return PreparedAttachment(
        filename=filename,
        content_type="text/csv",
        attachment_type="csv",
        extension="csv",
        data=normalised,
        extracted_text=_bounded_text(lines, max_chars=max_chars, truncated=truncated),
        metadata={
            "sampled_rows": sampled_rows,
            "columns": max_columns,
            "truncated": truncated,
        },
    )


def _payload(
    record: ArtifactRecord, blob: ArtifactBlobRecord, *, full: bool
) -> TaskAttachmentPayload:
    view = attachment_view(record, blob)
    return TaskAttachmentPayload(
        id=view.id,
        filename=view.filename,
        content_type=view.content_type,
        attachment_type=view.attachment_type,
        size_bytes=view.size_bytes,
        sha256=view.sha256,
        metadata=view.metadata,
        extracted_text=blob.extracted_text,
        image_bytes=blob.data if full and view.attachment_type == "image" else None,
    )


def _attachment_type(value: object) -> AttachmentType:
    if value in {"image", "spreadsheet", "csv"}:
        return value
    raise AttachmentError("attachment metadata is invalid")


def _validate_declared_type(declared: str | None, actual: str) -> None:
    if not declared or declared == "application/octet-stream":
        return
    aliases = {
        "image/jpeg": {"image/jpeg", "image/jpg"},
        "image/png": {"image/png"},
        "image/webp": {"image/webp"},
        "text/csv": {"text/csv", "application/csv", "text/plain"},
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "application/zip",
        },
    }
    if declared.lower() not in aliases[actual]:
        raise UnsupportedAttachmentError("declared file type does not match file contents")


def _cell_text(value: Any) -> str:
    if value is None:
        return ""
    return _safe_label(str(value), max_length=2_000)


def _rendered_length(lines: list[str]) -> int:
    return sum(len(line) + 1 for line in lines)


def _bounded_text(lines: list[str], *, max_chars: int, truncated: bool) -> str:
    marker = "\n... [file sample truncated]"
    text = "\n".join(lines)
    if truncated or len(text) > max_chars:
        keep = max(0, max_chars - len(marker))
        return text[:keep].rstrip() + marker
    return text
