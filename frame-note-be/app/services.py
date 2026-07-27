"""Gemini integration for project kickoff generation."""
import asyncio
import json
from collections.abc import Sequence

from fastapi import HTTPException, UploadFile, status
from google import genai
from google.genai import errors, types
from pydantic import ValidationError

from app.config import Settings
from app.schemas import ProjectKickoff


SYSTEM_INSTRUCTION = (
    "You are FrameNote's project strategist. Produce a practical kickoff plan based only "
    "on the supplied project details and seed material. Prioritize concrete, early actions."
)


async def _file_parts(files: Sequence[UploadFile], max_bytes: int) -> list[types.Part]:
    """Read bounded uploads into Gemini inline-data parts; nothing is written to disk."""
    parts: list[types.Part] = []
    for upload in files:
        data = await upload.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"'{upload.filename or 'upload'}' exceeds the {max_bytes // (1024 * 1024)} MB limit.",
            )
        if data:
            parts.append(
                types.Part.from_bytes(
                    data=data,
                    mime_type=upload.content_type or "application/octet-stream",
                )
            )
    return parts


async def create_kickoff(
    *, title: str, objective: str, files: Sequence[UploadFile], settings: Settings
) -> ProjectKickoff:
    """Call Gemini asynchronously and validate the response again before returning it."""
    prompt = (
        f"Project title: {title}\n\n"
        f"Project objective: {objective}\n\n"
        "Create the kickoff strategy using any attached seed files as additional context."
    )
    contents: list[str | types.Part] = [prompt, *await _file_parts(files, settings.max_upload_bytes)]
    client = genai.Client(api_key=settings.gemini_api_key)
    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_INSTRUCTION,
        response_mime_type="application/json",
        response_schema=ProjectKickoff,
        temperature=0.2,
    )

    # The SDK's synchronous client is run in a worker so FastAPI's event loop stays responsive.
    try:
        response = await asyncio.to_thread(
            client.models.generate_content,
            model=settings.gemini_model,
            contents=contents,
            config=config,
        )
    except errors.APIError as exc:
        # Gemini API errors expose an HTTP-like code; preserve rate-limit semantics for clients.
        code = getattr(exc, "code", None)
        if code == 429:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Gemini is rate-limiting requests. Please retry shortly.",
                headers={"Retry-After": "30"},
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The AI kickoff service is temporarily unavailable. Please retry.",
        ) from exc

    try:
        # `parsed` is supplied when response_schema is used; the fallback handles SDK variations.
        payload = response.parsed if response.parsed is not None else json.loads(response.text)
        return ProjectKickoff.model_validate(payload)
    except (ValidationError, TypeError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The AI service returned an invalid kickoff response.",
        ) from exc
