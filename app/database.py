"""Small SQLite repository used by the upload-video MVP.

The repository deliberately keeps SQL in one place. Replace these functions with a
PostgreSQL/ORM implementation later without changing the route contracts.
"""
import json
import sqlite3
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.config import Settings


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _connection(settings: Settings) -> sqlite3.Connection:
    settings.ensure_data_directories()
    connection = sqlite3.connect(settings.database_path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database(settings: Settings) -> None:
    """Create the development database and all tables on application startup."""
    with _connection(settings) as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                objective TEXT NOT NULL,
                kickoff_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS videos (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                original_filename TEXT NOT NULL,
                content_type TEXT NOT NULL,
                storage_filename TEXT NOT NULL,
                size_bytes INTEGER NOT NULL,
                duration_seconds REAL,
                status TEXT NOT NULL,
                progress INTEGER NOT NULL DEFAULT 0,
                summary TEXT,
                error_message TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS notes (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                video_id TEXT NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
                position INTEGER NOT NULL,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                timestamp_seconds REAL NOT NULL,
                frame_filename TEXT,
                is_edited INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(video_id, position)
            );

            CREATE INDEX IF NOT EXISTS idx_videos_project_id ON videos(project_id);
            CREATE INDEX IF NOT EXISTS idx_notes_project_id ON notes(project_id);
            CREATE INDEX IF NOT EXISTS idx_notes_video_id ON notes(video_id);
            
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                email TEXT NOT NULL UNIQUE,
                hashed_password TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_users_email ON users(email);
            """
        )


def _as_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row else None


def create_project(
    settings: Settings, *, title: str, objective: str, kickoff: dict[str, Any]
) -> dict[str, Any]:
    project = {
        "id": str(uuid4()),
        "title": title,
        "objective": objective,
        "kickoff_json": json.dumps(kickoff),
        "created_at": _now(),
    }
    with _connection(settings) as db:
        db.execute(
            """INSERT INTO projects (id, title, objective, kickoff_json, created_at)
               VALUES (:id, :title, :objective, :kickoff_json, :created_at)""",
            project,
        )
    return get_project(settings, project["id"]) or project


def get_project(settings: Settings, project_id: str) -> dict[str, Any] | None:
    with _connection(settings) as db:
        project = _as_dict(db.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone())
    if project:
        project["kickoff"] = json.loads(project.pop("kickoff_json"))
    return project


def list_projects(settings: Settings) -> list[dict[str, Any]]:
    with _connection(settings) as db:
        rows = db.execute("SELECT * FROM projects ORDER BY created_at DESC").fetchall()
    projects = []
    for row in rows:
        project = dict(row)
        project["kickoff"] = json.loads(project.pop("kickoff_json"))
        projects.append(project)
    return projects


def create_video(
    settings: Settings,
    *,
    project_id: str,
    original_filename: str,
    content_type: str,
    storage_filename: str,
    size_bytes: int,
) -> dict[str, Any]:
    now = _now()
    video = {
        "id": str(uuid4()),
        "project_id": project_id,
        "original_filename": original_filename,
        "content_type": content_type,
        "storage_filename": storage_filename,
        "size_bytes": size_bytes,
        "status": "queued",
        "progress": 0,
        "created_at": now,
        "updated_at": now,
    }
    with _connection(settings) as db:
        db.execute(
            """INSERT INTO videos (
                id, project_id, original_filename, content_type, storage_filename,
                size_bytes, status, progress, created_at, updated_at
            ) VALUES (
                :id, :project_id, :original_filename, :content_type, :storage_filename,
                :size_bytes, :status, :progress, :created_at, :updated_at
            )""",
            video,
        )
    return get_video(settings, video["id"]) or video


def get_video(settings: Settings, video_id: str) -> dict[str, Any] | None:
    with _connection(settings) as db:
        return _as_dict(db.execute("SELECT * FROM videos WHERE id = ?", (video_id,)).fetchone())


def list_videos(settings: Settings, project_id: str) -> list[dict[str, Any]]:
    with _connection(settings) as db:
        return [
            dict(row)
            for row in db.execute(
                "SELECT * FROM videos WHERE project_id = ? ORDER BY created_at DESC", (project_id,)
            ).fetchall()
        ]


def update_video(
    settings: Settings, video_id: str, **changes: Any
) -> dict[str, Any] | None:
    """Update only approved video fields and return the fresh record."""
    allowed = {"duration_seconds", "status", "progress", "summary", "error_message"}
    values = {key: value for key, value in changes.items() if key in allowed}
    if not values:
        return get_video(settings, video_id)
    values["updated_at"] = _now()
    assignments = ", ".join(f"{column} = :{column}" for column in values)
    values["video_id"] = video_id
    with _connection(settings) as db:
        db.execute(f"UPDATE videos SET {assignments} WHERE id = :video_id", values)
    return get_video(settings, video_id)


def replace_notes(
    settings: Settings, *, project_id: str, video_id: str, notes: Iterable[dict[str, Any]]
) -> None:
    """Atomically replace generated notes after all frames are successfully extracted."""
    now = _now()
    with _connection(settings) as db:
        db.execute("DELETE FROM notes WHERE video_id = ?", (video_id,))
        db.executemany(
            """INSERT INTO notes (
                id, project_id, video_id, position, title, content, timestamp_seconds,
                frame_filename, created_at, updated_at
            ) VALUES (
                :id, :project_id, :video_id, :position, :title, :content,
                :timestamp_seconds, :frame_filename, :created_at, :updated_at
            )""",
            [
                {
                    "id": str(uuid4()),
                    "project_id": project_id,
                    "video_id": video_id,
                    "position": index,
                    "title": note["title"],
                    "content": note["content"],
                    "timestamp_seconds": note["timestamp_seconds"],
                    "frame_filename": note["frame_filename"],
                    "created_at": now,
                    "updated_at": now,
                }
                for index, note in enumerate(notes, start=1)
            ],
        )


def list_notes(
    settings: Settings, project_id: str, video_id: str | None = None
) -> list[dict[str, Any]]:
    query = "SELECT * FROM notes WHERE project_id = ?"
    params: list[str] = [project_id]
    if video_id:
        query += " AND video_id = ?"
        params.append(video_id)
    query += " ORDER BY video_id, position"
    with _connection(settings) as db:
        return [dict(row) for row in db.execute(query, params).fetchall()]


def get_note(settings: Settings, note_id: str) -> dict[str, Any] | None:
    with _connection(settings) as db:
        return _as_dict(db.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone())


def update_note(settings: Settings, note_id: str, **changes: str) -> dict[str, Any] | None:
    allowed = {"title", "content"}
    values = {key: value for key, value in changes.items() if key in allowed and value is not None}
    if not values:
        return get_note(settings, note_id)
    values.update({"is_edited": 1, "updated_at": _now(), "note_id": note_id})
    assignments = ", ".join(f"{column} = :{column}" for column in values if column != "note_id")
    with _connection(settings) as db:
        db.execute(f"UPDATE notes SET {assignments} WHERE id = :note_id", values)
    return get_note(settings, note_id)


def delete_note(settings: Settings, note_id: str) -> bool:
    with _connection(settings) as db:
        deleted = db.execute("DELETE FROM notes WHERE id = ?", (note_id,)).rowcount
    return deleted > 0


def create_user(settings: Settings, *, email: str, hashed_password: str) -> dict[str, Any]:
    now = _now()
    user = {"id": str(uuid4()), "email": email, "hashed_password": hashed_password, "created_at": now}
    with _connection(settings) as db:
        db.execute(
            """INSERT INTO users (id, email, hashed_password, created_at)
               VALUES (:id, :email, :hashed_password, :created_at)""",
            user,
        )
    return get_user_by_id(settings, user["id"]) or user


def get_user_by_email(settings: Settings, email: str) -> dict[str, Any] | None:
    with _connection(settings) as db:
        return _as_dict(db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone())


def get_user_by_id(settings: Settings, user_id: str) -> dict[str, Any] | None:
    with _connection(settings) as db:
        return _as_dict(db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())
