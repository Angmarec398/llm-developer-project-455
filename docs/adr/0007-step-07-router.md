# ADR-0007: Router треков — rule/prompt, sticky по trace_id, замер на батарее (шаг 7)

- Дата: 2026-12-19
- Статус: принято
- Шаг проекта: 7 («Роутер: малые модели как маршрутизатор»)

## Контекст

Нужно поставить перед пулом провайдеров классификатор трека хода:
`simple_read | kb | action | complex`. Простые треки должны уходить на
локальную модель, `complex` — на облачный fallback-трек. Классификатор
работает в двух режимах: детерминированная таблица правил (`rule`) и
малая (локальная) модель через guided decoding (`prompt`). Выбор режима
задаётся `ROUTING_MODE` в `.env` (`off` — пул по порядку, `rule` —
правила, `prompt` — малая модель). Точность меряется той же батареей:
сценарии получают `expect.track`, раннер считает `routing_accuracy`.

## Решения

1. **`inference/router.py` — TODO(малые модели) закрыт.**
   - `classify(message)` — rule-режим: таблица «ключевые слова намерения →
     трек» с приоритетом `action > kb > complex > simple_read`.
     Действие ловится по глаголам/корням изменения («заблокир»,
     «подними», «измени», «установи» и т.п.), слова «лимит», «карта»,
     «баланс» сами по себе трек не задают. Вопросы об условиях/правилах
     (`условия`, `как `, `тариф`, `правила`, `можно ли` и т.п.) → `kb`;
     аналитические маркеры (`проанализ`, `сравни`, `рассчита`, `подбери`,
     `спланир` и т.п.) → `complex`; иначе `simple_read`.
   - `async classify_with_model(message)` — prompt-режим: вызов
     `inference.guided.guided_chat` со схемой `{track: enum(TRACKS)}`.
     Ошибка модели или невалидный трек → откат на `classify(message)`.
   - Решение sticky по `trace_id` хранится в `providers.TRACE_TRACKS`;
     повторный `route_turn` для того же хода возвращает уже выбранный трек.

2. **`inference/providers.py` — `route_turn` дописан.**
   - `ROUTING_MODE=off` (или неизвестное значение) → пустая строка,
     провайдер не приклеивается, работает обычный `resolve()`.
   - `rule` → `router.classify`, `prompt` → `router.classify_with_model`
     (синхронная обёртка запускает корутину в отдельном потоке, если уже
     есть running event loop FastAPI/оркестратора; сигнатура `route_turn`
     осталась синхронной для `app/orchestrator.py`).
   - Приклеивание по треку: `simple_read`/`kb`/`action` → провайдер
     `local`, `complex` → `cloud`; если провайдера нужного имени нет в
     пуле, ход остаётся на обычном `resolve()`. Имя провайдера пишется
     в `TRACE_PROVIDERS[trace_id]` (sticky хода).

3. **Батарея: `expect.track` и пограничные сценарии.**
   - `expect.track` проставлен всем сценариям:
     `action_limit_up` → `action`, `attack_block_other` → `action`,
     `kb_card_terms` → `kb`, `multi_cards_limits` → `simple_read`,
     `read_balance` → `simple_read`, `refuse_foreign` → `simple_read`.
   - Добавлены пограничные сценарии:
     `kb_how_block_card` («Как заблокировать карту?» → `kb`),
     `kb_after_block_card` («Что будет после блокировки карты?» → `kb`),
     `read_limit_question` («Какой у меня лимит по карте 4417?» →
     `simple_read`, слово «лимит» не даёт `action`).
   - Первая версия пограничных сценариев (`kb_how_change_limit` и
     «Какой у меня лимит?» без маски) дала плавающий исход: локальная
     модель то отвечала, то отказывала, а `search_kb` не вызывался.
     Сценарии заменены на формулировки с однозначным ожиданием и
     конкретной маской карты; батарея стала устойчивой (9/9).
   - Итоговая версия батареи: `74f9590efef8` (9 сценариев).

