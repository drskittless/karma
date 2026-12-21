"""Validated upload reading."""

from fastapi import HTTPException, UploadFile

from karma_web.config import Settings


async def read_upload(f: UploadFile, kinds: tuple[str, ...], settings: Settings) -> bytes:
    data = await f.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"file larger than {settings.max_upload_mb} MB")
    if not data:
        raise HTTPException(422, "empty file")
    if "pdf" in kinds and data[:5] == b"%PDF-":
        return data
    if "image" in kinds and (data[:8] == b"\x89PNG\r\n\x1a\n" or data[:3] == b"\xff\xd8\xff"
                             or data[:4] in (b"II*\x00", b"MM\x00*")):
        return data
    raise HTTPException(415, f"expected {' or '.join(kinds)}")
