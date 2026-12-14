"""Private, durable input attachments for operator tasks."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, File, HTTPException, Query, Response, UploadFile, status

from app.api.dependencies import AbuseGuardDep, OperatorDep, SessionDep, SettingsDep
from app.schemas.attachments import AttachmentView
from app.services.attachments import (
    AttachmentError,
    AttachmentInUseError,
    AttachmentNotFoundError,
    AttachmentTooLargeError,
    UnsupportedAttachmentError,
    create_uploaded_attachment,
    delete_uploaded_attachment,
    get_owned_attachment,
    list_uploaded_attachments,
)

router = APIRouter(prefix="/attachments", tags=["attachments"])


@router.post("", response_model=AttachmentView, status_code=status.HTTP_201_CREATED)
async def upload_attachment(
    file: Annotated[UploadFile, File(description="PNG, JPEG, WebP, CSV, or XLSX input")],
    session: SessionDep,
    operator: OperatorDep,
    settings: SettingsDep,
    _limits: AbuseGuardDep,
) -> AttachmentView:
    try:
        return await create_uploaded_attachment(
            session,
            file,
            owner_id=operator.id,
            max_bytes=settings.attachment_max_file_bytes,
            extract_max_chars=settings.attachment_extract_max_chars,
        )
    except AttachmentError as exc:
        raise _http_error(exc) from None
    finally:
        await file.close()


@router.get("", response_model=list[AttachmentView])
async def list_attachments(
    session: SessionDep,
    operator: OperatorDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[AttachmentView]:
    return await list_uploaded_attachments(session, operator.id, limit=limit)


@router.get("/{attachment_id}", response_model=AttachmentView)
async def get_attachment(
    attachment_id: uuid.UUID, session: SessionDep, operator: OperatorDep
) -> AttachmentView:
    try:
        view, _ = await get_owned_attachment(session, attachment_id, operator.id)
        return view
    except AttachmentError as exc:
        raise _http_error(exc) from None


@router.delete("/{attachment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_attachment(
    attachment_id: uuid.UUID,
    session: SessionDep,
    operator: OperatorDep,
    _limits: AbuseGuardDep,
) -> Response:
    try:
        await delete_uploaded_attachment(session, attachment_id, operator.id)
    except AttachmentError as exc:
        raise _http_error(exc) from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _http_error(exc: AttachmentError) -> HTTPException:
    if isinstance(exc, AttachmentTooLargeError):
        code = status.HTTP_413_CONTENT_TOO_LARGE
    elif isinstance(exc, UnsupportedAttachmentError):
        code = status.HTTP_415_UNSUPPORTED_MEDIA_TYPE
    elif isinstance(exc, AttachmentNotFoundError):
        code = status.HTTP_404_NOT_FOUND
    elif isinstance(exc, AttachmentInUseError):
        code = status.HTTP_409_CONFLICT
    else:
        code = status.HTTP_400_BAD_REQUEST
    return HTTPException(status_code=code, detail=str(exc))
