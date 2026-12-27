#!/usr/bin/env python3
"""Смета прогона: сколько токенов и минут он будет стоить.

    estimate.py "<папка исследования>"

Показывается дизайнеру на Стопе 1 (решение о размере выборки ещё обратимо) и
пересчитывается на Стопе 2, когда снимки уже в папке.

Калибровка — по первому боевому прогону: 6 респондентов, 22 вопроса, 6 снимков,
1 084 988 токенов суммарно, 55 минут от создания папки до готового Summary.md.
Числа приблизительные: это порядок величины, а не счёт.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from study import Design, flow_images, image_tokens, questions

# --- калибровка (факт прогона 08.09.2026) -----------------------------------
INTERVIEW_BASE = 70_000     # агент-респондент без снимков: 78,7k факт − 9,2k снимков
CODER_BASE = 50_000         # оверхед агента-кодировщика
CODER_PER_FILE = 22_000     # чтение одного транскрипта + запись секции
BATCH = 3                   # файлов на одного кодировщика
NAMES = 55_000              # сведение названий проблем, один агент
VALIDITY = 90_000           # проверка валидности, если сработает флаг единодушия
MAIN = 75_000               # главный контекст на стадии 5–7
IMG_FALLBACK = 8            # снимков, если папка Flow/ ещё пуста

MIN_PER_STAGE = {"с брифом": 11, "без брифа": 23}   # стадии 1–4, включая ожидание дизайнера
MIN_RUN = 7                 # стадия 5, параллельно
MIN_CODING = 4              # стадия 6 с батчингом
MIN_TAIL = 8                # сведение названий + проверка + отчёт


def k(n):
    if n < 1_000_000:
        return "%.0fk" % (n / 1000.0)
    return ("%.2f млн" % (n / 1_000_000.0)).replace(".", ",")


def main(folder):
    d = Design(folder)
    if d.text is None:
        sys.exit("Нет Research Design.md — смета считается со стадии 1.")
    n = d.n or 6
    qs = len(questions(folder))

    imgs = flow_images(folder)
    if imgs:
        img_cost = sum(image_tokens(w, h) for _, w, h in imgs if w and h)
        img_note = "%d снимков, измерены" % len(imgs)
    else:
        img_cost = IMG_FALLBACK * 1533
        img_note = "снимков ещё нет, считаю по %d" % IMG_FALLBACK

    interviews = n * (INTERVIEW_BASE + img_cost)
    batches = -(-n // BATCH)
    coding = batches * CODER_BASE + n * CODER_PER_FILE
    total = interviews + coding + NAMES + MAIN
    with_validity = total + VALIDITY

    print("\n  СМЕТА ПРОГОНА — %s" % Path(folder).name)
    print("  Респондентов %d, вопросов %d, %s\n" % (n, qs or 0, img_note))
    rows = [("Интервью, %d агентов" % n, interviews),
            ("Кодирование, %d агент(ов) по %d файла" % (batches, BATCH), coding),
            ("Сведение названий проблем", NAMES),
            ("Главный контекст", MAIN)]
    w = max(len(r[0]) for r in rows + [("Итого", 0), ("+ проверка валидности", 0)])
    line = "  +-%s-+--------+" % ("-" * w)
    print(line)
    for label, val in rows:
        print("  | %-*s | %6s |" % (w, label, k(val)))
    print(line)
    print("  | %-*s | %6s |" % (w, "ИТОГО", k(total)))
    print("  | %-*s | %6s |" % (w, "+ проверка валидности", k(with_validity)))
    print(line)
    print()
    print("  Время: стадии 1–4 — %d–%d мин (зависит от того, пришёл ли ты с брифом);"
          % (MIN_PER_STAGE["с брифом"], MIN_PER_STAGE["без брифа"]))
    print("         стадии 5–7 — ~%d мин машинного времени (агенты идут параллельно,"
          % (MIN_RUN + MIN_CODING + MIN_TAIL))
    print("         от числа респондентов почти не зависит).")
    print()
    print("  Перезапуск стадии 5 (если прогон окажется недостоверным): %s."
          % k(interviews + coding + NAMES))
    print("  Переиспользуются дизайн, синтетики, план и снимки — они уже оплачены.")
    print()
    if n > 8:
        print("  ! Выборка %d вместо 6 — это %s вместо %s. Брать её стоит, только если нужны"
              % (n, k(total), k(6 * (INTERVIEW_BASE + img_cost)
                                 + 2 * CODER_BASE + 6 * CODER_PER_FILE + NAMES + MAIN)))
        print("    выводы по отдельным сегментам: на сегмент нужно 2–3 человека.")
    print("  Главный рычаг стоимости — число респондентов: она растёт линейно. Число снимков")
    print("  почти не влияет: снимок любого размера стоит ~1,5k токенов у каждого агента.")
    print()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    main(sys.argv[1])
