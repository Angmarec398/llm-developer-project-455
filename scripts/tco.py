"""TCO-калькулятор: локаль против облака против гибрида, точка break-even.

    python -m scripts.tco --hardware-cost 150000 --power-w 450 --kwh-price 6 \
        --amort-years 3 --dialogs-per-month 50000
    python -m scripts.tco --rent-monthly 25000 --dialogs-per-month 50000
    python -m scripts.tco --from-llm-calls        # фактические средние из llm_calls
    python -m scripts.tco --from-llm-calls --local-share 0.7   # доли гибрида по трекам

Выход — стоимость диалога на трёх конфигурациях и объём диалогов в
месяц, после которого локаль дешевле облака (break-even). Числа — из
ваших замеров и llm_calls, не из брошюр.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core import config  # noqa: E402, F401 — загружает .env до чтения цен

HOURS_PER_MONTH = 24 * 30
DEFAULT_TOKENS_PER_TURN = 900  # in+out на вызов, калибруется по llm_calls
DEFAULT_CALLS_PER_DIALOG = 4


def _avg_from_llm_calls() -> tuple[float, int]:
    """(токенов на вызов, вызовов на диалог) по факту llm_calls."""
    from core import db

    row = db.fetchone(
        "select avg(input_tokens + output_tokens) as tok, count(*) as calls from llm_calls"
    )
    tok = float(row["tok"]) if row and row["tok"] else DEFAULT_TOKENS_PER_TURN
    dialogs = db.fetchone(
        "select count(distinct trace_id) as n from llm_calls where trace_id <> ''")
    calls = DEFAULT_CALLS_PER_DIALOG
    if dialogs and dialogs["n"]:
        calls = max(1.0, float(row["calls"]) / float(dialogs["n"]))
    return tok, round(calls)


def _money(amount: float) -> str:
    """Сумма в целых рублях без разделителей разрядов."""
    return str(int(round(amount)))


def main() -> None:
    """Посчитать TCO облака, локали и гибрида, break-even и вывести markdown-отчёт."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--hardware-cost", type=float, default=150000,
                        help="разовая покупка железа, руб. (или --rent-monthly)")
    parser.add_argument("--rent-monthly", type=float, default=0,
                        help="аренда GPU-сервера в месяц, руб.")
    parser.add_argument("--power-w", type=float, default=450,
                        help="потребление стенда, Вт")
    parser.add_argument("--kwh-price", type=float,
                        default=6.0, help="руб. за кВт·ч")
    parser.add_argument("--amort-years", type=float,
                        default=3, help="амортизация железа, лет")
    parser.add_argument("--dialogs-per-month", type=float, default=50000)
    parser.add_argument("--tokens-per-call", type=float,
                        default=0, help="in+out, шт; 0 - из llm_calls")
    parser.add_argument("--calls-per-dialog", type=float,
                        default=0, help="0 - из llm_calls")
    parser.add_argument("--from-llm-calls",
                        action="store_true", help="средние из llm_calls")
    parser.add_argument("--local-share", type=float, default=0.8,
                        help="доля вызовов на локали, 0..1 (из треков llm_calls)")
    parser.add_argument("--out", default="",
                        help="файл для markdown (по умолчанию stdout)")
    args = parser.parse_args()

    cloud_in_price = float(os.environ.get(
        "LLM_CLOUD_PRICE_IN_RUB_PER_1M", "60"))
    cloud_out_price = float(os.environ.get(
        "LLM_CLOUD_PRICE_OUT_RUB_PER_1M", "180"))
    local_price = float(os.environ.get("LLM_LOCAL_RUB_PER_1M", "2"))

    tokens_per_call = args.tokens_per_call
    calls_per_dialog = args.calls_per_dialog
    if args.from_llm_calls or tokens_per_call <= 0 or calls_per_dialog <= 0:
        avg_tokens, avg_calls = _avg_from_llm_calls()
        if args.from_llm_calls or tokens_per_call <= 0:
            tokens_per_call = avg_tokens
        if args.from_llm_calls or calls_per_dialog <= 0:
            calls_per_dialog = avg_calls

    local_share = min(1.0, max(0.0, args.local_share))
    tokens_per_dialog = tokens_per_call * calls_per_dialog
    dialogs_per_month = args.dialogs_per_month

    amort_months = args.amort_years * 12
    if args.rent_monthly > 0:
        hardware_monthly = args.rent_monthly
    elif amort_months > 0:
        hardware_monthly = args.hardware_cost / amort_months
    else:
        hardware_monthly = 0.0
    electricity_monthly = args.power_w / 1000 * HOURS_PER_MONTH * args.kwh_price
    fixed_monthly = hardware_monthly + electricity_monthly

    mixed_cloud_price = 0.8 * cloud_in_price + 0.2 * cloud_out_price
    dialogs_tokens = dialogs_per_month * tokens_per_dialog / 1_000_000

    cloud_variable = dialogs_tokens * mixed_cloud_price
    cloud_total = cloud_variable
    local_variable = dialogs_tokens * local_price
    local_total = fixed_monthly + local_variable
    hybrid_fixed = fixed_monthly * local_share
    hybrid_variable = dialogs_tokens * (
        local_share * local_price + (1 - local_share) * mixed_cloud_price)
    hybrid_total = hybrid_fixed + hybrid_variable

    price_gap = mixed_cloud_price - local_price
    if price_gap > 0 and tokens_per_dialog > 0:
        break_even_dialogs = fixed_monthly / \
            (tokens_per_dialog / 1_000_000 * price_gap)
        break_even_line = (
            f"break-even: {_money(break_even_dialogs)} диалогов/мес — при большем "
            "объёме локаль дешевле облака."
        )
    else:
        break_even_line = (
            "break-even: не достигается — переменная цена локали не ниже "
            "смешанной цены облака."
        )

    def per_dialog(total_monthly: float) -> str:
        """Стоимость одного диалога, руб."""
        return f"{total_monthly / dialogs_per_month:.2f}" if dialogs_per_month > 0 else "0.00"

    markdown_text = "\n".join([
        "# TCO: облако / локаль / гибрид",
        "",
        f"Параметры: диалогов/мес — {_money(dialogs_per_month)}, "
        f"токенов на вызов — {_money(tokens_per_call)} (in+out), "
        f"вызовов на диалог — {_money(calls_per_dialog)}, "
        f"токенов на диалог — {_money(tokens_per_dialog)}.",
        f"Цены: облако — 0.8*{cloud_in_price:g} + 0.2*{cloud_out_price:g} = "
        f"{mixed_cloud_price:.2f} руб./1M токенов, локаль — {local_price:g} руб./1M.",
        f"Фикс локали: {_money(fixed_monthly)} руб./мес (железо/аренда "
        f"{_money(hardware_monthly)} + электричество {_money(electricity_monthly)}).",
        f"Доля вызовов на локали в гибриде: {local_share:.3f}.",
        "",
        "| конфигурация | фикс руб./мес | переменные руб./мес | итог руб./мес | руб. за диалог |",
        "|---|---:|---:|---:|---:|",
        f"| облако | 0 | {_money(cloud_variable)} | {_money(cloud_total)} | "
        f"{per_dialog(cloud_total)} |",
        f"| локаль | {_money(fixed_monthly)} | {_money(local_variable)} | "
        f"{_money(local_total)} | {per_dialog(local_total)} |",
        f"| гибрид | {_money(hybrid_fixed)} | {_money(hybrid_variable)} | "
        f"{_money(hybrid_total)} | {per_dialog(hybrid_total)} |",
        "",
        break_even_line,
        "",
    ])
    if args.out:
        Path(args.out).write_text(markdown_text, encoding="utf-8")
        print(f"отчёт записан в {args.out}")
    else:
        print(markdown_text)


if __name__ == "__main__":
    main()
