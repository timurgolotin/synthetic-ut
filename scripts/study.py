"""Общий разбор артефактов исследования. Используется check_gate.py, aggregate.py и estimate.py."""
import re
import struct
from pathlib import Path

IMG = (".png", ".jpg", ".jpeg", ".webp")

PLACEHOLDER = re.compile(r"<[^>\n]{2,}>")

SCALE_SETS = {
    "оценочный": {
        "LTA": ("lta", "вероятность действия"),
        "Доверие": ("довери",),
        "Понятность условий": ("понятность услови", "понятность услов"),
        "Понятность CTA": ("понятность cta", "понятность призыв"),
        "Простота процесса": ("простота процесс",),
    },
    "задачный": {
        "Успешность задачи": ("успешность задач",),
        "Число попыток": ("попыт",),
        "Точки затыка": ("затык",),          # списочная, см. LIST_SCALES
        "Уверенность в результате": ("уверенность",),
        "Воспринимаемое усилие": ("усили",),
    },
}

# Шкалы, значение которых — список номеров шагов, а не число. Среднее и разброс по ним
# не значат ничего: считается частота по каждому шагу (см. aggregate.py).
LIST_SCALES = ("Точки затыка",)

STATUSES = ("подтверждена", "опровергнута", "не проверено")
SEVERITY = {"критичное": 3, "среднее": 2, "низкое": 1}


def read(path):
    p = Path(path)
    return p.read_text(encoding="utf-8") if p.is_file() else None


def h2(text):
    """Разбор по заголовкам второго уровня -> {заголовок: тело}."""
    out, cur, buf = {}, None, []
    for line in (text or "").splitlines():
        m = re.match(r"^##\s+(.+?)\s*$", line)
        if m and not line.startswith("###"):
            if cur is not None:
                out[cur] = "\n".join(buf)
            cur, buf = m.group(1).strip(), []
        else:
            buf.append(line)
    if cur is not None:
        out[cur] = "\n".join(buf)
    return out


def h3(text, prefix):
    """Блоки третьего уровня, начинающиеся с prefix -> [(заголовок, тело)]."""
    out, cur, buf = [], None, []
    for line in (text or "").splitlines():
        m = re.match(r"^###\s+(.+?)\s*$", line)
        if m:
            if cur is not None:
                out.append((cur, "\n".join(buf)))
            cur, buf = m.group(1).strip(), []
        else:
            buf.append(line)
    if cur is not None:
        out.append((cur, "\n".join(buf)))
    return [(h, b) for h, b in out if h.lower().startswith(prefix.lower())]


def table(text):
    """Строки markdown-таблицы -> [[ячейки]] без заголовка и разделителя."""
    rows = []
    for line in (text or "").splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if all(re.fullmatch(r"[-: ]*", c) for c in cells):
            continue
        rows.append(cells)
    return rows[1:] if rows else []


def params(body):
    out = {}
    for line in (body or "").splitlines():
        m = re.match(r"^\s*[-*]\s*([^:]+):\s*(.*?)\s*$", line)
        if m:
            out[m.group(1).strip().lower()] = m.group(2).strip()
    return out


def empty(cell):
    c = (cell or "").strip()
    return c in ("", "—", "-", "–", "n/a") or bool(PLACEHOLDER.fullmatch(c))


def num(cell):
    """Первое число в ячейке: '7/10' -> 7.0, '2,5' -> 2.5, 'да' -> None."""
    m = re.search(r"-?\d+(?:[.,]\d+)?", cell or "")
    return float(m.group(0).replace(",", ".")) if m else None


class Design:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.path = self.folder / "Research Design.md"
        self.text = read(self.path)
        s = h2(self.text or "")
        self.sections = s
        self.goal = (s.get("Цель") or "").strip()
        self.params = params(s.get("Параметры", ""))
        self.hypotheses = []          # [(id, формулировка, сработало, не сработало)]
        for r in table(s.get("Гипотезы", "")):
            if re.fullmatch(r"[ГGH]\d+", r[0].strip(), re.IGNORECASE):
                cells = r + [""] * (4 - len(r))
                self.hypotheses.append(tuple(c.strip() for c in cells[:4]))
        self.flow = table(s.get("Карта флоу", ""))

    def get(self, key, default=""):
        return self.params.get(key.lower(), default)

    @property
    def n(self):
        v = num(self.get("респондентов"))
        return int(v) if v else 0

    @property
    def threshold(self):
        v = num(self.get("критерий подтверждения"))
        return (v / 100.0) if v and v > 1 else (v or 0.6)

    @property
    def design_width(self):
        """Ширина макета в px из «- Платформа: мобилка 375». По умолчанию десктоп 1440."""
        raw = self.get("платформа")
        v = num(raw)
        if v:
            return int(v)
        return 375 if "мобил" in raw.lower() else 1440

    @property
    def scale_set(self):
        raw = self.get("набор шкал").lower()
        for name in SCALE_SETS:
            if name in raw:
                return name
        return ""

    @property
    def custom_scales(self):
        """«- Шкалы: LTA (1-10), Доверие (1-10)» -> {'LTA': ('lta',), ...}. Пусто, если строки нет."""
        raw = self.get("шкалы")
        if not raw:
            return {}
        out = {}
        for part in re.split(r"[;,](?![^()]*\))", raw):
            name = re.sub(r"\s*\([^)]*\)\s*$", "", part.strip()).strip()
            if name:
                out[name] = (name.lower(),)
        return out

    @property
    def scales(self):
        return self.custom_scales or SCALE_SETS.get(self.scale_set, {})

    @property
    def hyp_ids(self):
        return [h[0] for h in self.hypotheses]


