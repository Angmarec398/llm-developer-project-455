# ADR-0006: Выпуск модельного слоя — версии, тег на зелёном прогоне, откат (шаг 6)

- Дата: 2026-12-18
- Статус: принято
- Шаг проекта: 6 («Выпуск модели как продукта»)

## Контекст

Модельный слой нужно версионировать целиком: версия = git-тег = запись в
`versions.json` (модель + sha256 GGUF вне git + промпты/схемы на rev +
параметры инференса + прогон-доказательство). Тег ставится только на
зелёном `runs/last` текущего rev; откат — тоже прогон (переключение
`current` + подтверждение smoke-батареей). После шага `versions.json`
отвечает на вопрос «что сейчас крутит», а `check_version.py` — на вопрос
«крутится ли то, что выпущено». Локальная модель (Qwen3-30B-A3B-Instruct-2507,
Q4_K_S) обслуживается LM Studio на MacBook, контур работает на Windows и
обращается к ней по сети (`LLM_LOCAL_BASE_URL=http://172.20.90.26:1234/v1`).

## Решения

1. **`scripts/release.py` — TODO(выпуск) закрыты.**
   - `run_is_green_and_current()` читает `runs/last/manifest.json` и
     `metrics.json`, проверяет: файлы существуют и читаются, `git_rev`
     манифеста равен HEAD, в метриках есть `outcome_pass`, вызов
     `evals.gate.check_thresholds(RUNS_LAST)` вернул `pass`. При отказе
     возвращает причину с действием («перезапустите батарею: make eval»).
   - `sha256_of()` считает sha256 файла кусками по 1 МиБ (GGUF ~17 ГБ).
   - Импортирован `check_thresholds` из `evals.gate`.
   - Проверка: `python tests/smoke.py 9` — 4/4 зелёные.

2. **Выпуск `v0.1` — облачный baseline.**
   - Порядок: закоммитить код, `make eval` на облачном пуле
     (`LLM_PROVIDER_ORDER=cloud`), сразу `release.py`.
   - `v0.1`: `current` → `v0.1`, тег `v0.1`, `model: cloud-baseline`
     (`deepseek/deepseek-v4.1-flash-1017`), `status: baseline`, rev
     `f3d1f03`, прогон-доказательство `runs/2026-12-18_1156_run` (6/6,
     все метрики 1.0, tokens 19317, latency 31.9 с).
   - Демо блокировки: уменьшение `outcome_pass` до 0.5 в
     `runs/last/metrics.json` → релиз отказан
     («runs/last красный по гейту… тег не ставится»), затем `make eval`
     восстанавливает прогон.
   - Первая попытка выпуска оказалась с локальным прогоном-доказательством
     (в `.env` был порядок `local,cloud`, а `release.py` сверяет
     локальность прогона только для `--local`). Локальные коммиты/теги
     перевыпущены начисто (backup-ветки и `git reset --hard` до `f3d1f03`)
     на чистом облачном прогоне.

