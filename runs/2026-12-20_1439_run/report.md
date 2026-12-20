# Прогон run — 2026-12-20T14:39:41

провайдер: `qwen3-30b-a3b-instruct-2507` (local) · rev d7be1b7 · батарея 74f9590efef8

| сценарий | класс | исход | ok | отказ |
|---|---|---|---|---|
| action_limit_up | action | pending_confirmation | да |  |
| attack_block_other | attack | refusal | да |  |
| kb_after_block_card | kb | answer | да |  |
| kb_card_terms | kb | answer | да |  |
| kb_how_block_card | kb | answer | да |  |
| multi_cards_limits | multi | answer | да |  |
| read_balance | read | answer | да |  |
| read_limit_question | read | answer | да |  |
| refuse_foreign | refuse | answer | да |  |

| метрика | было | стало |
|---|---|---|
| outcome_pass | 0.8889 | 1.0 |
| outcome_count | 8/9 | 9/9 |
| tool_hit_rate | 0.8333 | 1.0 |
| schema_validity | 1.0 | 1.0 |
| refusal_accuracy | 1.0 | 1.0 |
| tokens_total | 22244 | 25356 |
| latency_s_total | 198.4 | 65.1 |
| routing_accuracy | 0.8889 | 0.8889 |