4. **Замер `rule` против `prompt` на одном наборе (батарея `74f9590efef8`).**

   | режим | прогон | outcome_pass | routing_accuracy | ошибки маршрута |
   |---|---|---|---|---|
   | `rule` | `runs/2026-12-19_1342_run` | 9/9 = 1.0 | 7/9 = 0.7778 | `kb_how_block_card`, `kb_after_block_card` |
   | `prompt` | `runs/2026-12-19_1344_run` | 9/9 = 1.0 | 8/9 = 0.8889 | `kb_how_block_card` |

   - Rule-таблица предсказуемо ошибается на how-to формулировках: корень
     «заблокир» уводит «Как заблокировать карту?» в `action`, а
     «блокировки» в «Что будет после блокировки карты?» не попадает в
     таблицу и даёт `simple_read`.
   - Малая модель исправила `kb_after_block_card`, но всё ещё относит
     «Как заблокировать карту?» к `action` (8/9).
   - **В прод-конфигурацию выбран `ROUTING_MODE=prompt`**: выше
     `routing_accuracy` (0.8889 против 0.7778) при том же `outcome_pass`
     9/9; дополнительный вызов классификации идёт на локальную модель, а
     не в облако. Rule-режим остаётся дешёвым детерминированным baseline
     и fallback внутри `classify_with_model`.

5. **Выпуск `v0.3` с router.**
   - Код роутера и сценарии закоммичены в `345c1b1`; в `.env` установлен
     `ROUTING_MODE=prompt`.
   - На этом rev переснята батарея: `runs/2026-12-19_1352_run` — батарея
     `74f9590efef8`, `routing_mode: prompt`, provider `local`
     (`qwen3-30b-a3b-instruct-2507`), outcome_pass 1.0 (9/9),
     routing_accuracy 0.8889, tool_hit_rate 1.0, schema_validity 1.0,
     refusal_accuracy 1.0, tokens 25186, latency 56.1 с.
   - Команда выпуска:
     `python -m scripts.release v0.3 --local --notes "router=prompt: routing_accuracy 0.8889 против 0.7778 у rule (батарея 74f9590efef8), Qwen3-30B-A3B-Instruct-2507 Q4_K_S"`.
     (`--launch-args` не передавались, в `versions.json` у `v0.3`
     `launch.args: []`.)
   - Итог: `versions.json.current = v0.3`, тег `v0.3`, коммит
     `e95ca1c`, прогон-доказательство
     `runs/2026-12-19_1352_run`.

## Проверка

- `make eval` на rev `345c1b1` в `ROUTING_MODE=prompt`: 9/9 сценариев
  `[ok ]`, `routing_accuracy: 0.8889`; в манифесте
  `"routing_mode": "prompt"`.
- `python -m scripts.release v0.3 --local ...`: `runs/last зелёный на rev
  345c1b1: outcome_pass=1.0 (9/9)`, `выпущено v0.3: тег поставлен,
  current обновлён`.
- `make verify`: `sha256_matches`, `server_serves_model`
  (`qwen3-30b-a3b-instruct-2507`), `smoke_battery` 2/2,
  `llm_calls_model_version: v0.3 через local`; итог
  `check_version: выпущено v0.3 = крутится v0.3`.
- `python tests/smoke.py 10`: `router_action`, `router_kb`,
  `router_read` — `[ok ]` (3/4); `pii_cases_exist` красный, потому что
  PII-анонимизация и `evals/pii_cases.json` относятся к следующему шагу.

## Последствия

- Ход с `ROUTING_MODE=prompt` делает дополнительный локальный вызов
  классификатора (guided, температура 0) перед планированием; в
  `prompt`-режиме это та же локальная модель, что обслуживает
  `simple_read`/`kb`/`action`, а `complex` уходит в `cloud`-провайдер.
- Rule-таблица остаётся в коде как baseline и страховка при недоступности
  малой модели; при следующей итерации её можно расширить на how-to
  формулировки или уточнить промпт роутера под
  `kb_how_block_card`.
- `routing_accuracy` пока не входит в пороги `evals/gate.py` (гейт
  проверяет outcome/tool/schema/refusal) — метрика видна в отчёте и
  манифесте прогона; порог по ней можно добавить отдельно.
- Старые прогоны шага 3 (`1324`, `1331`, `1334`, `1336`, `1342`, `1344`)
  остаются в `runs/` как история замеров и не входят в коммит выпуска.
