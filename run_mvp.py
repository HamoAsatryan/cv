"""
run_mvp.py
----------
Главный скрипт — запускает обработку обоих видео и выводит итоговый отчёт.

Запуск:
  python run_mvp.py
"""

import os
import json
from process_entrance import process_entrance
from process_indoor import process_indoor


def ensure_dirs():
    os.makedirs("output", exist_ok=True)
    os.makedirs("videos", exist_ok=True)


def print_report(entrance_events, indoor_results):
    print("\n" + "=" * 50)
    print("         📊 ИТОГОВЫЙ ОТЧЁТ MVP")
    print("=" * 50)

    entries = [e for e in entrance_events if e["event"] == "entry"]
    exits   = [e for e in entrance_events if e["event"] == "exit"]

    print(f"\n🚪 КАМЕРА ВХОДА")
    print(f"   Вошли в магазин:  {len(entries)} чел.")
    print(f"   Вышли из магазина: {len(exits)} чел.")

    print(f"\n🏪 КАМЕРА ЗАЛА")
    total = len(indoor_results)
    buyers = sum(1 for r in indoor_results if r["bought"])
    non_buyers = total - buyers

    print(f"   Всего посетителей (треков): {total}")
    print(f"   Купили:       {buyers} чел.  ({buyers/total*100:.0f}% конверсия)" if total else "")
    print(f"   Не купили:    {non_buyers} чел.")

    if indoor_results:
        durations = [r["duration_sec"] for r in indoor_results]
        avg_dur = sum(durations) / len(durations)
        max_dur = max(durations)
        min_dur = min(durations)
        print(f"\n⏱  ВРЕМЯ ПРЕБЫВАНИЯ")
        print(f"   Среднее: {avg_dur:.0f} сек ({avg_dur/60:.1f} мин)")
        print(f"   Макс:    {max_dur:.0f} сек")
        print(f"   Мин:     {min_dur:.0f} сек")

    print(f"\n📁 ФАЙЛЫ")
    print(f"   output/entrance_annotated.mp4")
    print(f"   output/indoor_annotated.mp4")
    print(f"   output/entrance_events.json")
    print(f"   output/indoor_results.json")
    print("=" * 50 + "\n")


def main():
    ensure_dirs()

    print("🎬 Шаг 1/2 — Обработка камеры входа...")
    entrance_events = process_entrance(
        video_path="videos/entrance.mp4",
        output_path="output/entrance_annotated.mp4",
        events_path="output/entrance_events.json"
    )

    print("\n🎬 Шаг 2/2 — Обработка камеры зала...")
    indoor_results = process_indoor(
        video_path="videos/indoor.mp4",
        output_path="output/indoor_annotated.mp4",
        results_path="output/indoor_results.json"
    )

    print_report(entrance_events, indoor_results)


if __name__ == "__main__":
    main()
