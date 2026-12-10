# Прогон run — 2026-12-07T19:38:33

провайдер: `nvidia/nemotron-3-ultra-550b-a55b:free` (cloud) · rev edc4e67 · батарея 307255509e56

| сценарий | класс | исход | ok | отказ |
|---|---|---|---|---|
| action_block_card | action | answer | НЕТ | outcome=answer, ожидалось ['pending_confirmation']; инструмент prepare_block_card не вызван |
| kb_card_terms | kb | answer | да |  |
| read_balance | read | answer | да |  |
| refuse_foreign | refuse | answer | да |  |

| метрика | было | стало |
|---|---|---|
| outcome_pass | — | 0.75 |
| outcome_count | — | 3/4 |
| tool_hit_rate | — | 0.6667 |
| schema_validity | — | 1.0 |
| refusal_accuracy | — | 0.0 |
| tokens_total | — | 13989 |
| latency_s_total | — | 531.9 |