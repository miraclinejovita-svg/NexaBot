import logging
import os
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from groq import Groq
from pydantic import BaseModel, ConfigDict, Field, field_validator

load_dotenv(Path(__file__).with_name(".env"))

MODEL_ID = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
MAX_HISTORY_MESSAGES = 8
MAX_MESSAGE_LENGTH = 2000
MAX_NEW_TOKENS = 160

SYSTEM_PROMPT = (
    "You are NexaBot, a helpful and friendly assistant. "
    "Answer clearly and keep replies concise."
)

logger = logging.getLogger("nexabot.api")

app = FastAPI(title="NexaBot API")

default_origins = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]

configured_origins = [
    origin.strip().rstrip("/")
    for origin in os.getenv("NEXABOT_ALLOWED_ORIGINS", "").split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(dict.fromkeys(
        [*default_origins, *configured_origins]
    )),
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


class ChatTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=MAX_MESSAGE_LENGTH)

    @field_validator("content")
    @classmethod
    def content_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Chat history content cannot be blank.")
        return value


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=MAX_MESSAGE_LENGTH)
    history: list[ChatTurn] = Field(
        default_factory=list,
        max_length=MAX_HISTORY_MESSAGES,
    )

    @field_validator("message")
    @classmethod
    def message_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Message cannot be blank.")
        return value


class ChatResponse(BaseModel):
    response: str


@app.get("/")
def home() -> dict[str, str]:
    return {"message": "Welcome to NexaBot!"}


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "healthy"}


@app.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest) -> ChatResponse:
    api_key = os.getenv("GROQ_API_KEY", "").strip()

    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="Groq API key is missing. Configure backend/.env.",
        )

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT}
    ]

    messages.extend(
        turn.model_dump() for turn in request.history
    )

    messages.append(
        {"role": "user", "content": request.message}
    )

    try:
        client = Groq(api_key=api_key)

        completion = client.chat.completions.create(
            model=MODEL_ID,
            messages=messages,
            max_completion_tokens=MAX_NEW_TOKENS,
        )

        reply = completion.choices[0].message.content

        if not reply or not reply.strip():
            raise HTTPException(
                status_code=502,
                detail="Groq returned an empty reply. Please try again.",
            )

        return ChatResponse(response=reply.strip())

    except HTTPException:
        raise

    except Exception as exc:
        logger.exception("Groq inference failed.")

        # Do not expose API keys or internal exception details.
        status_code = getattr(exc, "status_code", None)

        if status_code == 429:
            raise HTTPException(
                status_code=429,
                detail="Groq rate limit reached. Please try again later.",
            ) from exc

        if status_code in (401, 403):
            raise HTTPException(
                status_code=502,
                detail="Groq authentication failed. Check your API key.",
            ) from exc

        raise HTTPException(
            status_code=502,
            detail="NexaBot could not get an AI response. "
                   "Check the backend terminal.",
        ) from exc
