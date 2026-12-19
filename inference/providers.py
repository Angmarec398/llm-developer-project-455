"""Пул провайдеров модели: облако и локаль под одним контрактом.

    # .env: порядок пула и параметры каждого провайдера
    LLM_PROVIDER_ORDER=cloud,local
    LLM_CLOUD_BASE_URL=...   LLM_CLOUD_MODEL=...   LLM_CLOUD_API_KEY=...
    LLM_LOCAL_BASE_URL=...   LLM_LOCAL_MODEL=...   LLM_LOCAL_STACK=llama.cpp

Контракт, который ждёт контур (вызовы в app/llm.py, app/main.py,
tests/smoke.py):

  Provider(name, model, client) — cooldown_until, live(), cool_down(),
    describe() → {"name", "model"} для манифеста прогона батареи;
    ретраим только 429 / 5xx / таймаут / сетевую ошибку; 400/401/403 —
    ошибка вызова, провайдера не меняем; кулдаун LLM_FAILOVER_COOLDOWN_SEC.
  setup_pool() → список Provider по LLM_PROVIDER_ORDER из .env;
    провайдер без LLM_<ИМЯ>_* пропускается; пустой пул — SystemExit.
  resolve(trace_id, agent_id) → Provider: sticky по trace_id — ход
    живёт на одной модели; без решения — первый живой.
  run(agent, run_input, *, trace_id, agent_id) → (результат Runner, Provider):
    OpenAIChatCompletionsModel(model=…, openai_client=…) на копии агента
    (dataclasses.replace), 429/5xx → следующий провайдер.
  route_turn(trace_id, message) → track: классификатор трека (малые модели)
    приклеивает ход к провайдеру; при ROUTING_MODE=off не решает.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import httpx
from openai import APIConnectionError, APIStatusError, APITimeoutError, AsyncOpenAI
import asyncio
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Provider:
    """Провайдер модели: endpoint, имя модели и состояние кулдауна."""

    name: str
    model: str
    client: Any
    cooldown_until: float = 0.0

    def live(self) -> bool:
        """Провайдер доступен: кулдаун после 429/5xx истёк."""
        return time.monotonic() >= self.cooldown_until

    def cool_down(self) -> None:
        """Увести провайдера в кулдаун на LLM_FAILOVER_COOLDOWN_SEC секунд."""
        cooldown_sec = float(os.environ.get("LLM_FAILOVER_COOLDOWN_SEC", "60"))
        self.cooldown_until = time.monotonic() + cooldown_sec

    def describe(self) -> dict:
        """Паспорт провайдера для манифеста прогона батареи (evals/run_evals.py)."""
        return {"name": self.name, "model": self.model}


PROVIDERS: list[Provider] = []
TRACE_PROVIDERS: dict[str, str] = {}
TRACE_TRACKS: dict[str, str] = {}


def setup_pool() -> list[Provider]:
    """Собрать пул из .env по LLM_PROVIDER_ORDER; пустой пул — SystemExit."""
    global PROVIDERS
    order = [name.strip() for name in os.environ.get("LLM_PROVIDER_ORDER", "").split(",")
             if name.strip()]
    pool: list[Provider] = []
    for name in order:
        prefix = f"LLM_{name.upper()}_"
        base_url = os.environ.get(f"{prefix}BASE_URL", "")
        model_name = os.environ.get(f"{prefix}MODEL", "")
        if not base_url or not model_name:
            continue  # провайдер без LLM_<ИМЯ>_* легально пропускается
        api_key = os.environ.get(f"{prefix}API_KEY", "") or "none"
        client = AsyncOpenAI(
            base_url=base_url,
            api_key=api_key,
            http_client=httpx.AsyncClient(trust_env=False, timeout=180),
        )
        if name == "cloud" and os.environ.get("ANONYMIZE_CLOUD", "1").strip() != "0":
            from inference.anonymizer import MaskedAsyncOpenAI
            client = MaskedAsyncOpenAI(client)
        pool.append(Provider(name=name, model=model_name, client=client))
    if not pool:
        raise SystemExit(
            "пул провайдеров пуст: задайте LLM_<ИМЯ>_BASE_URL и LLM_<ИМЯ>_MODEL в .env")
    PROVIDERS.clear()
    # мутируем на месте: импортёры держат ссылку на этот список
    PROVIDERS.extend(pool)
    return PROVIDERS


def enabled() -> bool:
    """Пул собран: есть хотя бы один провайдер."""
    return bool(PROVIDERS)


def resolve(trace_id: str, agent_id: str = "") -> Provider:
    """Провайдер хода: sticky по trace_id, без решения — первый живой."""
    sticky_name = TRACE_PROVIDERS.get(trace_id)
    if sticky_name:
        for provider in PROVIDERS:
            if provider.name == sticky_name:
                return provider
    for provider in PROVIDERS:
        if provider.live():
            if trace_id:
                TRACE_PROVIDERS[trace_id] = provider.name
            return provider
    # все в кулдауне: run() поднимет честную ошибку последнего
    return PROVIDERS[0]


def _classify_with_model_sync(message: str) -> str:
    """Выполнить async-классификатор малой модели из синхронного кода.

    Внутри уже запущенного event loop (FastAPI/оркестратор) корутина
    выполняется в отдельном потоке, чтобы не падать на вложенном asyncio.run.
    """
    from inference import router

    def _worker() -> str:
        """Запустить промпт-классификацию в собственном event loop потока."""
        return asyncio.run(router.classify_with_model(message))

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(router.classify_with_model(message))
    with ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(_worker).result()


def _degrade_mode() -> str:
    """Текущий режим деградации пула: ok|local_only|cloud_only|none.

    Без модуля degrade или при ошибке пробы считаем штатный режим ok.
    """
    try:
        from inference import degrade

        return degrade.check(PROVIDERS)["mode"]
    except Exception:  # noqa: BLE001 — диагностика не должна ломать ход
        return "ok"


def route_turn(trace_id: str, message: str) -> str:
    """Определить трек хода и приклеить его к провайдеру (sticky по trace_id).

    ROUTING_MODE=off — пул работает по порядку, трек не определяется.
    ROUTING_MODE=rule — таблица правил, ROUTING_MODE=prompt — малая модель.
    simple_read/kb/action → провайдер local, complex → cloud; если провайдера
    нужного имени нет в пуле, ход остаётся на обычном resolve().
    Режим деградации переопределяет трек: cloud_only — всё в cloud
    (через анонимайзер), local_only — всё в local.
    """
    mode = os.environ.get("ROUTING_MODE", "off").strip().lower()
    if mode not in ("rule", "prompt"):
        return ""
    from inference import router

    if trace_id and trace_id in TRACE_TRACKS:
        return TRACE_TRACKS[trace_id]
    if mode == "prompt":
        track = _classify_with_model_sync(message)
    else:
        track = router.classify(message)
    if track not in router.TRACKS:
        return ""
    if trace_id:
        TRACE_TRACKS[trace_id] = track
        degrade_mode = _degrade_mode()
        if degrade_mode == "cloud_only":
            provider_name = "cloud"
        elif degrade_mode == "local_only":
            provider_name = "local"
        else:
            provider_name = "cloud" if track == "complex" else "local"
        if any(provider.name == provider_name for provider in PROVIDERS):
            TRACE_PROVIDERS[trace_id] = provider_name
    return track

def version_of(provider: Provider) -> str:
    """Версия модельного слоя для провайдера (выпуск: из versions.json)."""
    try:
        data = json.loads((ROOT / "versions.json").read_text(encoding="utf-8"))
        release = data.get("releases", {}).get(data.get("current", ""), {})
        if release.get("provider", {}).get("name") == provider.name:
            return data.get("current", "")
    except (OSError, ValueError):
        pass
    return ""


def _retryable(exc: Exception) -> bool:
    """Ретраим только 429/5xx/таймаут/сетевую ошибку; 400/401/403 — ошибка вызова."""
    if isinstance(exc, APIStatusError):
        return exc.status_code == 429 or exc.status_code >= 500
    return isinstance(exc, (APITimeoutError, APIConnectionError,
                            httpx.TimeoutException, httpx.TransportError))


async def run(agent, run_input, *, trace_id: str = "", agent_id: str = "") -> tuple[Any, Provider]:
    """Прогон агента через пул: 429/5xx/таймаут — кулдаун и следующий провайдер.

    Модель провайдера подставляется на копии агента (dataclasses.replace);
    фактический провайдер приклеивается к trace_id — sticky-ход.
    """
    from agents import Runner
    from agents.models.openai_chatcompletions import OpenAIChatCompletionsModel

    first = resolve(trace_id, agent_id)
    candidates = [first] + \
        [provider for provider in PROVIDERS if provider is not first]
    allowed_by_mode = {
        "ok": {"local", "cloud"},
        "local_only": {"local"},
        "cloud_only": {"cloud"},
        "none": set(),
    }
    allowed_names = allowed_by_mode.get(_degrade_mode(), {"local", "cloud"})
    candidates = [provider for provider in candidates if provider.name in allowed_names]
    last_error: Exception | None = None
    for provider in candidates:
        if not provider.live():
            continue
        chat_model = OpenAIChatCompletionsModel(model=provider.model,
                                                openai_client=provider.client)
        agent_on_provider = replace(agent, model=chat_model)
        try:
            runner_output = await Runner.run(agent_on_provider, run_input)
        except Exception as exc:  # noqa: BLE001 — классифицируем в _retryable
            if not _retryable(exc):
                raise
            provider.cool_down()
            last_error = exc
            continue
        if trace_id:
            TRACE_PROVIDERS[trace_id] = provider.name
        return runner_output, provider
    if last_error is not None:
        raise last_error
    raise RuntimeError("пул провайдеров пуст или весь в кулдауне")
