"""Guided decoding: структурированный выход для локальной модели.

guided_chat(messages, schema) → dict: один вызов локального провайдера
с response_format json_schema (llama-server, LM Studio, Ollama, vLLM);
400 от сервера (стек не понял schema) → фолбэк «просто верни JSON»
с parse-проверкой; конфиг — LLM_LOCAL_BASE_URL/MODEL/STACK, стек: явное
значение или авто-детект по порту (11434 → ollama, 1234 → lmstudio,
8000 → vllm, прочее → llama.cpp).

В бою guided_chat использует repair-план для невалидного Plan
(app/planner.py) и промпт-классификатор трека (inference/router.py).

Проверка: python tests/smoke.py 8 (группа «guided»).
"""
from __future__ import annotations

import json
import os
import re
from urllib.parse import urlparse

import httpx

from core import config  # noqa: F401 — загружает .env в os.environ

PORT_STACKS = {
    11434: "ollama",
    1234: "lmstudio",
    8000: "vllm",
}

DEFAULT_TIMEOUT_SEC = 120.0


def _detect_stack(base_url: str) -> str:
    """Определить стек локального сервера по порту в base_url."""
    try:
        port = urlparse(base_url).port
    except ValueError:
        port = None
    return PORT_STACKS.get(port, "llama.cpp")


def _client_config() -> tuple[str, str, str]:
    """Вернуть (base_url, api_key, stack) из переменных окружения LLM_LOCAL_*."""
    base_url = os.environ.get("LLM_LOCAL_BASE_URL", "").strip()
    api_key = os.environ.get("LLM_LOCAL_API_KEY", "").strip() or "none"
    stack = os.environ.get("LLM_LOCAL_STACK", "").strip().lower()
    return base_url, api_key, stack or _detect_stack(base_url)


def _loads(content: str) -> dict:
    """Разобрать JSON-объект из ответа модели, сняв markdown-забор ```json.

    Бросает ValueError, если в ответе нет валидного JSON-объекта.
    """
    if not isinstance(content, str):
        raise ValueError(f"ожидался текст ответа, получен {type(content).__name__}")
    cleaned = content.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)\s*```", cleaned, re.DOTALL | re.IGNORECASE)
    if fenced:
        cleaned = fenced.group(1).strip()
    try:
        parsed = json.loads(cleaned)
    except (TypeError, ValueError):
        brace_block = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if not brace_block:
            raise ValueError(f"ответ не является JSON: {cleaned[:120]}")
        try:
            parsed = json.loads(brace_block.group(0))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"ответ не является JSON: {cleaned[:120]}") from exc
    if not isinstance(parsed, dict):
        raise ValueError(f"ожидался JSON-объект, получен {type(parsed).__name__}")
    return parsed


async def _post_chat(
    client: httpx.AsyncClient, url: str, headers: dict, request_body: dict
) -> dict:
    """Отправить запрос /chat/completions и вернуть JSON тела ответа."""
    http_response = await client.post(url, headers=headers, json=request_body)
    http_response.raise_for_status()
    return http_response.json()


async def guided_chat(messages: list[dict], schema: dict) -> dict:
    """Запросить у локальной модели JSON-объект, ограниченный json_schema.

    При HTTP 400 (сервер не принял схему) повторяет запрос без
    response_format, явно прося JSON по схеме в промпте.
    """
    base_url, api_key, _stack = _client_config()
    model_name = os.environ.get("LLM_LOCAL_MODEL", "").strip()
    if not base_url or not model_name:
        raise RuntimeError("guided_chat: задайте LLM_LOCAL_BASE_URL и LLM_LOCAL_MODEL в .env")

    url = f"{base_url.rstrip('/')}/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}"}
    schema_name = re.sub(r"[^a-zA-Z0-9_-]", "_", str(schema.get("title") or "structured_output"))
    guided_body = {
        "model": model_name,
        "messages": messages,
        "temperature": 0.0,
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": schema_name,
                "schema": schema,
                "strict": True,
            },
        },
    }

    async with httpx.AsyncClient(trust_env=False, timeout=DEFAULT_TIMEOUT_SEC) as client:
        try:
            response_body = await _post_chat(client, url, headers, guided_body)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 400:
                raise
            fallback_messages = [
                *messages,
                {
                    "role": "user",
                    "content": (
                        "Ответь строго одним валидным JSON-объектом без markdown и пояснений "
                        f"по JSON Schema: {json.dumps(schema, ensure_ascii=False)}"
                    ),
                },
            ]
            fallback_body = {
                "model": model_name,
                "messages": fallback_messages,
                "temperature": 0.0,
            }
            response_body = await _post_chat(client, url, headers, fallback_body)

    choices = response_body.get("choices") or []
    if not choices:
        raise ValueError(f"пустой ответ локальной модели: {str(response_body)[:160]}")
    content = (choices[0].get("message") or {}).get("content") or ""
    return _loads(content)
