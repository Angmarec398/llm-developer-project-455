# AI-чат банковского приложения на локальной модели

[![hexlet-check](https://github.com/Angmarec398/llm-developer-project-455/actions/workflows/hexlet-check.yml/badge.svg)](https://github.com/Angmarec398/llm-developer-project-455/actions)

Агентный чат банка с гибридным модельным слоем: массовые запросы
(`simple_read`, `kb`, `action`) обслуживает локальная модель, сложные (`complex`) —
облачная через анонимайзер PII, при отказе провайдера включается управляемая
деградация. Проект пройден по шагам 1–11 и принят в конфигурации local-first на
версии `v0.4`.

Учебный проект Хекслета: https://ru.hexlet.io/programs/llm-developer

## Что реализовано

- пул провайдеров `local`/`cloud` с переключением и fallback;
- eval-батарея из 9 сценариев, пороги от облачного baseline и гейт `make gate`;
- guided decoding и адаптация промптов;
- датасет дообучения (`data/finetune/`: `dataset.jsonl`, `heldout.jsonl`, `stats.json`);
- выпуск версий `v0.1`–`v0.4` с git-тегами, sha256 GGUF и откатом;
- маршрутизация `ROUTING_MODE=prompt`, анонимизация PII на транспорте облака;
- режимы деградации `ok` / `local_only` / `cloud_only` / `none`;
- экономика диалога, TCO и break-even;
- отчёт приёмки с чек-листом и ссылками на артефакты.

## Стек

- Python 3.12, FastAPI/uvicorn, MCP, openai-agents;
- Postgres + pgvector (Docker Compose);
- локальный сервер модели (LM Studio / OpenAI-совместимый API) и облачный провайдер
  (OpenRouter);
- PDP Dogwood и сервис guardrail из контура проекта.

## Установка и запуск

Полная инструкция по подъёму контура с нуля — в [docs/README.md](docs/README.md).

Кратко:

```bash
git clone https://github.com/Angmarec398/llm-developer-project-455.git
cd llm-developer-project-455
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt   # Windows: .venv\Scripts\pip.exe
cp .env.example .env                        # заполнить провайдеров; .env не коммитится
make infra                                  # Postgres + pgvector
make setup                                  # зависимости + миграции + seed
```

Затем в отдельных терминалах (подробности и Windows-особенности — в
[docs/README.md](docs/README.md)):

```bash
make stand       # стенд :8100: issuer, read-MCP, моки банка, веб-чат
make pdp         # PDP :9100
make guardrail   # guardrail :8300
make actions     # action-MCP :8220
make api         # backend :8000
python tests/smoke.py 0   # контур жив
```

Принятая конфигурация модельного слоя (`v0.4`): `LLM_PROVIDER_ORDER=local,cloud`,
`ROUTING_MODE=prompt`, `ANONYMIZE_CLOUD=1`; значения по умолчанию без секретов —
в `.env.example`. Реальный `.env` в репозиторий не входит.

## Проверки

```bash
python tests/smoke.py          # все группы 0–13, без живой модели
make gate                      # батарея + сверка с evals/thresholds.json
make verify                    # версия из versions.json отвечает и модель та же
python scripts/run_scenarios.py  # 12 диалоговых сценариев (нужна живая модель)
python -m evals.pii_check      # кейсы маскирования PII
```

## Артефакты проекта

- [docs/acceptance.md](docs/acceptance.md) — отчёт приёмки и чек-лист;
- [docs/README.md](docs/README.md) — запуск контура с нуля и группы smoke;
- [docs/benchmarks.md](docs/benchmarks.md) — замеры локального стека и облака;
- [docs/economics.md](docs/economics.md) — стоимость диалога и break-even;
- [docs/versions.md](docs/versions.md) и [versions.json](versions.json) — версии и прогоны;
- [docs/modes.md](docs/modes.md) — контракт режимов деградации;
- [docs/adr/](docs/adr/) — архитектурные решения по шагам;
- [evals/thresholds.json](evals/thresholds.json), [evals/scenarios/](evals/scenarios/),
  [evals/pii_cases.json](evals/pii_cases.json) — батарея, пороги и кейсы PII;
- [data/finetune/](data/finetune/) — датасет дообучения;
- [runs/](runs/) — история прогонов батареи и замеров, включая красные прогоны.

---

<details>
<summary>Автоматические тесты Хекслета</summary>

Тесты запускаются на каждый коммит. За запуск отвечает файл `.github/workflows/hexlet-check.yml` — не удаляйте и не переименовывайте ни его, ни репозиторий.

</details>

## О Хекслете

[Хекслет](https://ru.hexlet.io/) — школа программирования: авторские программы с практикой, поддержкой наставников и реальными проектами, которые остаются в резюме. Этот репозиторий — один из таких проектов.
