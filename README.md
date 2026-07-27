# FrameNote backend

Repository: `frame-note-be`

FastAPI backend for FrameNote's upload-video MVP. It stores projects and uploaded videos locally, analyses a video with Gemini, and returns AI-generated key notes with a relevant extracted frame for each point.

## Local setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Set GEMINI_API_KEY in .env
uvicorn app.main:app --reload
```

Install FFmpeg and FFprobe before processing videos. On macOS with Homebrew:

```bash
brew install ffmpeg
```

Open `http://127.0.0.1:8000/docs` to try every endpoint. The API uses SQLite and local `data/` storage for this MVP; both can be replaced by PostgreSQL, object storage, and a queue worker for deployment.

## Upload-video flow

1. Create a project.
2. Upload one video to that project's `/videos` endpoint.
3. The API returns `202 Accepted` with a `status_url` immediately.
4. Poll `status_url` until the status is `completed` or `failed`.
5. When complete, fetch the project's notes. Every note contains a timestamp and `frame_url`.

Gemini uses its File API for video analysis. FFmpeg extracts the returned timestamps as JPEG images. Files uploaded to Gemini are explicitly deleted after processing.

## API calls

### Create a project

`POST /api/projects` — multipart form fields: `title`, `objective`, optional repeated `files`.

```bash
curl -X POST http://127.0.0.1:8000/api/projects \
  -F 'title=Python tutorial notes' \
  -F 'objective=Turn a Python tutorial video into concise visual learning notes.'
```

Copy the returned `id` as `PROJECT_ID`.

### List or get projects

```bash
curl http://127.0.0.1:8000/api/projects
curl http://127.0.0.1:8000/api/projects/PROJECT_ID
```

### Upload a video

`POST /api/projects/{project_id}/videos` — multipart form field: `video`.

```bash
curl -X POST http://127.0.0.1:8000/api/projects/PROJECT_ID/videos \
  -F 'video=@/absolute/path/to/tutorial.mp4;type=video/mp4'
```

The response contains a `status_url`, for example:

```json
{
  "id": "VIDEO_ID",
  "status": "queued",
  "status_url": "/api/projects/PROJECT_ID/videos/VIDEO_ID/status"
}
```

Supported input formats: MP4, MOV, WebM, MPEG, AVI, FLV, WMV, and 3GP. The default limit is 500 MB and is configurable with `MAX_VIDEO_BYTES`.

### Check video progress

```bash
curl http://127.0.0.1:8000/api/projects/PROJECT_ID/videos/VIDEO_ID/status
curl http://127.0.0.1:8000/api/projects/PROJECT_ID/videos
```

Possible statuses are `queued`, `processing`, `completed`, and `failed`. A failed job provides a safe `error_message`; re-upload the video to try again.

### Read and edit notes

```bash
curl 'http://127.0.0.1:8000/api/projects/PROJECT_ID/notes?video_id=VIDEO_ID'

curl -X PATCH http://127.0.0.1:8000/api/notes/NOTE_ID \
  -H 'Content-Type: application/json' \
  -d '{"title":"Install dependencies","content":"Install the required packages before writing the app."}'

curl -X DELETE http://127.0.0.1:8000/api/notes/NOTE_ID
```

The project uses the current `google-genai` SDK (not the retired `google-generativeai` package), with Pydantic schemas passed as `response_schema`. Video input uses Gemini's [File API video flow](https://ai.google.dev/gemini-api/docs/video-understanding).
