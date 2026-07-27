"""API request and response schemas, including Gemini structured output."""
from pydantic import BaseModel, Field, model_validator


class Milestone(BaseModel):
    """One immediately actionable kickoff step returned by Gemini."""

    title: str = Field(description="Short action-oriented milestone name.")
    description: str = Field(description="Specific outcome or action for this milestone.")


class ProjectKickoff(BaseModel):
    """Exact JSON shape requested from Gemini and persisted by a future database layer."""

    scope_summary: str = Field(description="Concise summary of the project's scope.")
    milestones: list[Milestone] = Field(
        min_length=3,
        max_length=3,
        description="Exactly the first three recommended, actionable milestones.",
    )
    tags: list[str] = Field(
        min_length=1,
        max_length=8,
        description="Relevant short project tags or categories.",
    )


class ProjectCreated(BaseModel):
    """Persisted project returned after its AI kickoff strategy is generated."""

    id: str
    title: str
    objective: str
    seed_file_names: list[str]
    kickoff: ProjectKickoff
    created_at: str


class ProjectSummary(BaseModel):
    """Project data used in dashboard lists."""

    id: str
    title: str
    objective: str
    kickoff: ProjectKickoff
    created_at: str


class VideoQueued(BaseModel):
    """Response returned immediately after a video has been saved and queued."""

    id: str
    project_id: str
    original_filename: str
    content_type: str
    size_bytes: int
    status: str
    progress: int
    created_at: str
    status_url: str


class VideoStatus(BaseModel):
    """Progress and output metadata for a video-processing job."""

    id: str
    project_id: str
    original_filename: str
    content_type: str
    size_bytes: int
    duration_seconds: float | None = None
    status: str
    progress: int
    summary: str | None = None
    error_message: str | None = None
    created_at: str
    updated_at: str
    notes_url: str


class VisualNoteCandidate(BaseModel):
    """Structured visual-note data requested from Gemini for one video moment."""

    title: str = Field(description="Short, action-oriented title for the key point.")
    content: str = Field(description="Concise explanation of the important point or step.")
    timestamp_seconds: float = Field(
        ge=0, description="Seconds from the start of the video for the best matching frame."
    )


class VideoAnalysis(BaseModel):
    """Gemini's structured result before it is paired with extracted frame images."""

    summary: str = Field(description="Concise summary of the uploaded video.")
    notes: list[VisualNoteCandidate] = Field(
        min_length=1,
        max_length=12,
        description="The most important points or steps, ordered by timestamp.",
    )


class VisualNote(BaseModel):
    """A saved, editable visual note returned to the frontend."""

    id: str
    project_id: str
    video_id: str
    position: int
    title: str
    content: str
    timestamp_seconds: float
    frame_url: str | None = None
    is_edited: bool
    created_at: str
    updated_at: str


class NoteUpdate(BaseModel):
    """Allowed user edits for an AI-generated note."""

    title: str | None = Field(default=None, min_length=1, max_length=200)
    content: str | None = Field(default=None, min_length=1, max_length=5_000)

    @model_validator(mode="after")
    def has_an_edit(self) -> "NoteUpdate":
        if self.title is None and self.content is None:
            raise ValueError("Provide at least one of title or content.")
        return self
