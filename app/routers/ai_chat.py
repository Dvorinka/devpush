import logging

import httpx
from fastapi import APIRouter, Request, Depends
from fastapi.responses import JSONResponse

from config import get_settings
from dependencies import get_current_user, get_translation as _

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/ai-chat")


@router.post("/message", name="ai_chat_message")
async def ai_chat_message(
    request: Request,
    current_user=Depends(get_current_user),
):
    """Send a message to the AI chat endpoint and return the response."""
    settings = get_settings()

    if not settings.ai_chat_enabled:
        return JSONResponse(
            {"error": _("AI chat is not enabled.")},
            status_code=403,
        )

    body = await request.json()
    message = body.get("message", "").strip()
    if not message:
        return JSONResponse(
            {"error": _("Message cannot be empty.")},
            status_code=400,
        )

    try:
        headers = {
            "Content-Type": "application/json",
        }
        if settings.ai_chat_api_key:
            headers["Authorization"] = f"Bearer {settings.ai_chat_api_key}"

        payload = {
            "model": settings.ai_chat_model or "gpt-4o-mini",
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You are a helpful assistant for /dev/push, an open-source "
                        "self-hostable deployment platform. Answer questions about "
                        "deploying apps, configuring projects, managing environments, "
                        "and using the platform. Be concise and helpful."
                    ),
                },
                {"role": "user", "content": message},
            ],
            "max_tokens": 500,
        }

        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                settings.ai_chat_api_url,
                headers=headers,
                json=payload,
            )
            response.raise_for_status()
            data = response.json()

        content = (
            data.get("choices", [{}])[0]
            .get("message", {})
            .get("content", "")
        )
        return JSONResponse({"response": content})

    except httpx.HTTPStatusError as e:
        logger.error(f"AI chat API error: {e}")
        return JSONResponse(
            {"error": _("Failed to get response from AI service.")},
            status_code=502,
        )
    except Exception as e:
        logger.error(f"AI chat error: {e}")
        return JSONResponse(
            {"error": _("An error occurred while processing your request.")},
            status_code=500,
        )
