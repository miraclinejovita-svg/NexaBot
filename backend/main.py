import logging
import os
import threading
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field, field_validator

MODEL_ID = "Qwen/Qwen3-0.6B"
MAX_HISTORY_MESSAGES = 8
MAX_NEW_TOKENS = 160
MODEL_FILES = (
    "config.json",
    "generation_config.json",
    "merges.txt",
    "model.safetensors",
    "tokenizer.json",
    "tokenizer_config.json",
    "vocab.json",
)
SYSTEM_PROMPT = (
    "You are NexaBot, a helpful and friendly assistant. "
    "Answer clearly and keep replies concise."
)

logger = logging.getLogger("nexabot.api")
app = FastAPI(title="NexaBot API")
default_origins = ["http://localhost:5173", "http://127.0.0.1:5173"]
configured_origins = [
    origin.strip().rstrip("/")
    for origin in os.getenv("NEXABOT_ALLOWED_ORIGINS", "").split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(dict.fromkeys([*default_origins, *configured_origins])),
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

_tokenizer: Any = None
_model: Any = None
_load_lock = threading.Lock()
_generation_lock = threading.Lock()


class ChatTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)

    @field_validator("content")
    @classmethod
    def content_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Chat history content cannot be blank.")
        return value


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=4000)
    history: list[ChatTurn] = Field(default_factory=list, max_length=MAX_HISTORY_MESSAGES)

    @field_validator("message")
    @classmethod
    def message_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Message cannot be blank.")
        return value


class ChatResponse(BaseModel):
    response: str


def _is_memory_error(error: Exception) -> bool:
    message = str(error).casefold()
    return (
        isinstance(error, MemoryError)
        or "memory" in message
        or "alloc" in message
        or "paging file" in message
    )


def _load_model() -> tuple[Any, Any]:
    global _model, _tokenizer

    if _model is not None and _tokenizer is not None:
        return _tokenizer, _model

    with _load_lock:
        if _model is not None and _tokenizer is not None:
            return _tokenizer, _model

        try:
            import torch
            from huggingface_hub import snapshot_download
            from huggingface_hub.errors import HfHubHTTPError, LocalEntryNotFoundError
            from transformers import AutoModelForCausalLM, AutoTokenizer
        except ImportError as exc:
            logger.error("Local AI dependencies are unavailable: %s", exc)
            raise HTTPException(
                status_code=503,
                detail="Local AI packages are missing. Install backend/requirements.txt in .venv310.",
            ) from exc

        try:
            model_path = None
            try:
                cached_path = snapshot_download(
                    MODEL_ID,
                    local_files_only=True,
                    allow_patterns=MODEL_FILES,
                )
                if all(
                    os.path.isfile(os.path.join(cached_path, filename))
                    for filename in MODEL_FILES
                ):
                    model_path = cached_path
            except LocalEntryNotFoundError:
                pass

            if model_path is None:
                logger.info(
                    "Downloading missing Qwen3 model files from Hugging Face."
                )
                model_path = snapshot_download(
                    MODEL_ID,
                    allow_patterns=MODEL_FILES,
                )

            if not all(
                os.path.isfile(os.path.join(model_path, filename))
                for filename in MODEL_FILES
            ):
                raise OSError("The downloaded model snapshot is incomplete.")

            tokenizer = AutoTokenizer.from_pretrained(
                model_path,
                local_files_only=True,
            )
            model = AutoModelForCausalLM.from_pretrained(
                model_path,
                dtype="auto",
                device_map={"": "cpu"},
                low_cpu_mem_usage=True,
                local_files_only=True,
                use_safetensors=True,
            )
            model.eval()
        except (
            HfHubHTTPError,
            MemoryError,
            OSError,
            RuntimeError,
            ValueError,
        ) as exc:
            logger.error(
                "Could not load %s (%s): %s",
                MODEL_ID,
                type(exc).__name__,
                str(exc)[:300],
            )
            if _is_memory_error(exc):
                detail = (
                    "There is not enough available memory to load Qwen3 locally. "
                    "Close other apps and retry; the model weights alone are about 1.5 GB."
                )
            else:
                detail = (
                    "Could not download or load Qwen3. Check your internet connection, "
                    "available disk space, and the backend terminal for details."
                )
            raise HTTPException(status_code=503, detail=detail) from exc

        _tokenizer = tokenizer
        _model = model
        logger.info("%s is ready for local CPU inference.", MODEL_ID)
        return _tokenizer, _model


@app.get("/")
def home() -> dict[str, str]:
    return {"message": "Welcome to NexaBot!"}


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "healthy"}


@app.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest) -> ChatResponse:
    tokenizer, model = _load_model()

    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages.extend(turn.model_dump() for turn in request.history)
    messages.append({"role": "user", "content": request.message})

    try:
        import torch

        prompt = tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=True,
            enable_thinking=False,
        )
        inputs = tokenizer(
            prompt,
            return_tensors="pt",
            add_special_tokens=False,
        )

        with _generation_lock, torch.inference_mode():
            generated_ids = model.generate(
                **inputs,
                max_new_tokens=MAX_NEW_TOKENS,
                do_sample=True,
                temperature=0.7,
                top_p=0.8,
                top_k=20,
                repetition_penalty=1.05,
                pad_token_id=tokenizer.eos_token_id,
            )

        prompt_length = inputs["input_ids"].shape[1]
        reply = tokenizer.decode(
            generated_ids[0][prompt_length:],
            skip_special_tokens=True,
        ).strip()
    except (MemoryError, OSError, RuntimeError, ValueError) as exc:
        logger.error(
            "Local Qwen inference failed (%s): %s",
            type(exc).__name__,
            str(exc)[:300],
        )
        if _is_memory_error(exc):
            detail = (
                "Qwen3 ran out of memory while generating a reply. "
                "Close other apps and try again with a shorter conversation."
            )
        else:
            detail = "Qwen3 could not generate a reply. Check the backend terminal for details."
        raise HTTPException(status_code=503, detail=detail) from exc

    if not reply:
        raise HTTPException(
            status_code=502,
            detail="Qwen3 returned an empty reply. Please try a different message.",
        )

    return ChatResponse(response=reply)
