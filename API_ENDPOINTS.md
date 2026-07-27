# FrameNote API Reference

Base URL for local development: `http://127.0.0.1:8000`

Interactive documentation is available at: `http://127.0.0.1:8000/docs`

## Before using video endpoints

- Add a valid `GEMINI_API_KEY` to `.env`.
- Install FFmpeg on the backend machine: `brew install ffmpeg`.
- Start the API from this folder: `uvicorn app.main:app --reload`.

## How the upload-video flow works

1. Create a project and copy its `id`.
2. Upload a video to that project.
3. The upload API immediately returns `202 Accepted` and a `status_url`.
4. Poll the status URL until it says `completed`.
5. Request the notes. Each note has an important point, timestamp, and image URL.

```text
Create project → Upload video → Processing → Gemini analysis + FFmpeg frames → Visual notes
```

---

## 1. Health check

### `GET /health`

Checks whether the FastAPI server is running. It does not call Gemini.

```bash
curl http://127.0.0.1:8000/health
```

Example response:

```json
{
  "status": "ok"
}
```

---

## 2. Create a project

### `POST /api/projects`

Creates a new FrameNote project. Gemini generates a kickoff plan containing a scope summary, exactly three milestones, and tags.

This request uses `multipart/form-data`.

| Field | Required | Description |
| --- | --- | --- |
| `title` | Yes | Name of the project. |
| `objective` | Yes | What the project should achieve; at least 10 characters. |
| `files` | No | Optional supporting brief/document files. Repeat this field for multiple files. |

```bash
curl -X POST http://127.0.0.1:8000/api/projects \
  -F 'title=Python Tutorial Notes' \
  -F 'objective=Create concise visual notes from a Python tutorial video for beginners.'
```

Example response (`201 Created`):

```json
{
  "id": "a4b73d8f-09e0-4b0a-b7b1-4a2e30f1d501",
  "title": "Python Tutorial Notes",
  "objective": "Create concise visual notes from a Python tutorial video for beginners.",
  "seed_file_names": [],
  "kickoff": {
    "scope_summary": "Create a visual note workflow for beginner Python learning videos.",
    "milestones": [
      { "title": "Choose a tutorial", "description": "Select a clear beginner-level Python video." },
      { "title": "Upload and analyse", "description": "Upload the video and review generated notes." },
      { "title": "Refine notes", "description": "Edit notes for clarity and save them." }
    ],
    "tags": ["python", "learning", "video-notes"]
  },
  "created_at": "2026-07-21T10:00:00+00:00"
}
```

Save the returned `id` as `PROJECT_ID` for the next endpoints.

---

## 3. List projects

### `GET /api/projects`

Returns all saved projects, newest first.

```bash
curl http://127.0.0.1:8000/api/projects
```

Example response:

```json
[
  {
    "id": "a4b73d8f-09e0-4b0a-b7b1-4a2e30f1d501",
    "title": "Python Tutorial Notes",
    "objective": "Create concise visual notes from a Python tutorial video for beginners.",
    "kickoff": { "scope_summary": "...", "milestones": ["..."], "tags": ["python"] },
    "created_at": "2026-07-21T10:00:00+00:00"
  }
]
```

---

## 4. Get one project

### `GET /api/projects/{project_id}`

Returns a single project and its kickoff plan.

```bash
curl http://127.0.0.1:8000/api/projects/PROJECT_ID
```

Returns `404` if the project does not exist.

---

## 5. Upload a video

### `POST /api/projects/{project_id}/videos`

Uploads a video and starts a background job. The API does **not** wait for AI analysis to finish.

| Field | Required | Description |
| --- | --- | --- |
| `video` | Yes | A video file to convert into visual notes. |

Supported formats: MP4, MOV, WebM, MPEG, AVI, FLV, WMV, and 3GP. The default maximum size is 500 MB.

```bash
curl -X POST http://127.0.0.1:8000/api/projects/PROJECT_ID/videos \
  -F 'video=@/Users/name/Videos/python-basics.mp4;type=video/mp4'
```

Example response (`202 Accepted`):

```json
{
  "id": "62a4ae37-54d4-4fa1-ac76-e00ca3c55c8f",
  "project_id": "a4b73d8f-09e0-4b0a-b7b1-4a2e30f1d501",
  "original_filename": "python-basics.mp4",
  "content_type": "video/mp4",
  "size_bytes": 28400231,
  "status": "queued",
  "progress": 0,
  "created_at": "2026-07-21T10:05:00+00:00",
  "status_url": "/api/projects/PROJECT_ID/videos/62a4ae37-54d4-4fa1-ac76-e00ca3c55c8f/status"
}
```

