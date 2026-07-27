"""HTTP controllers for projects, uploaded videos, processing state, and visual notes."""
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, Response, UploadFile, status

from app import database
from app.config import Settings, get_settings
from app.auth import hash_password, verify_password, create_access_token, get_current_user
from app.schemas import (
    NoteUpdate,
    ProjectCreated,
    ProjectSummary,
    VideoQueued,
    VideoStatus,
    VisualNote,
)
from app.services import create_kickoff
from app.storage import save_video_upload
from app.video_processing import process_uploaded_video

# Each endpoint supplies its own tag. A router-wide `projects` tag would make video
# and note endpoints appear in both their own Swagger section and the projects section.
router = APIRouter(prefix="/api")


def _project_or_404(settings: Settings, project_id: str) -> dict[str, Any]:
    project = database.get_project(settings, project_id)
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")
    return project


def _video_or_404(settings: Settings, project_id: str, video_id: str) -> dict[str, Any]:
    video = database.get_video(settings, video_id)
    if not video or video["project_id"] != project_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video not found in this project.")
    return video


def _project_response(project: dict[str, Any], *, seed_file_names: list[str] | None = None) -> ProjectCreated:
    return ProjectCreated(
        id=project["id"],
        title=project["title"],
        objective=project["objective"],
        seed_file_names=seed_file_names or [],
        kickoff=project["kickoff"],
        created_at=project["created_at"],
    )


def _project_summary_response(project: dict[str, Any]) -> ProjectSummary:
    return ProjectSummary(
        id=project["id"],
        title=project["title"],
        objective=project["objective"],
        kickoff=project["kickoff"],
        created_at=project["created_at"],
    )


def _video_response(video: dict[str, Any]) -> VideoStatus:
    return VideoStatus(
        **video,
        notes_url=f"/api/projects/{video['project_id']}/notes?video_id={video['id']}",
    )


def _note_response(note: dict[str, Any]) -> VisualNote:
    payload = dict(note)
    payload["is_edited"] = bool(payload["is_edited"])
    payload["frame_url"] = (
        f"/media/frames/{payload['frame_filename']}" if payload["frame_filename"] else None
    )
    return VisualNote(**payload)


@router.post(
    "/projects", response_model=ProjectCreated, status_code=status.HTTP_201_CREATED, tags=["projects"]
)
async def create_project(
    title: Annotated[str, Form(min_length=1, max_length=200)],
    objective: Annotated[str, Form(min_length=10, max_length=10_000)],
    files: Annotated[list[UploadFile], File(description="Optional project brief files")] = [],
    settings: Settings = Depends(get_settings),
) -> ProjectCreated:
    """Create and persist a project with Gemini's schema-constrained kickoff strategy."""
    kickoff = await create_kickoff(
        title=title, objective=objective, files=files, settings=settings
    )
    project = database.create_project(
        settings, title=title, objective=objective, kickoff=kickoff.model_dump()
    )
    return _project_response(
        project, seed_file_names=[item.filename or "unnamed-file" for item in files]
    )


@router.post("/auth/signup", tags=["auth"], status_code=status.HTTP_201_CREATED)
def signup(
    email: str = Form(...), password: str = Form(...), settings: Settings = Depends(get_settings)
):
    """Create a new user account (email + password)."""
    existing = database.get_user_by_email(settings, email)
    if existing:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered")
    hashed = hash_password(password)
    user = database.create_user(settings, email=email, hashed_password=hashed)
    return {"id": user["id"], "email": user["email"], "created_at": user["created_at"]}


@router.post("/auth/login", tags=["auth"])
def login(email: str = Form(...), password: str = Form(...), settings: Settings = Depends(get_settings)):
    """Exchange email+password for a JWT access token."""
    user = database.get_user_by_email(settings, email)
    if not user or not verify_password(password, user["hashed_password"]):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    token = create_access_token(user["id"])
    return {"access_token": token, "token_type": "bearer"}


@router.get("/projects", response_model=list[ProjectSummary], tags=["projects"])
def list_projects(settings: Settings = Depends(get_settings)) -> list[ProjectSummary]:
    """List all locally stored projects, newest first."""
    return [_project_summary_response(project) for project in database.list_projects(settings)]


@router.get("/projects/{project_id}", response_model=ProjectSummary, tags=["projects"])
def get_project(project_id: str, settings: Settings = Depends(get_settings)) -> ProjectSummary:
    """Return one persisted project."""
    return _project_summary_response(_project_or_404(settings, project_id))


@router.post(
    "/projects/{project_id}/videos",
    response_model=VideoQueued,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["videos"],
)
async def upload_video(
    project_id: str,
    background_tasks: BackgroundTasks,
    video: Annotated[UploadFile, File(description="Video file to turn into visual notes")],
    settings: Settings = Depends(get_settings),
) -> VideoQueued:
    """Store an uploaded video, create a job, and begin visual-note processing.

    The endpoint returns immediately with HTTP 202. Poll the returned `status_url` until
    `status` becomes `completed` or `failed`; processing never blocks the upload request.
    """
    _project_or_404(settings, project_id)
    storage_filename, content_type, size_bytes = await save_video_upload(video, settings)
    stored_video = database.create_video(
        settings,
        project_id=project_id,
        original_filename=video.filename or "video",
        content_type=content_type,
        storage_filename=storage_filename,
        size_bytes=size_bytes,
    )
    background_tasks.add_task(process_uploaded_video, stored_video["id"], settings)
    return VideoQueued(
        **stored_video,
        status_url=f"/api/projects/{project_id}/videos/{stored_video['id']}/status",
    )


@router.get(
    "/projects/{project_id}/videos", response_model=list[VideoStatus], tags=["videos"]
)
def list_videos(project_id: str, settings: Settings = Depends(get_settings)) -> list[VideoStatus]:
    """List every uploaded video and its current processing state for a project."""
    _project_or_404(settings, project_id)
    return [_video_response(video) for video in database.list_videos(settings, project_id)]


@router.get(
    "/projects/{project_id}/videos/{video_id}/status", response_model=VideoStatus, tags=["videos"]
)
def get_video_status(
    project_id: str, video_id: str, settings: Settings = Depends(get_settings)
) -> VideoStatus:
    """Poll this endpoint while a video is queued or processing."""
    return _video_response(_video_or_404(settings, project_id, video_id))


@router.get(
    "/projects/{project_id}/notes", response_model=list[VisualNote], tags=["notes"]
)
def list_project_notes(
    project_id: str,
    video_id: Annotated[str | None, Query(description="Optional video ID filter")] = None,
    settings: Settings = Depends(get_settings),
) -> list[VisualNote]:
    """List generated visual notes, optionally for one uploaded video."""
    _project_or_404(settings, project_id)
    if video_id:
        _video_or_404(settings, project_id, video_id)
    return [_note_response(note) for note in database.list_notes(settings, project_id, video_id)]


@router.patch("/notes/{note_id}", response_model=VisualNote, tags=["notes"])
def edit_note(
    note_id: str, changes: NoteUpdate, settings: Settings = Depends(get_settings)
) -> VisualNote:
    """Save a user's correction to an AI-generated title or note body."""
    updated = database.update_note(settings, note_id, **changes.model_dump(exclude_none=True))
    if not updated:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found.")
    return _note_response(updated)


@router.delete("/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["notes"])
def remove_note(note_id: str, settings: Settings = Depends(get_settings)) -> Response:
    """Delete one saved visual note."""
    if not database.delete_note(settings, note_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
