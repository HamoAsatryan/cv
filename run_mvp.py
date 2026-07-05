"""
run_mvp.py
----------
Main entry point — runs the entrance and/or indoor pipelines and prints a report.

Examples:
  python run_mvp.py
  python run_mvp.py --stage entrance
  python run_mvp.py --config config.yaml --log-level DEBUG
"""

from __future__ import annotations

import argparse
import logging
import os

from config import Config, load_config
from local_event_bus import LocalEventBus
from process_entrance import process_entrance
from process_indoor import process_indoor
from utils import get_logger


def ensure_dirs(cfg: Config) -> None:
    for path in (cfg.entrance.output, cfg.entrance.events,
                 cfg.indoor.output, cfg.indoor.results):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    os.makedirs("videos", exist_ok=True)


def print_report(cfg: Config, entrance_events, indoor_results) -> None:
    print("\n" + "=" * 50)
    print("         📊 ИТОГОВЫЙ ОТЧЁТ MVP")
    print("=" * 50)

    if entrance_events is not None:
        entries = [e for e in entrance_events if e["event"] == "entry"]
        exits = [e for e in entrance_events if e["event"] == "exit"]
        print("\n🚪 КАМЕРА ВХОДА")
        print(f"   Вошли в магазин:  {len(entries)} чел.")
        print(f"   Вышли из магазина: {len(exits)} чел.")

    if indoor_results is not None:
        print("\n🏪 КАМЕРА ЗАЛА")
        total = len(indoor_results)
        buyers = sum(1 for r in indoor_results if r["bought"])
        non_buyers = total - buyers

        print(f"   Всего посетителей (треков): {total}")
        if total:
            print(f"   Купили:       {buyers} чел.  ({buyers / total * 100:.0f}% конверсия)")
        else:
            print("   Купили:       0 чел. (нет данных)")
        print(f"   Не купили:    {non_buyers} чел.")

        if indoor_results:
            durations = [r["duration_sec"] for r in indoor_results]
            avg_dur = sum(durations) / len(durations)
            print("\n⏱  ВРЕМЯ ПРЕБЫВАНИЯ")
            print(f"   Среднее: {avg_dur:.0f} сек ({avg_dur / 60:.1f} мин)")
            print(f"   Макс:    {max(durations):.0f} сек")
            print(f"   Мин:     {min(durations):.0f} сек")

    print("\n📁 ФАЙЛЫ")
    if entrance_events is not None:
        print(f"   {cfg.entrance.output}")
        print(f"   {cfg.entrance.events}")
    if indoor_results is not None:
        print(f"   {cfg.indoor.output}")
        print(f"   {cfg.indoor.results}")
    print("=" * 50 + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Retail CV-MVP: entrance + indoor analytics.")
    parser.add_argument("--config", default="config.yaml", help="Path to config.yaml")
    parser.add_argument("--stage", choices=["all", "entrance", "indoor"], default="all",
                        help="Which pipeline(s) to run")
    parser.add_argument("--log-level", default="INFO", help="Logging level (INFO, DEBUG, ...)")
    args = parser.parse_args()

    logger = get_logger(level=getattr(logging, args.log_level.upper(), logging.INFO))
    cfg = load_config(args.config)
    ensure_dirs(cfg)

    entrance_events = None
    indoor_results = None

    # Single shared EventBus injected into both pipelines.
    event_bus = LocalEventBus()

    if args.stage in ("all", "entrance"):
        logger.info("Step — entrance camera...")
        entrance_events = process_entrance(cfg, logger, event_bus)

    if args.stage in ("all", "indoor"):
        logger.info("Step — indoor camera...")
        indoor_results = process_indoor(cfg, logger, event_bus)

    print_report(cfg, entrance_events, indoor_results)


if __name__ == "__main__":
    main()