Copy the returned video `id` as `VIDEO_ID`.

---

## 6. Check processing status

### `GET /api/projects/{project_id}/videos/{video_id}/status`

Poll this endpoint every few seconds after uploading a video.

```bash
curl http://127.0.0.1:8000/api/projects/PROJECT_ID/videos/VIDEO_ID/status
```

Possible values for `status`:

| Status | Meaning |
| --- | --- |
| `queued` | Video was saved and is waiting to begin. |
| `processing` | Gemini is analysing the video or FFmpeg is creating frames. |
| `completed` | Notes and important images are ready. |
| `failed` | Processing could not complete; read `error_message`. |

Example completed response:

```json
{
  "id": "VIDEO_ID",
  "project_id": "PROJECT_ID",
  "original_filename": "python-basics.mp4",
  "content_type": "video/mp4",
  "size_bytes": 28400231,
  "duration_seconds": 643.7,
  "status": "completed",
  "progress": 100,
  "summary": "An introduction to Python variables, data types, and simple print statements.",
  "error_message": null,
  "notes_url": "/api/projects/PROJECT_ID/notes?video_id=VIDEO_ID"
}
```

Example failed response:

```json
{
  "id": "VIDEO_ID",
  "status": "failed",
  "progress": 5,
  "error_message": "FFmpeg and FFprobe must be installed to extract timestamped video frames."
}
```

---

## 7. List videos in a project

### `GET /api/projects/{project_id}/videos`

Returns every uploaded video and its current processing status for the project.

```bash
curl http://127.0.0.1:8000/api/projects/PROJECT_ID/videos
```

Use this endpoint to show a video history or processing list in the frontend.

---

## 8. Get visual notes

### `GET /api/projects/{project_id}/notes`

Returns all notes for a project.

```bash
curl http://127.0.0.1:8000/api/projects/PROJECT_ID/notes
```

To get notes only for one video, add `video_id`:

```bash
curl 'http://127.0.0.1:8000/api/projects/PROJECT_ID/notes?video_id=VIDEO_ID'
```

Example response:

```json
[
  {
    "id": "917bc4d8-5d02-429e-a1f6-d482de8fb6a3",
    "project_id": "PROJECT_ID",
    "video_id": "VIDEO_ID",
    "position": 1,
    "title": "Create a variable",
    "content": "A variable stores a value that can be used later in the program.",
    "timestamp_seconds": 42.5,
    "frame_url": "/media/frames/VIDEO_ID/001.jpg",
    "is_edited": false,
    "created_at": "2026-07-21T10:10:00+00:00",
    "updated_at": "2026-07-21T10:10:00+00:00"
  }
]
```

`frame_url` points to the screenshot selected from the video. With the local API running, open it as `http://127.0.0.1:8000/media/frames/VIDEO_ID/001.jpg`.

---

## 9. Edit a note

### `PATCH /api/notes/{note_id}`

Lets the user correct an AI-generated note title, content, or both. Provide at least one field.

```bash
curl -X PATCH http://127.0.0.1:8000/api/notes/NOTE_ID \
  -H 'Content-Type: application/json' \
  -d '{
    "title": "Assign a variable",
    "content": "Use the equals sign to assign a value to a named variable."
  }'
```

Example response:

```json
{
  "id": "NOTE_ID",
  "title": "Assign a variable",
  "content": "Use the equals sign to assign a value to a named variable.",
  "is_edited": true
}
```

---

## 10. Delete a note

### `DELETE /api/notes/{note_id}`

Deletes one note permanently.

```bash
curl -X DELETE http://127.0.0.1:8000/api/notes/NOTE_ID
```

Successful response: `204 No Content` (there is no response body).

---

## Common errors

| HTTP status | Meaning |
| --- | --- |
| `404` | The project, video, or note ID was not found. |
| `413` | Uploaded file is larger than the configured limit. |
| `415` | The uploaded file is not a supported video type. |
| `422` | A required field is missing or invalid. |
| `429` | Gemini is rate-limiting a project kickoff request; retry shortly. |
| `503` | Gemini is temporarily unavailable for a project kickoff request. |

## Not included yet

- YouTube URL processing
- User authentication and project ownership
- PostgreSQL, cloud storage, and a production job queue
- Re-processing/retry endpoint for a failed video
