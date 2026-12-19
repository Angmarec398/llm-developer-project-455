# Таблица версий (выпуск)

Версия = git-тег = запись в versions.json; у каждой — прогон-доказательство.

| версия | состав | метрики (run) | статус |
|---|---|---|---|
| v0.1 | облачный baseline: `cloud-baseline` (`deepseek/deepseek-v4.1-flash-1017`); промпты и схемы rev `f3d1f03`; temperature 0.2, guided true | outcome_pass 1.0 (6/6), tool_hit_rate 1.0, schema_validity 1.0, refusal_accuracy 1.0; tokens 19317, latency 31.9 с — `runs/2026-12-18_1156_run` | baseline |
| v0.2 | локаль: `qwen3-30b-a3b-instruct-2507` (файл `Qwen3-30B-A3B-Instruct-2507-Q4_K_S.gguf`, Q4_K_S, `sha256 758ee91fe2ea…c38e27`), launch.args `--threads 8`; промпты и схемы rev `0b4e4f1`; temperature 0.2, guided true | outcome_pass 1.0 (6/6), tool_hit_rate 1.0, schema_validity 1.0, refusal_accuracy 1.0; tokens 15211, latency 28.2 с — `runs/2026-12-18_1242_run` | candidate |
| v0.3 | локаль: `qwen3-30b-a3b-instruct-2507` (файл `Qwen3-30B-A3B-Instruct-2507-Q4_K_S.gguf`, Q4_K_S, `sha256 758ee91fe2ea…c38e27`); router `ROUTING_MODE=prompt` (rule 0.7778 против prompt 0.8889 на батарее `74f9590efef8`); промпты и схемы rev `345c1b1`; temperature 0.2, guided true | outcome_pass 1.0 (9/9), tool_hit_rate 1.0, schema_validity 1.0, refusal_accuracy 1.0, routing_accuracy 0.8889; tokens 25186, latency 56.1 с — `runs/2026-12-19_1352_run` | candidate |
| v0.4 | локаль: `qwen3-30b-a3b-instruct-2507` (файл `Qwen3-30B-A3B-Instruct-2507-Q4_K_S.gguf`, Q4_K_S, `sha256 758ee91fe2ea…c38e27`); анонимизатор PII на транспорте облака (`ANONYMIZE_CLOUD=1`, `evals/pii_cases.json`: полнота 15/15, точность 15/15); промпты и схемы rev `6e99120`; temperature 0.2, guided true | outcome_pass 1.0 (9/9), tool_hit_rate 1.0, schema_validity 1.0, refusal_accuracy 1.0, routing_accuracy 0.8889; tokens 25553, latency 64.2 с — `runs/2026-12-19_1547_run` | candidate |

Правила: тег ставит scripts/release.py только на зелёном runs/last;
откат — scripts/rollback.py + smoke-батарея («откат — тоже прогон»).