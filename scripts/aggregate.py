#!/usr/bin/env python3
"""Агрегация закодированных результатов.

    aggregate.py "<папка исследования>"

Печатает готовый markdown-блок для вставки в Summary.md. Числа берутся отсюда и не
пересчитываются вручную.
"""
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from study import (Design, LIST_SCALES, SEVERITY, coding, empty, match_scale, num,
                   results, scale_rows)

CATEGORICAL = {"да": "да", "нет": "нет", "частично": "частично",
               "yes": "да", "no": "нет"}


def is_list_scale(canon, label):
    """Шкала, значение которой — перечень номеров шагов, а не оценка."""
    return canon in LIST_SCALES or "список" in (label or "").lower()


def steps(val):
    """«1, 2, 4, 6» -> {1, 2, 4, 6}. Номера шагов, а не значение шкалы."""
    return {int(m) for m in re.findall(r"\b(\d{1,2})\b", val or "")}


def fmt(x, digits=1):
    s = ("%%.%df" % digits) % x
    return s.rstrip("0").rstrip(".").replace(".", ",") if "." in s else s


def main(folder):
    d = Design(folder)
    if d.text is None:
        sys.exit("Нет Research Design.md")
    res = [(n, t) for n, t in results(folder) if "Кодирование" in t]
    if not res:
        sys.exit("В Results/ нет файлов с секцией «Кодирование» — сначала стадия 6")

    total = len(res)
    if total != d.n:
        print("> ⚠️ В агрегацию вошло %d респондентов из %d заявленных в дизайне. "
              "Причина потери должна быть названа в отчёте.\n" % (total, d.n))

    st_count = defaultdict(lambda: defaultdict(int))
    problems = defaultdict(lambda: {"who": set(), "sev": [], "quote": ""})
    scales = defaultdict(list)
    step_hits = defaultdict(lambda: defaultdict(int))   # списочные шкалы
    step_filled = defaultdict(int)
    flags = []

    for name, text in res:
        statuses, probs = coding(text)
        for hid, (st, _) in statuses.items():
            st_count[hid][st] += 1
        for p in probs:
            key = p["name"].strip()
            problems[key]["who"].add(name)
            if p["severity"]:
                problems[key]["sev"].append(SEVERITY[p["severity"]])
            if p["quote"] and not problems[key]["quote"]:
                problems[key]["quote"] = p["quote"]
        for lbl, val in scale_rows(text):
            canon = match_scale(lbl, d.scales) or lbl
            if empty(val):
                continue
            if is_list_scale(canon, lbl):
                # Среднее и разброс по списку номеров шагов не значат ничего — считаем,
                # сколько респондентов запнулось на каждом шаге.
                step_filled[canon] += 1
                for s in steps(val):
                    step_hits[canon][s] += 1
                continue
            low = val.strip().lower()
            cat = next((v for k, v in CATEGORICAL.items() if low.startswith(k)), None)
            scales[canon].append(cat if cat else num(val))

    out = []
    out.append("## Статусы гипотез\n")
    out.append("| ID | Гипотеза | Подтверждена | Опровергнута | Не проверено | Итог |")
    out.append("|---|---|---|---|---|---|")
    for hid, htext, _, _ in d.hypotheses:
        c = st_count.get(hid, {})
        conf, ref = c.get("подтверждена", 0), c.get("опровергнута", 0)
        unch = c.get("не проверено", 0)
        if conf / total >= d.threshold:
            verdict = "подтверждена"
        elif ref / total >= d.threshold:
            verdict = "опровергнута"
        else:
            verdict = "неоднозначно"
        out.append("| %s | %s | %d/%d | %d/%d | %d/%d | %s |"
                   % (hid, htext[:70], conf, total, ref, total, unch, total, verdict))
        if conf == total and total > 1:
            flags.append("%s подтверждена у 100%% выборки — проверь на хоровое согласие "
                         "(разными ли словами и по разным ли причинам об этом сказали)" % hid)
        if ref == total and total > 1:
            flags.append("%s опровергнута у 100%% выборки — проверь, не был ли вопрос "
                         "сформулирован так, что проблему нельзя было обнаружить" % hid)
        if unch / total > 0.3:
            flags.append("%s не проверена у %d из %d — вопрос не работает, а не гипотеза неверна"
                         % (hid, unch, total))
    out.append("\n**Критерий:** гипотеза подтверждена при %d%% выборки (%d из %d).\n"
               % (round(d.threshold * 100), -(-int(d.threshold * total * 100) // 100), total))

    out.append("## Шкалы\n")
    out.append("| Шкала | Среднее | Разброс | Заполнено |")
    out.append("|---|---|---|---|")
    for canon in list(d.scales) + [k for k in scales if k not in d.scales]:
        if canon in step_hits:
            hits = step_hits[canon]
            got = step_filled[canon]
            cells = ", ".join("шаг %d — %d/%d" % (s, hits[s], got) for s in sorted(hits))
            out.append("| %s | %s | — | %d/%d |" % (canon, cells or "—", got, total))
            continue
        vals = scales.get(canon, [])
        if not vals:
            out.append("| %s | — | — | 0/%d |" % (canon, total))
            continue
        nums = [v for v in vals if isinstance(v, float)]
        cats = [v for v in vals if isinstance(v, str)]
        if nums:
            lo, hi = min(nums), max(nums)
            mean = sum(nums) / len(nums)
            out.append("| %s | %s | %s–%s | %d/%d |"
                       % (canon, fmt(mean), fmt(lo), fmt(hi), len(nums), total))
            if lo == hi and len(nums) > 2:
                flags.append("«%s»: у всех респондентов одно и то же значение (%s) — "
                             "нулевой разброс, признак хорового согласия" % (canon, fmt(lo)))
        if cats:
            counts = ", ".join("%s — %d" % (v, cats.count(v)) for v in sorted(set(cats)))
            out.append("| %s | %s | — | %d/%d |" % (canon, counts, len(cats), total))
    out.append("")

    out.append("## Проблемы и приоритет фиксов\n")
    if problems:
        rows = []
        for name, p in problems.items():
            share = len(p["who"]) / total
            weight = sum(p["sev"]) / len(p["sev"]) if p["sev"] else 1.0
            rows.append((share * weight, name, len(p["who"]), weight, p["quote"]))
        rows.sort(reverse=True)
        out.append("| Проблема | Частота | Критичность | Скор |")
        out.append("|---|---|---|---|")
        for score, name, cnt, weight, _ in rows:
            sev_name = {3: "критичная", 2: "средняя", 1: "низкая"}.get(round(weight), "смешанная")
            out.append("| %s | %d/%d | %s | %s |" % (name[:70], cnt, total, sev_name, fmt(score, 2)))
        out.append("\n**Скор** = доля респондентов × вес критичности (критичное 3, среднее 2, "
                   "низкое 1). Это ранжирование, а не прогноз эффекта на метрику.\n")
        top = rows[0]
        if top[2] == total and total > 1:
            flags.append("Проблема «%s» встретилась у 100%% выборки — сильный сигнал, "
                         "но проверь, что респонденты пришли к ней разными путями" % top[1][:50])
    else:
        out.append("Проблем не отмечено. Это само по себе повод проверить угодливость респондентов.\n")

    out.append("## Флаги качества выборки\n")
    if flags:
        for f in dict.fromkeys(flags):
            out.append("- %s" % f)
        out.append("\nФлаг — не результат, а место, куда надо посмотреть глазами. "
                   "Разбор: `references/failure-modes.md`.")
    else:
        out.append("Не сработало ни одного флага.")
    out.append("")

    conf_all = sum(1 for hid, _, _, _ in d.hypotheses
                   if st_count.get(hid, {}).get("подтверждена", 0) / total >= d.threshold)
    if conf_all == len(d.hypotheses) and len(d.hypotheses) > 2:
        out.append("> ⚠️ Подтвердились **все** гипотезы. Прогон, который вернул команде её же "
                   "предположения, скорее всего не добавил знания. Отработай флаги и напиши в "
                   "отчёте, что результат требует независимой проверки.\n")

    print("\n".join(out))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    main(sys.argv[1])
