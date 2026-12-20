"""Отчёт по рантайму: llm_calls за период — латентность, токены, стоимость.

    python -m scripts.metrics_report                  # за последние сутки
    python -m scripts.metrics_report --hours 168      # за неделю
    python -m scripts.metrics_report --server http://127.0.0.1:8081
                                      # + живые счётчики llama-server

Стоимость: облако — цены из .env (LLM_CLOUD_PRICE_IN/OUT), локаль —
оценка владения (LLM_LOCAL_RUB_PER_1M, электричество+амортизация).
Это отчёт по факту: числа берутся из llm_calls, не из модели.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import db  # noqa: E402


def _percentile(values: list[float], p: int) -> float:
    ordered = sorted(values)
    return ordered[int(p / 100 * (len(ordered) - 1))] if ordered else 0.0


def report(hours: int) -> None:
    """Агрегаты llm_calls за последние hours часов: латентность, токены, стоимость."""
    cloud_in_price = float(os.environ.get("LLM_CLOUD_PRICE_IN_RUB_PER_1M", "60"))
    cloud_out_price = float(os.environ.get("LLM_CLOUD_PRICE_OUT_RUB_PER_1M", "180"))
    local_price = float(os.environ.get("LLM_LOCAL_RUB_PER_1M", "2"))

    provider_stats = db.fetchall(
        "select provider, model, count(*) as calls,"
        " coalesce(sum(input_tokens), 0) as input_tokens,"
        " coalesce(sum(output_tokens), 0) as output_tokens,"
        " array_agg(latency_ms) filter (where latency_ms is not null) as latencies"
        " from llm_calls"
        " where ts >= now() - (%s * interval '1 hour')"
        " group by provider, model"
        " order by provider, model",
        (hours,),
    )
    print(f"\nllm_calls за последние {hours} ч:")
    if not provider_stats:
        print("  записей нет")
        return
    print("провайдер   модель                        вызовов     вход    выход"
          "   p50 мс   p95 мс        ₽")
    total_calls = 0
    total_input_tokens = 0
    total_output_tokens = 0
    total_cost = 0.0
    for stats in provider_stats:
        provider_name = stats["provider"]
        model_name = str(stats["model"] or "-")
        input_tokens = int(stats["input_tokens"])
        output_tokens = int(stats["output_tokens"])
        latencies = [float(latency) for latency in (stats["latencies"] or [])]
        if provider_name == "local":
            cost = (input_tokens + output_tokens) / 1_000_000 * local_price
        else:
            cost = (input_tokens / 1_000_000 * cloud_in_price
                    + output_tokens / 1_000_000 * cloud_out_price)
        print(
            f"{provider_name:<10} {model_name:<28} {stats['calls']:>7}"
            f" {input_tokens:>8} {output_tokens:>8}"
            f" {_percentile(latencies, 50):>7.0f} {_percentile(latencies, 95):>7.0f}"
            f" {cost:>9.2f}"
        )
        total_calls += int(stats["calls"])
        total_input_tokens += input_tokens
        total_output_tokens += output_tokens
        total_cost += cost
    print(f"{'ИТОГО':<10} {'':<28} {total_calls:>7} {total_input_tokens:>8}"
          f" {total_output_tokens:>8} {'':>7} {'':>7} {total_cost:>9.2f}")


def server_metrics(base_url: str) -> None:
    """Живые счётчики llama-server (/metrics, prometheus-текст); иначе skip."""
    try:
        import httpx

        with httpx.Client(trust_env=False, timeout=5) as client:
            r = client.get(f"{base_url.rstrip('/')}/metrics")
        if r.status_code != 200:
            print(f"\n/metrics недоступен на {base_url} (стек без prometheus-эндпоинта) — skip")
            return
    except Exception:  # noqa: BLE001
        print(f"\n/metrics недоступен на {base_url} — skip")
        return
    interesting = {}
    for line in r.text.splitlines():
        for key in ("llamacpp:prompt_tokens_total", "llamacpp:prediction_tokens_total",
                    "llamacpp:prompt_tokens_seconds_total", "llamacpp:prediction_seconds_total"):
            if line.startswith(key):
                interesting[key.split(":")[1].replace("_total", " total")] = line.split()[-1]
    print(f"\nживые счётчики llama-server ({base_url}):")
    for key, value in interesting.items():
        print(f"  {key}: {value}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--hours", type=int, default=24)
    parser.add_argument("--server", default="", help="http://127.0.0.1:8081 — добавить /metrics")
    args = parser.parse_args()
    report(args.hours)
    if args.server:
        server_metrics(args.server)


if __name__ == "__main__":
    main()
