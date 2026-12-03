"""Чтение одного вида. Все точки от верхнего левого угла отображаемой страницы."""
import io
import math
import re
from dataclasses import dataclass, field

import pymupdf as pdf
from PIL import Image, ImageOps

NUM = r"[0-9]+(?:[.,][0-9]+)?"
DIM = re.compile(rf"(?:(?:[0-9]+)\s*[xх×]\s*)?([Øø⌀ΦФRr]?)\s*({NUM}|\?)\s*(mm|мм|cm|см|in|дюйм)?", re.I)


@dataclass
class Dimension:
    label: str
    value: float | None
    unit: str | None
    kind: str
    page: int
    box: tuple | None
    source: str
    relation: str = ""
    status: str = "Требует сверки"


@dataclass
class View:
    image: Image.Image
    roi: tuple
    unit: str
    page: int
    dimensions: list = field(default_factory=list)
    lines: list = field(default_factory=list)
    circles: list = field(default_factory=list)
    issues: list = field(default_factory=list)
    vector: bool = False
    render_box: tuple | None = None


def raster(data):
    image = Image.open(io.BytesIO(data))
    if image.format not in {"PNG", "JPEG"} or image.width * image.height > 32_000_000:
        raise ValueError("Поддерживаются PNG и JPEG до 32 мегапикселей.")
    return ImageOps.exif_transpose(image).convert("RGB")


def metadata(data, is_pdf, index=0):
    if not is_pdf:
        image = raster(data)
        return 1, image.size
    with pdf.open(stream=data, filetype="pdf") as doc:
        if doc.needs_pass or not len(doc):
            raise ValueError("Нужен PDF с доступными страницами.")
        page = doc[index]
        return len(doc), (page.rect.width, page.rect.height)


def point(p):
    return round(p[0], 4), round(p[1], 4)


def detect_circle(items):
    if len(items) != 4 or any(i[0] != "c" for i in items):
        return None
    starts = [i[1] for i in items]
    cx = sum(p.x for p in starts) / 4
    cy = sum(p.y for p in starts) / 4
    center = (cx, cy)
    radius = math.dist(center, starts[0])
    if radius < 0.01:
        return None
    orientation = []
    for j, (_, a, b, c, d) in enumerate(items):
        if math.dist(d, starts[(j+1) % 4]) > 0.002:
            return None
        cross = (a.x-cx)*(d.y-cy) - (a.y-cy)*(d.x-cx)
        orientation.append(cross)
        if abs(abs(cross) / radius**2 - 1) > 0.003:
            return None
        for t in (0, 0.125, 0.25, 0.5, 0.75, 0.875):
            u = 1-t
            p = a*u**3 + b*(3*t*u*u) + c*(3*t*t*u) + d*t**3
            if abs(math.dist(center, p) - radius) > max(0.002, radius*0.001):
                return None
    if min(orientation)*max(orientation) <= 0:
        return None
    return point(center), radius


def extract_path(view, path, sheet):
    rect = path["rect"]
    x0, y0, x1, y1 = view.roi
    if rect.x1 < x0 or rect.x0 > x1 or rect.y1 < y0 or rect.y0 > y1:
        return
    items = path["items"]
    page_edges = {frozenset((point(a),point(b))) for a,b in (
        (sheet.tl,sheet.tr),(sheet.tr,sheet.br),(sheet.br,sheet.bl),(sheet.bl,sheet.tl))}
    background = (len(items) == 1 and items[0][0] == "re" and rect.contains(sheet)
                  or len(items) == 4 and all(i[0] == "l" for i in items)
                  and {frozenset((point(i[1]),point(i[2]))) for i in items} == page_edges)
    if path["type"] == "f" and background and path.get("seqno") == 0:
        return
    if not pdf.Rect(view.roi).contains(rect) and not (x0 <= rect.x0 <= rect.x1 <= x1 and y0 <= rect.y0 <= rect.y1 <= y1):
        view.issues.append("Граница области пересекла векторный путь. Выберите вид целиком.")
        return
    if path["type"] not in {"s", "fs"} or path.get("dashes", "[] 0").strip() not in ("[] 0", "[]0"):
        view.issues.append("В области есть заливка или штриховая линия. Уточните область вида.")
        return
    items = path["items"]
    circle = detect_circle(items)
    if circle:
        view.circles.append(circle)
        return
    subpath = []
    for item in items:
        kind = item[0]
        if kind == "l":
            a, b = map(point, item[1:3])
            if not subpath or a != subpath[-1]:
                subpath = [a]
            subpath.append(b)
            view.lines.append((a, b))
        elif kind in {"re", "qu"}:
            r = item[1]
            pts = list(map(point, [r.tl, r.tr, r.br, r.bl]))
            view.lines.extend(zip(pts, pts[1:] + pts[:1]))
            subpath = []
        else:
            view.issues.append("Найдена кривая, которую нельзя подтвердить как окружность.")
            return
    if path["closePath"] and len(subpath) > 2 and subpath[-1] != subpath[0]:
        view.lines.append((subpath[-1], subpath[0]))


def read_view(data, is_pdf, index, roi):
    if not is_pdf:
        image = raster(data)
        bounds = tuple(round(v) for v in roi)
        image = image.crop(bounds)
        image.thumbnail((1800, 1800))
        return View(image, bounds, "px", 1)
    with pdf.open(stream=data, filetype="pdf") as doc:
        page = doc[index]
        if page.rotation:
            page.remove_rotation()
        rect = pdf.Rect(roi)
        if rect.is_empty or not page.rect.contains(rect):
            raise ValueError("Область анализа выходит за страницу.")
        factor = min(3, 1800 / max(rect.width, rect.height))
        pix = page.get_pixmap(matrix=pdf.Matrix(factor, factor), clip=rect, alpha=False, colorspace=pdf.csRGB)
        view = View(Image.frombytes("RGB", (pix.width, pix.height), pix.samples), roi, "pt", index+1)
        view.render_box = (pix.x/factor, pix.y/factor, (pix.x+pix.width)/factor, (pix.y+pix.height)/factor)
        for path in page.get_drawings():
            extract_path(view, path, page.rect)
        view.vector = bool(view.lines or view.circles)
        if any((pdf.Rect(im["bbox"]) & rect).get_area() > 0 for im in page.get_image_info()):
            view.issues.append("В области есть растровое изображение. Полнота векторной геометрии не подтверждена.")
        for block in page.get_text("dict", clip=rect, flags=pdf.TEXTFLAGS_DICT & ~pdf.TEXT_PRESERVE_IMAGES)["blocks"]:
            for line in block.get("lines", []):
                spans = line["spans"]
                raw = "".join(s["text"] for s in spans).strip()
                match = DIM.fullmatch(raw)
                if match:
                    symbol, number, unit = match.groups()
                    kind = "R" if symbol.upper() == "R" else "Ø" if symbol else "линейный"
                    unit = {"mm":"мм", "cm":"см", "in":"дюйм"}.get((unit or "").lower(), unit)
                    value = None if number == "?" else float(number.replace(",", "."))
                    view.dimensions.append(Dimension(raw, value, unit, kind, index+1, tuple(line["bbox"]), "PDF"))
        return view
