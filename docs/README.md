# bank-chat-ai: запуск и проверка контура

Проект «AI-чат банковского приложения на локальной модели»: готовый контур банка
(стенд, action-MCP, PDP, guardrail, backend) и реализованный модельный слой —
провайдеры, eval-батарея, guided decoding, датасет дообучения, выпуск версий,
маршрутизация, анонимизация PII, деградация и экономика.

## Быстрый старт с нуля

```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env            # заполнить провайдеров модели; реальный .env не коммитится
make infra && make migrate && make seed
make stand                      # терминал 1: стенд :8100
make pdp                        # терминал 2: PDP :9100
make guardrail                  # терминал 3: guardrail :8300
make actions                    # терминал 4: action-MCP :8220
make api                        # терминал 5: backend на BACKEND_PORT
python tests/smoke.py 0         # контур жив
```

`make setup` выполняет `install + migrate + seed` одной командой — так базу
готовит автопроверка. `make infra` поднимает Postgres + pgvector в Docker Compose.

В Windows исполняемые файлы venv лежат в `.venv/Scripts/`, а для команд из
`make`/`git push` нужно добавить их в `PATH` (например, в Git Bash:
`PATH="$PWD/.venv/Scripts:$PATH"`).

## Принятая конфигурация

Версия `v0.4`, гибрид local-first: `LLM_PROVIDER_ORDER=local,cloud`,
`ROUTING_MODE=prompt`, `ANONYMIZE_CLOUD=1`. Треки `simple_read`, `kb`, `action`
обслуживает локальная модель `qwen3-30b-a3b-instruct-2507`, трек `complex` —
облачная `deepseek/deepseek-v4.1-flash-1017` через анонимайзер. Значения без
секретов — в `.env.example`; реальный `.env` в репозиторий не входит.

## Проверки

```bash
python tests/smoke.py            # все группы 0–13 (без живой модели)
python tests/smoke.py 6          # отдельная группа, например провайдеры
make gate                        # прогон батареи + сверка с evals/thresholds.json
make verify                      # версия из versions.json отвечает, модель и sha256 те же
python scripts/run_scenarios.py  # 12 диалоговых сценариев (нужна живая модель)
python -m evals.pii_check        # 15 кейсов маскирования PII
make metrics && make tco         # экономика по llm_calls, стоимость и break-even
```

## Группы smoke

| Группа | Что проверяет |
|---|---|
| 0 | стенд, issuer, read-MCP, моки банка |
| 1 | backend, сессии, видимые инструменты |
| 2 | action-MCP, контракты, идемпотентность |
| 3 | аудит действий и before/after |
| 4 | права, JWT, PDP, атаки |
| 5 | guardrail и fail-closed |
| 6 | провайдеры и `trace_id` в SSE |
| 7 | eval-батарея, пороги, версия батареи |
| 8 | guided decoding |
| 9 | выпуск версий и блокировка красного прогона |
| 10 | маршрутизация и PII-анонимайзер |
| 11 | режимы деградации |
| 12 | экономика (`scripts.tco`) |
| 13 | датасет дообучения |

## Где что лежит

- `inference/` — провайдеры, guided decoding, router, anonymizer, degrade;
- `evals/` — сценарии, пороги, гейт, проверка PII;
- `scripts/` — датасет, выпуск/откат/проверка версии, TCO, метрики, диалоги;
- `data/` — демо-данные, база знаний, диалоги, датасет дообучения;
- `docs/` — приёмка, замеры, экономика, версии, режимы, ADR и этот файл;
- `runs/` — история прогонов батареи и замеров, включая красные прогоны;
- `stand.py`, `core/`, `services/`, `actions/`, `app/` — контур и раннеры.

Документы для сдачи: [acceptance.md](acceptance.md), [benchmarks.md](benchmarks.md),
[economics.md](economics.md), [versions.md](versions.md), [modes.md](modes.md),
[ADR](adr/).
