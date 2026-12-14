"""Public metadata and internal payloads for uploaded task inputs."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

AttachmentType = Literal["image", "spreadsheet", "csv"]


class AttachmentView(BaseModel):
    """Safe attachment metadata. Raw and extracted content never crosses this API."""

    id: uuid.UUID
    filename: str
    content_type: str
    attachment_type: AttachmentType
    size_bytes: int = Field(ge=0)
    sha256: str = Field(min_length=64, max_length=64)
    metadata: dict[str, object] = Field(default_factory=dict)
    created_at: datetime


@dataclass(frozen=True, slots=True)
class TaskAttachmentPayload:
    """Trusted in-process task input loaded only after ownership validation."""

    id: uuid.UUID
    filename: str
    content_type: str
    attachment_type: AttachmentType
    size_bytes: int
    sha256: str
    metadata: dict[str, object]
    extracted_text: str | None = None
    image_bytes: bytes | None = None
