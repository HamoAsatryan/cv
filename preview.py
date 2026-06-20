"""
preview.py
----------
Вспомогательный скрипт для настройки координат.

Запусти его перед основной обработкой:
  python preview.py videos/entrance.mp4
  python preview.py videos/indoor.mp4

Кликай по кадру — в консоль выведутся координаты точки.
Так ты подберёшь LINE_START/LINE_END для входа
и CASHIER_ZONE для кассы.

Управление:
  Click  — вывести координаты
  Space  — следующий кадр (+10 сек)
  Q      — выход
"""

import cv2
import sys

points = []


def mouse_callback(event, x, y, flags, param):
    if event == cv2.EVENT_LBUTTONDOWN:
        points.append((x, y))
        print(f"  Точка: ({x}, {y})")


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "videos/entrance.mp4"
    cap = cv2.VideoCapture(path)

    if not cap.isOpened():
        print(f"❌ Не могу открыть видео: {path}")
        return

    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    skip = int(fps * 10)   # 10 секунд

    cv2.namedWindow("Preview", cv2.WINDOW_NORMAL)
    cv2.setMouseCallback("Preview", mouse_callback)

    print(f"Видео: {path}")
    print("Кликай по кадру для получения координат.")
    print("Space — вперёд на 10 сек, Q — выход.\n")

    while True:
        ret, frame = cap.read()
        if not ret:
            print("Конец видео.")
            break

        # Рисуем уже собранные точки
        for i, p in enumerate(points):
            cv2.circle(frame, p, 5, (0, 100, 255), -1)
            cv2.putText(frame, str(i), (p[0]+6, p[1]-6),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 100, 255), 1)
        if len(points) >= 2:
            for i in range(len(points) - 1):
                cv2.line(frame, points[i], points[i+1], (0, 100, 255), 1)

        cv2.imshow("Preview", frame)

        key = cv2.waitKey(0) & 0xFF
        if key == ord("q"):
            break
        elif key == ord(" "):
            current = cap.get(cv2.CAP_PROP_POS_FRAMES)
            cap.set(cv2.CAP_PROP_POS_FRAMES, current + skip)

    cap.release()
    cv2.destroyAllWindows()

    if points:
        print("\nСобранные точки:")
        print(points)


if __name__ == "__main__":
    main()