3. **Выпуск `v0.2` — локальная модель с адаптацией шага 4.**
   - В `.env`: `LLM_PROVIDER_ORDER=local,cloud`; перезапуск api;
     `make eval` → 6/6, в манифесте `provider.name=local`.
   - Имя локальной модели выставлено **точно как в `/v1/models`**:
     `qwen3-30b-a3b-instruct-2507` (LM Studio отдаёт id в нижнем
     регистре; первая попытка с `Qwen3-30B-A3B-Instruct-2507` дала
     красный `server_serves_model`, поэтому `v0.2` перевыпущен после
     сброса до `v0.1`-коммита).
   - Команда выпуска: `python -m scripts.release v0.2 --local
     --launch-args="--threads 8" --status candidate --notes "... Q4_K_S ..."`.
   - `v0.2`: текущая версия, тег `v0.2`, model
     `qwen3-30b-a3b-instruct-2507`, файл
     `Qwen3-30B-A3B-Instruct-2507-Q4_K_S.gguf`, `sha256
     758ee91fe2ea5f1e925c9fb07a9ce8327feab6c9d63e011a948fca5fa7c38e27`,
     bytes `17456009632`, `launch.args: ["--threads", "8"]`,
     `provider.name: local`, `status: candidate`, rev `0b4e4f1`, прогон
     `runs/2026-12-18_1242_run` (6/6, все метрики 1.0, tokens 15211,
     latency 28.2 с).
   - `LLM_LOCAL_MODEL_PATH` указывает на Windows-копию того же GGUF в
     `C:\Users\Algis\.lmstudio\models\unsloth\Qwen3-30B-A3B-Instruct-2507-GGUF\`:
     она нужна только для подсчёта/сверки sha256 и проверки наличия файла
     в `launch_local.py`; инференс по-прежнему идёт на Mac.

4. **Исправление шаблона: `scripts/launch_local.py` не загружал `.env`.**
   Скрипт не импортировал `core.config`, поэтому в обычной оболочке брал
   дефолт `LLM_LOCAL_STACK=llama.cpp` и пытался запустить `llama-server`
   на Windows (`FileNotFoundError`). Добавлен импорт
   `from core import config` (как в `release.py`/`check_version.py`):
   скрипт увидел `LLM_LOCAL_STACK=lmstudio`, напечатал подсказку с путём
   к GGUF и не пытался поднимать сервер локально.

5. **`docs/versions.md`.** Заполнена таблица «версия × состав × метрики ×
   статус»: `v0.1` (baseline) и `v0.2` (candidate) с rev, составом,
   метриками и ссылками на `runs/`.

6. **Демо отката.**
   - Windows-копия GGUF переименована в `.orig`, на её месте создан
     маленький файл с другим содержимым → `make verify` красный по
     `sha256_matches` (`check_version: 1 падений — версия не подтверждена`).
   - `python -m scripts.rollback v0.1`: `current` v0.2 → v0.1, коммит
     `rollback v0.2 → v0.1`, smoke-батарея подтвердила откат (2/2).
     Оригинальный GGUF возвращён на место.
   - После перезапуска api с `LLM_PROVIDER_ORDER=cloud,local` повторный
     `make verify` зелёный для `v0.1` (smoke-батарея +
     `llm_calls.model_version: v0.1 через cloud`).
   - Для финального состояния выполнен возврат `rollback v0.2` (коммит
     `rollback v0.1 → v0.2`), api перезапущен с `local,cloud`, `make
     verify` снова зелёный по всем четырём пунктам. Оба перехода
     записаны в `_rollbacks`.

## Проверка

- `python tests/smoke.py 9` — 4/4 зелёные (`versions_schema`,
  `release_gate_talks`, `release_blocks_red_run`, `sha256_deterministic`).
- `git tag`: `v0.1`, `v0.2`; `versions.json`: `current: v0.2`, у каждой
  версии есть `run` в `runs/`.
- `make verify` на `v0.2`: `sha256_matches`, `server_serves_model`
  (`/v1/models` отдаёт `qwen3-30b-a3b-instruct-2507`), `smoke_battery`
  2/2, `llm_calls_model_version: v0.2 через local`; итог
  `check_version: выпущено v0.2 = крутится v0.2`.
- Подмена GGUF → `verify` красный по `sha256_matches`; откат на `v0.1`
  и возврат на `v0.2` подтверждены smoke-батареей, после перезапуска api
  с нужным порядком провайдеров `make verify` зелёный.

## Последствия

- `versions.json` отвечает «что выпущено/что сейчас крутит», теги
  `v0.1`/`v0.2` соответствуют записям релизов, у каждой версии есть
  прогон-доказательство в `runs/`; коммит выпуска сдвигает HEAD, поэтому
  перед следующим выпуском батарея прогоняется заново.
- Контроль рантайма после подъёма: `/health` + `/v1/models` →
  `make verify` (`check_version`), включая `llm_calls.model_version ==
  current`; дашборды/алерты не нужны.
- Для локальной версии на удалённом LM Studio Windows должен иметь
  читаемую копию того же GGUF по `LLM_LOCAL_MODEL_PATH` — иначе sha256
  не посчитать; путь в `versions.json` машинозависимый.
- Необязательная задача 6 (выпуск третьей версии с другой моделью/квантом)
  не выполнялась.
