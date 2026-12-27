#!/usr/bin/env python3
"""Нумерация снимков в Flow/ — переименование по готовому маппингу.

    flow_rename.py "<папка исследования>" --list
        Печатает файлы Flow/ в порядке добавления (по времени файла). Это рабочая гипотеза
        порядка прохождения, если дизайнер складывал снимки последовательно. Проверь её глазами
        по самим снимкам — время файла может врать.

    flow_rename.py "<папка исследования>" --apply < mapping.txt
        Переименовывает. На вход — строки «старое имя => новое имя», по одной на файл.
        Переименование двухфазное, через временные имена: порядок строк не важен, циклы
        («1 a.png» ↔ «2 b.png») отрабатывают корректно.

Ничего не делает, пока весь маппинг не прошёл проверку: либо переименовано всё, либо ничего.
"""
import re
import sys
from pathlib import Path

IMG = (".png", ".jpg", ".jpeg", ".webp")
TARGET = re.compile(r"^(\d+)\s+\S.*$")


def flow_dir(folder):
    d = Path(folder) / "Flow"
    if not d.is_dir():
        sys.exit("Нет папки %s" % d)
    return d


def images(d):
    return [p for p in d.iterdir() if p.suffix.lower() in IMG and not p.name.startswith(".")]


def cmd_list(folder):
    d = flow_dir(folder)
    files = sorted(images(d), key=lambda p: p.stat().st_mtime)
    if not files:
        sys.exit("В %s нет изображений" % d)
    print("Файлы Flow/ в порядке добавления:\n")
    for i, p in enumerate(files, 1):
        print("  %2d. %s" % (i, p.name))
    print("\nЭто гипотеза порядка по времени файла, а не установленный порядок прохождения.\n"
          "Посмотри снимки и подтверди или переставь.")


def cmd_apply(folder):
    d = flow_dir(folder)
    pairs, seen_src, seen_dst = [], set(), set()
    errors = []

    for raw in sys.stdin.read().splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=>" not in line:
            errors.append("строка не разобрана (нужно «старое => новое»): %s" % line)
            continue
        src, dst = (x.strip() for x in line.split("=>", 1))
        s, t = d / src, d / dst
        if not s.is_file():
            errors.append("нет файла «%s»" % src)
        if s.suffix.lower() != t.suffix.lower():
            errors.append("«%s» → «%s»: расширение менять нельзя, файл не конвертируется"
                          % (src, dst))
        if not TARGET.match(dst):
            errors.append("«%s»: имя должно начинаться с номера и пробела — «1 hero.png»" % dst)
        if src in seen_src:
            errors.append("«%s» указан дважды в маппинге" % src)
        if dst in seen_dst:
            errors.append("«%s» назначен двум файлам" % dst)
        seen_src.add(src)
        seen_dst.add(dst)
        pairs.append((s, t))

    if not pairs and not errors:
        sys.exit("Пустой маппинг. Подай на stdin строки «старое => новое».")

    present = {p.name for p in images(d)}
    untouched = present - seen_src
    for name in sorted(untouched):
        errors.append("файл «%s» не упомянут в маппинге — в Flow/ не должно остаться "
                      "непронумерованных снимков" % name)
    collide = (seen_dst & present) - seen_src
    for name in sorted(collide):
        errors.append("имя «%s» уже занято файлом, которого нет в маппинге" % name)

    nums = sorted(int(TARGET.match(x).group(1)) for x in seen_dst if TARGET.match(x))
    if nums and nums != list(range(1, len(nums) + 1)):
        errors.append("номера должны идти подряд с 1 без пропусков, получилось: %s"
                      % ", ".join(map(str, nums)))

    if errors:
        print("Не переименовано — сначала почини маппинг:")
        for e in errors:
            print("  ✗ %s" % e)
        sys.exit(1)

    tmp = [(s, d / (".rename.%d%s" % (i, s.suffix))) for i, (s, _) in enumerate(pairs)]
    for s, t in tmp:
        s.rename(t)
    for (s, dst), (_, t) in zip(pairs, tmp):
        t.rename(dst)

    print("Переименовано %d файлов:" % len(pairs))
    for s, t in sorted(pairs, key=lambda x: x[1].name):
        print("  %s → %s" % (s.name, t.name))


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[2] not in ("--list", "--apply"):
        print(__doc__)
        sys.exit(2)
    (cmd_list if sys.argv[2] == "--list" else cmd_apply)(sys.argv[1])
