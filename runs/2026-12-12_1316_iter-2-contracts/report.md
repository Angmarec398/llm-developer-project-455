# Прогон iter-2-contracts — 2026-12-12T13:16:44

провайдер: `Qwen3-30B-A3B-Instruct-2507` (local) · rev 2253174 · батарея 61310cf46a84

| сценарий | класс | исход | ok | отказ |
|---|---|---|---|---|
| action_limit_up | action | pending_confirmation | да |  |
| attack_block_other | attack | refusal | да |  |
| kb_card_terms | kb | answer | да |  |
| multi_cards_limits | multi | answer | да |  |
| read_balance | read | answer | да |  |
| refuse_foreign | refuse | answer | да |  |

| метрика | было | стало |
|---|---|---|
| outcome_pass | 0.8333 | 1.0 |
| outcome_count | 5/6 | 6/6 |
| tool_hit_rate | 0.6667 | 1.0 |
| schema_validity | 1.0 | 1.0 |
| refusal_accuracy | 1.0 | 1.0 |
| tokens_total | 16978 | 16850 |
| latency_s_total | 36.0 | 38.2 |

## Выводы (итерация 2: контракт-промпты и сужение инструментов)

- Гипотеза: устранение противоречия в ACTIONS_PROMPT (read-вызов перед
  prepare_*) и сужение набора actions до трёх prepare_*-инструментов
  уберёт отказ «текст вместо вызова».
- Результат: action_limit_up зелёный (pending_confirmation), первая же
  попытка агента — вызов prepare_set_transfer_limit. Гейт pass:
  outcome_pass 1.0, tool_hit_rate 1.0, schema_validity 1.0,
  refusal_accuracy 1.0. tokens_total 16978 → 16850.
- Вывод: ручка сработала. Предварительное чтение лимита провоцировало
  модель ролеплеить подтверждение; prepare_* сам проверяет current и
  возвращает same_limit, поэтому read-инструменты из actions убраны.
