"""Local filesystem storage for uploaded videos and generated video frames."""
import shutil
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException, UploadFile, status

from app.config import Settings

SUPPORTED_VIDEO_TYPES = {
    "video/mp4": ".mp4",
    "video/mpeg": ".mpeg",
    "video/quicktime": ".mov",
    "video/x-msvideo": ".avi",
    "video/x-flv": ".flv",
    "video/mpg": ".mpg",
    "video/webm": ".webm",
    "video/x-ms-wmv": ".wmv",
    "video/3gpp": ".3gp",
}


def require_video_tools() -> None:
    """Fail clearly when FFmpeg is not installed on the API machine."""
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise RuntimeError(
            "FFmpeg and FFprobe must be installed to extract timestamped video frames."
        )


def _video_extension(upload: UploadFile) -> str:
    content_type = (upload.content_type or "").lower()
    extension = Path(upload.filename or "").suffix.lower()
    expected_extension = SUPPORTED_VIDEO_TYPES.get(content_type)
    if expected_extension is None:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Unsupported video type. Use MP4, MOV, WebM, MPEG, AVI, FLV, WMV, or 3GP.",
        )
    # A browser sometimes reports a generic filename extension. MIME type is the source of truth.
    return extension if extension and len(extension) <= 8 else expected_extension


async def save_video_upload(upload: UploadFile, settings: Settings) -> tuple[str, str, int]:
    """Validate and stream an upload to disk without loading it all into memory."""
    if not upload.filename:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="A video file is required.")

    extension = _video_extension(upload)
    storage_filename = f"{uuid4()}{extension}"
    destination = settings.videos_dir / storage_filename
    settings.ensure_data_directories()
    size_bytes = 0

    try:
        with destination.open("xb") as output:
            while chunk := await upload.read(1024 * 1024):
                size_bytes += len(chunk)
                if size_bytes > settings.max_video_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail=(
                            f"Video exceeds the {settings.max_video_bytes // (1024 * 1024)} MB upload limit."
                        ),
                    )
                output.write(chunk)
    except HTTPException:
        destination.unlink(missing_ok=True)
        raise
    except OSError as exc:
        destination.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_507_INSUFFICIENT_STORAGE,
            detail="The video could not be stored. Please retry later.",
        ) from exc

    if size_bytes == 0:
        destination.unlink(missing_ok=True)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="The video is empty.")

    return storage_filename, upload.content_type or "video/mp4", size_bytes


def video_path(settings: Settings, storage_filename: str) -> Path:
    """Return a controlled path for a database-backed storage filename."""
    return settings.videos_dir / Path(storage_filename).name


def frame_path(settings: Settings, video_id: str, position: int) -> tuple[Path, str]:
    """Create a safe frame destination and its public static-file relative path."""
    folder = settings.frames_dir / video_id
    folder.mkdir(parents=True, exist_ok=True)
    filename = f"{position:03d}.jpg"
    return folder / filename, f"{video_id}/{filename}"
