"""Background pipeline that turns one uploaded video into saved visual notes."""
import json
import shutil
import subprocess
import time
from pathlib import Path

from google import genai
from google.genai import errors, types
from pydantic import ValidationError

from app import database
from app.config import Settings
from app.schemas import VideoAnalysis
from app.storage import frame_path, require_video_tools, video_path


VIDEO_NOTES_SYSTEM_INSTRUCTION = (
    "You are FrameNote's visual-note assistant. Analyse the uploaded video and identify "
    "the most valuable concepts, instructions, or steps. Notes must be clear, accurate, "
    "and useful to somebody reviewing the video later. Select timestamps where the visual "
    "frame supports the corresponding note."
)


class ProcessingError(Exception):
    """A predictable job failure that can safely be shown in the API status response."""


def _duration_seconds(path: Path) -> float:
    """Read duration with FFprobe so model timestamps can be validated and clamped."""
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    try:
        duration = float(result.stdout.strip())
    except ValueError as exc:
        raise ProcessingError("The uploaded video has no readable duration.") from exc
    if duration <= 0:
        raise ProcessingError("The uploaded video has no readable duration.")
    return duration


def _extract_frame(*, source: Path, destination: Path, timestamp_seconds: float) -> None:
    """Extract a JPEG frame using FFmpeg without re-encoding the full video."""
    try:
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-ss",
                f"{timestamp_seconds:.3f}",
                "-i",
                str(source),
                "-frames:v",
                "1",
                "-q:v",
                "2",
                str(destination),
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=90,
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        destination.unlink(missing_ok=True)
        raise ProcessingError("A supporting image could not be extracted from the video.") from exc


def _wait_for_gemini_file(client: genai.Client, uploaded_file: object, wait_seconds: int) -> object:
    """Poll a Gemini File API upload until it is usable by the model."""
    deadline = time.monotonic() + wait_seconds
    file_info = uploaded_file
    while True:
        state = getattr(file_info, "state", None)
        state_name = getattr(state, "name", str(state or "")).upper()
        if state_name == "ACTIVE":
            return file_info
        if state_name == "FAILED":
            raise ProcessingError("Gemini could not prepare this video for analysis.")
        if time.monotonic() >= deadline:
            raise ProcessingError("Gemini took too long to prepare this video. Please retry.")
        time.sleep(5)
        file_info = client.files.get(name=getattr(file_info, "name"))


def _analyse_video(
    *, source: Path, content_type: str, duration_seconds: float, settings: Settings
) -> VideoAnalysis:
    """Upload the stored video to Gemini and request schema-constrained visual notes."""
    client = genai.Client(api_key=settings.gemini_api_key)
    uploaded_file = None
    try:
        uploaded_file = client.files.upload(
            file=str(source),
            config=types.UploadFileConfig(mime_type=content_type, display_name=source.name),
        )
        uploaded_file = _wait_for_gemini_file(
            client, uploaded_file, settings.gemini_file_wait_seconds
        )
        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=[
                uploaded_file,
                (
                    "Create a concise video summary and 3 to 12 ordered visual notes. "
                    f"The video duration is {duration_seconds:.2f} seconds. "
                    "For each note, return an accurate timestamp in seconds within that duration. "
                    "Use the timestamp for a frame that illustrates the note, not merely a spoken mention."
                ),
            ],
            config=types.GenerateContentConfig(
                system_instruction=VIDEO_NOTES_SYSTEM_INSTRUCTION,
                response_mime_type="application/json",
                response_schema=VideoAnalysis,
                temperature=0.2,
            ),
        )
        payload = response.parsed if response.parsed is not None else json.loads(response.text)
        return VideoAnalysis.model_validate(payload)
    except errors.APIError as exc:
        if getattr(exc, "code", None) == 429:
            raise ProcessingError("Gemini is rate-limiting this video. Please retry shortly.") from exc
        raise ProcessingError("Gemini could not analyse this video. Please retry.") from exc
    except (ValidationError, TypeError, json.JSONDecodeError) as exc:
        raise ProcessingError("Gemini returned an invalid visual-notes response.") from exc
    finally:
        # File API uploads are temporary, but explicit deletion prevents unused data from lingering.
        if uploaded_file is not None and getattr(uploaded_file, "name", None):
            try:
                client.files.delete(name=uploaded_file.name)
            except Exception:  # Cleanup failure must not invalidate successful notes.
                pass


def _message_for_failure(exc: Exception) -> str:
    if isinstance(exc, ProcessingError):
        return str(exc)
    if isinstance(exc, RuntimeError):
        return str(exc)
    if isinstance(exc, (subprocess.CalledProcessError, subprocess.TimeoutExpired)):
        return "The video could not be read. Try uploading a different video file."
    return "Video processing failed unexpectedly. Please retry the upload."


def process_uploaded_video(video_id: str, settings: Settings) -> None:
    """Run the complete job after the upload endpoint returns HTTP 202.

    FastAPI runs this synchronous function in a background worker thread. For production,
    dispatch this same function through Celery, RQ, or a cloud queue instead.
    """
    video = database.get_video(settings, video_id)
    if not video:
        return

    database.update_video(settings, video_id, status="processing", progress=5, error_message=None)
    source = video_path(settings, video["storage_filename"])
    try:
        require_video_tools()
        if not source.is_file():
            raise ProcessingError("The uploaded video is no longer available for processing.")

        duration_seconds = _duration_seconds(source)
        database.update_video(
            settings, video_id, duration_seconds=duration_seconds, progress=15
        )
        analysis = _analyse_video(
            source=source,
            content_type=video["content_type"],
            duration_seconds=duration_seconds,
            settings=settings,
        )
        database.update_video(settings, video_id, progress=65)

        saved_notes: list[dict[str, str | float]] = []
        latest_timestamp = -1.0
        for position, note in enumerate(analysis.notes, start=1):
            # Keep timestamps valid and in the order returned by Gemini.
            timestamp = min(max(note.timestamp_seconds, 0.0), max(duration_seconds - 0.1, 0.0))
            timestamp = max(timestamp, latest_timestamp)
            latest_timestamp = timestamp
            destination, frame_filename = frame_path(settings, video_id, position)
            _extract_frame(source=source, destination=destination, timestamp_seconds=timestamp)
            saved_notes.append(
                {
                    "title": note.title,
                    "content": note.content,
                    "timestamp_seconds": timestamp,
                    "frame_filename": frame_filename,
                }
            )
            database.update_video(
                settings, video_id, progress=65 + int(position / len(analysis.notes) * 30)
            )

        database.replace_notes(
            settings,
            project_id=video["project_id"],
            video_id=video_id,
            notes=saved_notes,
        )
        database.update_video(
            settings,
            video_id,
            status="completed",
            progress=100,
            summary=analysis.summary,
            error_message=None,
        )
    except Exception as exc:
        shutil.rmtree(settings.frames_dir / video_id, ignore_errors=True)
        database.update_video(
            settings,
            video_id,
            status="failed",
            error_message=_message_for_failure(exc),
        )