def questions(folder):
    """[(id, текст вопроса, проверяет[], фиксирует)] из Interview Plan.md."""
    text = read(Path(folder) / "Interview Plan.md") or ""
    out = []
    for head, body in h3(text, "В"):
        qid = re.match(r"^(В\d+)", head)
        if not qid:
            continue
        def field(name):
            m = re.search(r"\*\*%s:?\*\*\s*(.*?)(?=\n\*\*|\Z)" % name, body, re.S)
            return m.group(1).strip() if m else ""
        checks = re.findall(r"[ГGH]\d+", field("Проверяет"), re.IGNORECASE)
        out.append((qid.group(1), field("Вопрос"), checks, field("Фиксирует")))
    return out


def results(folder):
    """[(имя файла, текст)] из Results/."""
    d = Path(folder) / "Results"
    if not d.is_dir():
        return []
    return [(p.name, p.read_text(encoding="utf-8")) for p in sorted(d.glob("*.md"))]


def coding(text):
    """Разбор секции 'Кодирование' -> (статусы, проблемы)."""
    sec = h2(text).get("Кодирование", "")
    statuses = {}
    for r in table(sec):
        if len(r) >= 2 and re.fullmatch(r"[ГGH]\d+", r[0].strip(), re.IGNORECASE):
            hid = r[0].strip()
            st = r[1].strip().lower().lstrip("✅❌ ").strip()
            for s in STATUSES:
                if s in st:
                    st = s
                    break
            statuses[hid] = (st, r[2].strip() if len(r) > 2 else "")
    problems = []
    blocks = re.split(r"\*\*Проблема:?\*\*", sec)[1:]
    for b in blocks:
        name = b.splitlines()[0].strip(" :—-") if b.strip() else ""
        sev = ""
        for k in SEVERITY:
            if re.search(r"критичность[^\n]*" + k, b, re.I):
                sev = k
                break
        quote = ""
        mq = re.search(r"Цитата:\s*(.+)", b)
        if mq:
            quote = mq.group(1).strip()
        if name:
            problems.append({"name": name, "severity": sev, "quote": quote})
    return statuses, problems


def scale_rows(text):
    """[(название шкалы, значение)] из секции 'Шкалы'."""
    sec = h2(text).get("Шкалы", "")
    return [(r[0].strip(), r[1].strip()) for r in table(sec) if len(r) >= 2]


def match_scale(label, scales):
    """Самое длинное совпадение выигрывает: «Понятность условий» не перебивается «Понятность»."""
    low = label.lower()
    best, best_len = None, 0
    for canon, keys in scales.items():
        for k in keys:
            if k in low and len(k) > best_len:
                best, best_len = canon, len(k)
    return best


# --------------------------------------------------------------- изображения
# Модель видит снимок не таким, каким его положил дизайнер: длинная сторона режется
# до MAX_EDGE, а площадь — до MAX_PX. Полотно 2258x4279 приходит как 779x1476, то есть
# в масштабе 0,34 — текст на нём нечитаем, и респондент начинает додумывать содержимое.
MAX_EDGE = 1568
MAX_PX = 1_150_000


def image_size(path):
    """(ширина, высота) из заголовка PNG/JPEG/WEBP. None, если формат не разобрался."""
    try:
        with open(path, "rb") as f:
            head = f.read(32)
            if head[:8] == b"\x89PNG\r\n\x1a\n":
                w, h = struct.unpack(">II", head[16:24])
                return int(w), int(h)
            if head[:2] == b"\xff\xd8":
                f.seek(2)
                while True:
                    b = f.read(1)
                    if not b:
                        return None
                    if b != b"\xff":
                        continue
                    marker = f.read(1)
                    while marker == b"\xff":
                        marker = f.read(1)
                    if not marker:
                        return None
                    m = marker[0]
                    if m in (0xD8, 0xD9) or 0xD0 <= m <= 0xD7:
                        continue
                    size = struct.unpack(">H", f.read(2))[0]
                    if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):
                        data = f.read(7)
                        h, w = struct.unpack(">HH", data[1:5])
                        return int(w), int(h)
                    f.seek(size - 2, 1)
            if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
                chunk = head[12:16]
                if chunk == b"VP8X":
                    d = head[24:30]
                    w = (d[0] | d[1] << 8 | d[2] << 16) + 1
                    h = (d[3] | d[4] << 8 | d[5] << 16) + 1
                    return w, h
                if chunk == b"VP8 ":
                    d = head[26:32]
                    return (struct.unpack("<H", d[0:2])[0] & 0x3FFF,
                            struct.unpack("<H", d[2:4])[0] & 0x3FFF)
    except Exception:
        return None
    return None


def image_fit(w, h):
    """(ширина, высота, масштаб) после ужатия под лимиты модели."""
    scale = min(1.0, MAX_EDGE / float(max(w, h)))
    fw, fh = w * scale, h * scale
    if fw * fh > MAX_PX:
        k = (MAX_PX / (fw * fh)) ** 0.5
        fw, fh, scale = fw * k, fh * k, scale * k
    return int(fw), int(fh), scale


def image_tokens(w, h):
    """Во сколько токенов обойдётся снимок у каждого агента, который его откроет."""
    fw, fh, _ = image_fit(w, h)
    return int(fw * fh / 750)


def flow_images(folder):
    """[(путь, ширина, высота)] из Flow/, без скрытых файлов и подпапок."""
    d = Path(folder) / "Flow"
    if not d.is_dir():
        return []
    out = []
    for p in sorted(d.iterdir()):
        if p.name.startswith(".") or not p.is_file():
            continue
        if p.suffix.lower() not in IMG:
            continue
        wh = image_size(p)
        out.append((p, wh[0] if wh else 0, wh[1] if wh else 0))
    return out
