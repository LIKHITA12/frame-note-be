# FrameNote Implementation Plan

## 1. MVP goal

Let a user create a project, upload a video or provide a YouTube URL, and receive visual notes containing:

- a short video summary;
- key points or step-by-step instructions;
- a timestamp for every point; and
- the most relevant frame from the video for every point.

The user can review, edit, and save the generated notes within the project.

## 2. MVP user journey

1. User creates a project with a title and objective.
2. User adds a video file or a supported YouTube URL.
3. The application shows that the video is processing.
4. FrameNote extracts the transcript and representative video frames.
5. AI converts that content into structured visual notes.
6. The user sees a note list: timestamp, important point, explanation, and image.
7. The user can edit, save, or export the notes.

## 3. Technical architecture

| Area | Recommended responsibility |
| --- | --- |
| Frontend | Project dashboard, video/URL input, processing status, visual notes editor |
| FastAPI backend | Authentication, API endpoints, job orchestration, validation, AI integration |
| Background worker | Long-running video download, transcription, frame extraction, note generation |
| Database | PostgreSQL for users, projects, videos, notes, timestamps, and job status |
| File storage | S3-compatible storage for uploaded videos and extracted frames |
| AI services | Speech-to-text/transcription plus Gemini for summaries and structured note generation |

Do not process long videos inside the browser request itself. Start a background job and return a `processing` status immediately.

## 4. Data model

### Project

- `id`, `user_id`, `title`, `objective`, `status`, `created_at`

### Video source

- `id`, `project_id`, `source_type` (`upload` or `youtube`), `source_url`, `storage_key`, `duration_seconds`, `transcript`, `status`

### Note

- `id`, `project_id`, `video_source_id`, `sequence`, `title`, `content`, `timestamp_seconds`, `frame_storage_key`, `is_edited`

### Processing job

- `id`, `video_source_id`, `status`, `progress`, `error_message`, `started_at`, `completed_at`

## 5. Processing pipeline

1. Validate the upload or URL and create a `VideoSource` record.
2. Store an uploaded video securely and enqueue a processing job.
3. Retrieve allowed YouTube metadata/transcript. Only process YouTube content in a way that complies with YouTube’s terms and applicable rights.
4. Extract audio and generate a timestamped transcript.
5. Sample frames at intervals and around transcript/topic changes.
6. Ask Gemini for a schema-constrained response: summary, key points, steps, timestamps, and recommended frame timestamps.
7. Extract the exact frame for each returned timestamp and store it.
8. Save the notes and frame links in PostgreSQL; mark the job `completed`.
9. Notify the frontend through polling first; add WebSockets later if needed.

## 6. API plan

### Existing

- `POST /api/projects` — create a project and generate a kickoff strategy.

### Add for MVP

- `POST /api/projects/{project_id}/videos` — upload a video or submit a YouTube URL.
- `GET /api/projects/{project_id}/videos/{video_id}/status` — get processing progress and errors.
- `GET /api/projects/{project_id}/notes` — list generated visual notes.
- `PATCH /api/notes/{note_id}` — edit a generated note.
- `DELETE /api/notes/{note_id}` — remove a note.
- `GET /api/projects/{project_id}/export` — export notes as Markdown or PDF (after MVP).

## 7. Delivery phases

### Phase 1 — Foundation

- Set up PostgreSQL, migrations, authentication, object storage, and environment configuration.
- Persist the existing project-creation endpoint.
- Build project list and project-detail screens.

**Done when:** a signed-in user can create, view, and reopen projects.

### Phase 2 — Video ingestion

- Implement video upload with size/type validation and storage.
- Add YouTube URL submission and validation.
- Add processing jobs, status tracking, and frontend progress states.

**Done when:** the system accepts a source and reliably reports `queued`, `processing`, `completed`, or `failed`.

### Phase 3 — Transcript and frames

- Add audio extraction and timestamped transcription.
- Use FFmpeg to generate preview frames and precise timestamp frames.
- Store transcript and images; clean up temporary processing files.

**Done when:** a completed source has a transcript and frame assets available to the backend.

### Phase 4 — AI visual-note generation

- Define a Pydantic/Gemini schema for visual notes.
- Generate a summary and a bounded list of key notes with timestamps.
- Validate every timestamp against the video duration and attach a frame.
- Handle AI failures, retries, rate limits, and malformed output.

**Done when:** one video reliably produces readable notes with matching images.

### Phase 5 — Notes experience and quality

- Build a visual notes timeline/card interface.
- Allow note editing, regeneration, deletion, and source-video seeking by timestamp.
- Add export, quotas, monitoring, error reporting, and tests.

**Done when:** users can use FrameNote end-to-end without developer support.

## 8. First implementation order

1. Choose PostgreSQL and an object-storage provider.
2. Add database persistence to `POST /api/projects`.
3. Implement `POST /videos` for **uploaded videos only**.
4. Add a background worker and processing-status endpoint.
5. Add transcription and basic frame extraction.
6. Generate and display visual notes.
7. Add YouTube URL support once upload processing is stable.

Starting with direct video uploads makes the processing pipeline easier to test. YouTube support adds platform-policy, availability, and content-rights considerations.

## 9. Success criteria

- A user can turn a typical short educational video into notes without manual setup.
- Every generated point has an understandable explanation, valid timestamp, and relevant image.
- Users can correct AI output before keeping or sharing it.
- Processing failures are visible and can be retried safely.

## 10. Implementation flowchart

```mermaid
flowchart TD
    A[User creates a project] --> B[Create project record]
    B --> C{Add a video source}

    C -->|Upload video| D[Validate file type and size]
    C -->|YouTube URL| E[Validate URL and permitted access]
    D --> F[Store source video]
    E --> G[Retrieve allowed video metadata or transcript]
    F --> H[Create background processing job]
    G --> H

    H --> I[Set status: queued or processing]
    I --> J[Extract audio and timestamped transcript]
    J --> K[Sample video frames]
    K --> L[Send transcript and frame context to Gemini]
    L --> M{AI response valid?}

    M -->|No| N[Record error or retry job]
    N --> O[Show failed status to user]

    M -->|Yes| P[Validate note timestamps]
    P --> Q[Extract best frame for each key point]
    Q --> R[Save notes, images, and timestamps]
    R --> S[Set status: completed]
    S --> T[Show visual notes in the project]
    T --> U[User edits, saves, or exports notes]
```
