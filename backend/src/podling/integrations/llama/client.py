"""HTTP health and chat-completion protocol client for llama captioning servers."""

from __future__ import annotations

import httpx2 as httpx


async def check_llama_health(client: httpx.AsyncClient) -> None:
    """Verify remote caption server health, converting transport/HTTP errors."""
    try:
        response = await client.get("/health")
        response.raise_for_status()
    except (httpx.ConnectError, httpx.HTTPStatusError) as exc:
        raise RuntimeError("Caption service is unavailable") from exc


async def generate_completion(
    client: httpx.AsyncClient,
    *,
    model: str,
    prompt: str,
    context: str = "",
    image_data_url: str | None = None,
    max_tokens: int = 512,
    temperature: float = 0.0,
) -> str:
    """Call ``/v1/chat/completions`` and require a finished, nonempty string result."""
    content: list[dict[str, str | dict[str, str]]] = [
        {"type": "text", "text": prompt + context}
    ]
    if image_data_url:
        content.append({"type": "image_url", "image_url": {"url": image_data_url}})
    response = await client.post(
        "/v1/chat/completions",
        json={
            "model": model,
            "messages": [{"role": "user", "content": content}],
            "stream": False,
            "max_tokens": max_tokens,
            "temperature": temperature,
        },
    )
    response.raise_for_status()
    data = response.json()
    choices = data.get("choices") if isinstance(data, dict) else None
    choice = choices[0] if isinstance(choices, list) and choices else None
    if not isinstance(choice, dict) or not isinstance(choice.get("message"), dict):
        raise TypeError("Model returned an invalid completion")
    text = choice["message"].get("content")
    if (
        choice.get("finish_reason") != "stop"
        or not isinstance(text, str)
        or not text.strip()
    ):
        raise ValueError("Model returned an empty or unfinished caption")
    return text.strip()
