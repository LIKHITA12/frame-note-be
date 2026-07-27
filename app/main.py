"""FastAPI application entry point."""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.database import initialize_database
from app.router import router

settings = get_settings()
settings.ensure_data_directories()

OPENAPI_TAGS = [
    {
        "name": "projects",
        "description": "Create and view FrameNote workspaces.",
    },
    {
        "name": "videos",
        "description": "Upload videos and check background processing progress.",
    },
    {
        "name": "notes",
        "description": "Read, edit, and delete generated visual notes.",
    },
    {
        "name": "health",
        "description": "Backend availability check.",
    },
]


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize local development persistence before accepting requests."""
    initialize_database(settings)
    yield


app = FastAPI(
    title="FrameNote API",
    version="0.2.0",
    lifespan=lifespan,
    openapi_tags=OPENAPI_TAGS,
)
app.include_router(router)
app.mount("/media/frames", StaticFiles(directory=settings.frames_dir), name="video-frames")
_default_openapi = app.openapi


def custom_openapi() -> dict:
    """Use Swagger UI's widely supported binary-file representation for uploads.

    Newer Pydantic/OpenAPI output uses ``contentMediaType`` for UploadFile. The bundled
    Swagger UI displays that as a text array, while ``format: binary`` gives users a file
    chooser. This only changes documentation; the request handler is unchanged.
    """
    if app.openapi_schema:
        return app.openapi_schema

    # Delegate to FastAPI's own generator: recent FastAPI releases resolve included
    # routers lazily, and `get_openapi(routes=app.routes)` misses those route objects.
    schema = _default_openapi()
    # FastAPI emits OpenAPI 3.1 `contentMediaType`; this Swagger UI expects the older,
    # widely supported `format: binary` to display a file chooser for upload fields.
    for component in schema["components"]["schemas"].values():
        for field in component.get("properties", {}).values():
            file_schema = field.get("items", field)
            if file_schema.get("contentMediaType"):
                file_schema.pop("contentMediaType")
                file_schema["format"] = "binary"
    app.openapi_schema = schema
    return app.openapi_schema


app.openapi = custom_openapi


@app.get("/health", tags=["health"])
async def health_check() -> dict[str, str]:
    """Lightweight probe that does not call Gemini."""
    return {"status": "ok"}
