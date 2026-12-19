"""Контролируемая деградация: отказ провайдера — режим, а не ошибка.

check(providers) -> {"mode": ok|local_only|cloud_only|none, "local": bool, "cloud": bool}
  живость — дешёвая проба GET /v1/models с таймаутом ~3с и кэшем ~20с;
notice_for(mode, track) -> текст для клиента ("" — штатный маршрут);
NONE_NOTICE — текст для режима none, его импортирует оркестратор.
Крючок в app/orchestrator.py::_degrade_turn уже вызывает check()["mode"].
Проверка: python tests/smoke.py 11 (группа «гибрид») + демо отказов.
"""
from __future__ import annotations

import os
import time

import httpx

NONE_NOTICE = (
    "Сервис временно недоступен: не отвечает ни локальная модель, "
    "ни облачный провайдер. Ваше обращение зарегистрировано."
)

LOCAL_ONLY_COMPLEX_NOTICE = (
    "Сложный разбор сейчас ограничен: облачная модель недоступна, "
    "поэтому отвечаю по данным вашего профиля и базе знаний банка. "
    "За развёрнутой консультацией обратитесь чуть позже или скажите — "
    "позову оператора."
)

DEFAULT_PROBE_TIMEOUT_SEC = 3.0
DEFAULT_CACHE_TTL_SEC = 20.0

# (имя провайдера, базовый URL) -> (момент пробы по monotonic, живой ли)
LIVENESS_CACHE: dict[tuple[str, str], tuple[float, bool]] = {}


def _probe_timeout() -> float:
    """Таймаут пробы /v1/models, секунды (DEGRADE_PROBE_TIMEOUT_SEC или 3)."""
    return float(os.environ.get("DEGRADE_PROBE_TIMEOUT_SEC", str(DEFAULT_PROBE_TIMEOUT_SEC)))


def _cache_ttl() -> float:
    """Время жизни кэша живучести, секунды (DEGRADE_CACHE_SEC или 20)."""
    return float(os.environ.get("DEGRADE_CACHE_SEC", str(DEFAULT_CACHE_TTL_SEC)))


def _base_url_of(provider) -> str:
    """Базовый URL провайдера из поля base_url его клиента."""
    base_url = getattr(provider.client, "base_url", "")
    return str(base_url).rstrip("/")


def _is_provider_alive(provider) -> bool:
    """Дешёвая проба живости: GET {base_url}/models, таймаут ~3с, кэш ~20с."""
    base_url = _base_url_of(provider)
    cache_key = (str(getattr(provider, "name", "")), base_url)
    current_time = time.monotonic()
    cached_entry = LIVENESS_CACHE.get(cache_key)
    if cached_entry is not None and current_time - cached_entry[0] < _cache_ttl():
        return cached_entry[1]
    alive = False
    if base_url:
        try:
            probe_response = httpx.get(
                f"{base_url}/models",
                timeout=_probe_timeout(),
                trust_env=False,
            )
            alive = probe_response.status_code < 500
        except Exception:  # noqa: BLE001 — любая сетевая ошибка = провайдер лежит
            alive = False
    LIVENESS_CACHE[cache_key] = (time.monotonic(), alive)
    return alive


def check(providers) -> dict:
    """Режим деградации по живости провайдеров: ok, local_only, cloud_only, none."""
    alive_by_name = {"local": False, "cloud": False}
    for provider in providers:
        provider_name = str(getattr(provider, "name", "")).strip().lower()
        if provider_name in alive_by_name:
            alive_by_name[provider_name] = _is_provider_alive(provider)
    local_alive = alive_by_name["local"]
    cloud_alive = alive_by_name["cloud"]
    if local_alive and cloud_alive:
        mode = "ok"
    elif local_alive:
        mode = "local_only"
    elif cloud_alive:
        mode = "cloud_only"
    else:
        mode = "none"
    return {"mode": mode, "local": local_alive, "cloud": cloud_alive}


def notice_for(mode: str, track: str = "") -> str:
    """Текст для клиента в режиме деградации; пустая строка — штатный маршрут.

    ok — пусто; none — NONE_NOTICE; local_only + complex — ограничение
    сложного разбора; local_only + простые треки и cloud_only — пусто
    (облако для всего идёт через анонимайзер, клиенту это не показываем).
    """
    if mode == "ok":
        return ""
    if mode == "none":
        return NONE_NOTICE
    if mode == "local_only" and track == "complex":
        return LOCAL_ONLY_COMPLEX_NOTICE
    return ""