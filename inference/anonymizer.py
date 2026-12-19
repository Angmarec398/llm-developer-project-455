"""PII-анонимизатор: маскирование на транспорте перед облаком.

Модуль стоит между пулом провайдеров и облачным клиентом:
mask_text() маскирует строку регулярными выражениями (почты, счета,
полные номера карт, телефоны, ФИО) и словарём имён клиентов из моков;
mask_messages() применяет маскирование к сообщениям чата;
MaskedAsyncOpenAI оборачивает облачный клиент и маскирует messages в
chat.completions.create. Маска карты из последних четырёх цифр (•4417)
не трогается: по ней инструменты действий находят карту.
ANONYMIZE_LOG=1 печатает замаскированный контекст в лог бэкенда.
"""
from __future__ import annotations

import json
import os
import re
from typing import Any

CLIENT_NAMES_CACHE: list[str] | None = None

EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

# Счёт — 20 цифр (с пробелами/дефисами или без них); проверяем раньше карты,
# чтобы 20-значный номер не обрезался до 19 цифр картовым шаблоном.
ACCOUNT_PATTERN = re.compile(r"(?<!\d)(?:\d{4}[ -]?){4}\d{4}(?!\d)")

# Полный номер карты — 16–19 цифр; маска из 4 цифр (•4417) не подходит.
CARD_PATTERN = re.compile(r"(?<!\d)(?:\d{4}[ -]?){3}\d{4,7}(?!\d)")

# Российский телефон: +7/8 с 10 цифрами или 10-значный мобильный на 9.
PHONE_PATTERN = re.compile(
    r"(?<!\d)(?:(?:\+7|8)[\s\-]?\(?\d{3}\)?[\s\-]?\d{3}[\s\-]?\d{2}[\s\-]?\d{2}"
    r"|9\d{2}[\s\-]?\d{3}[\s\-]?\d{2}[\s\-]?\d{2})(?!\d)"
)

# ФИО из трёх слов с заглавной буквы: «Иванов Иван Иванович».
FULL_NAME_PATTERN = re.compile(
    r"(?<![А-Яа-яЁё])[А-ЯЁ][а-яё]{1,}(?:\s+[А-ЯЁ][а-яё]{1,}){2}(?![А-Яа-яЁё])"
)


def _client_names() -> list[str]:
    """Имена клиентов из моков (ленивый кэш; без БД — пустой словарь)."""
    global CLIENT_NAMES_CACHE
    if CLIENT_NAMES_CACHE is not None:
        return CLIENT_NAMES_CACHE
    try:
        from services.store import clients_all_names

        loaded_names = clients_all_names()
    except Exception:  # noqa: BLE001 — регулярки должны работать и без БД
        return []
    CLIENT_NAMES_CACHE = sorted(
        {
            str(client_name).strip()
            for client_name in loaded_names
            if str(client_name).strip()
        },
        key=len,
        reverse=True,
    )
    return CLIENT_NAMES_CACHE


def _mask_client_names(text: str) -> str:
    """Заменить имена клиентов из словаря моков на плейсхолдер [NAME]."""
    names = _client_names()
    if not names:
        return text
    names_alternation = "|".join(re.escape(client_name) for client_name in names)
    name_pattern = re.compile(
        rf"(?<![А-Яа-яЁёA-Za-z])(?:{names_alternation})(?![А-Яа-яЁёA-Za-z])",
        re.IGNORECASE,
    )
    return name_pattern.sub("[NAME]", text)


def mask_text(text: str) -> str:
    """Замаскировать PII в строке: почты, счета, карты, телефоны, ФИО, имена."""
    if not isinstance(text, str):
        return text
    masked_text = EMAIL_PATTERN.sub("[EMAIL]", text)
    masked_text = ACCOUNT_PATTERN.sub("[ACCOUNT]", masked_text)
    masked_text = CARD_PATTERN.sub("[CARD]", masked_text)
    masked_text = PHONE_PATTERN.sub("[PHONE]", masked_text)
    masked_text = FULL_NAME_PATTERN.sub("[NAME]", masked_text)
    masked_text = _mask_client_names(masked_text)
    return masked_text


def mask_messages(messages: list[dict]) -> list[dict]:
    """Вернуть копию сообщений с промаскированным полем content."""
    masked_messages: list[dict] = []
    for message in messages:
        masked_message = dict(message)
        content = message.get("content")
        if isinstance(content, str):
            masked_message["content"] = mask_text(content)
        elif isinstance(content, list):
            masked_parts: list[Any] = []
            for content_part in content:
                if isinstance(content_part, dict):
                    masked_part = dict(content_part)
                    if isinstance(masked_part.get("text"), str):
                        masked_part["text"] = mask_text(masked_part["text"])
                    masked_parts.append(masked_part)
                else:
                    masked_parts.append(content_part)
            masked_message["content"] = masked_parts
        masked_messages.append(masked_message)
    return masked_messages


class _MaskedCompletions:
    """Прокси chat.completions: маскирует messages перед облачным вызовом."""

    def __init__(self, completions: Any) -> None:
        """Запомнить исходный объект completions облачного клиента."""
        self._completions = completions

    def __getattr__(self, attribute_name: str) -> Any:
        """Делегировать остальные атрибуты исходному объекту."""
        return getattr(self._completions, attribute_name)

    async def create(self, *args: Any, **kwargs: Any) -> Any:
        """Замаскировать messages и выполнить облачный вызов create."""
        request_payload = dict(kwargs)
        messages = request_payload.get("messages")
        if messages is not None:
            masked_messages = mask_messages(messages)
            request_payload["messages"] = masked_messages
            if os.environ.get("ANONYMIZE_LOG") == "1":
                print(
                    "[anonymizer] masked context: "
                    + json.dumps(masked_messages, ensure_ascii=False),
                    flush=True,
                )
        return await self._completions.create(*args, **request_payload)


class _MaskedChat:
    """Прокси chat: подменяет только completions, остальное делегирует."""

    def __init__(self, chat: Any) -> None:
        """Запомнить исходный chat и обернуть completions."""
        self._chat = chat
        self.completions = _MaskedCompletions(chat.completions)

    def __getattr__(self, attribute_name: str) -> Any:
        """Делегировать остальные атрибуты исходному chat."""
        return getattr(self._chat, attribute_name)


class MaskedAsyncOpenAI:
    """Обёртка AsyncOpenAI: маскирует PII на транспорте перед облаком."""

    def __init__(self, client: Any) -> None:
        """Запомнить облачный клиент и обернуть chat.completions."""
        self._client = client
        self.chat = _MaskedChat(client.chat)

    def __getattr__(self, attribute_name: str) -> Any:
        """Делегировать остальные атрибуты исходному облачному клиенту."""
        return getattr(self._client, attribute_name)

    async def close(self) -> None:
        """Закрыть исходный облачный клиент."""
        await self._client.close()