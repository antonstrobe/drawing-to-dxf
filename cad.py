"""Проверки топологии, независимый масштаб и выпуск DXF в миллиметрах."""
import io
import math
from collections import defaultdict
from dataclasses import dataclass

import ezdxf
from shapely.geometry import Point, Polygon


def contours(lines):
    edges = defaultdict(list)
    for a, b in lines:
        if a == b or b in edges[a]:
            raise ValueError("Нулевой или повторяющийся отрезок.")
        edges[a].append(b)
        edges[b].append(a)
    for p, neighbors in edges.items():
        if len(neighbors) != 2:
            raise ValueError(f"Контур не замкнут или имеет ветвление у точки {p}.")
    remaining = set(edges)
    loops = []
    while remaining:
        start = min(remaining)
        points = [start]
        previous, current = start, edges[start][0]
        while current != start:
            points.append(current)
            a, b = edges[current]
            previous, current = current, b if previous == a else a
        remaining.difference_update(points)
        if len(points) < 3 or not Polygon(points).is_valid or Polygon(points).area <= 0:
            raise ValueError("Контур вырожден или пересекает сам себя.")
        loops.append(points)
    return sorted(loops, key=lambda p: Polygon(p).area, reverse=True)


@dataclass
class Geometry:
    loops: list
    circles: list
    bounds: tuple

    def features(self):
        x0, y0, x1, y1 = self.bounds
        features = {"Ширина": ("линейный", x1-x0), "Высота": ("линейный", y1-y0)}
        for i, (_, r) in enumerate(self.circles, 1):
            features[f"Ø C{i}"] = ("Ø", 2*r)
            features[f"R C{i}"] = ("R", r)
        return features

    def anchors(self):
        pts = {p for loop in self.loops for p in loop}
        for (x, y), r in self.circles:
            pts.update([(x-r, y), (x+r, y), (x, y-r), (x, y+r), (x, y)])
        return sorted(pts, key=lambda p: (p[1], p[0]))


def geometry(view):
    if not view.vector:
        raise ValueError("Растровый ввод. Проверяемых векторных примитивов нет, экспорт отключён.")
    if view.issues:
        raise ValueError(" ".join(dict.fromkeys(view.issues)))
    loops = contours(view.lines)
    circles = view.circles
    if not loops:
        if len(circles) != 1:
            raise ValueError("Для нескольких отверстий нужен один внешний многоугольный контур.")
        (x, y), r = circles[0]
        return Geometry([], circles, (x-r, y-r, x+r, y+r))
    outer = Polygon(loops[0])
    holes = [Polygon(p) for p in loops[1:]]
    for i, hole in enumerate(holes):
        if not outer.contains_properly(hole) or any(hole.intersects(other) for other in holes[:i]):
            raise ValueError("Внутренний контур пересекает границу или другой контур.")
    for i, (c, r) in enumerate(circles):
        p = Point(c)
        if not outer.contains(p) or p.distance(outer.boundary) <= r:
            raise ValueError(f"Отверстие C{i+1} выходит за контур или касается его.")
        if any(p.distance(hole) <= r for hole in holes) or any(math.dist(c, b) <= r+s for b,s in circles[:i]):
            raise ValueError(f"Отверстие C{i+1} пересекает другое отверстие.")
    return Geometry(loops, circles, outer.bounds)


def scale_for(g, a, b, length, checks):
    if not length or not math.isfinite(length) or length <= 0 or a == b:
        raise ValueError("Нет масштаба. Нужны две разные точки и положительная длина в мм.")
    if a not in g.anchors() or b not in g.anchors():
        raise ValueError("Опорные точки не принадлежат выбранной геометрии.")
    scale = length / math.dist(a, b)
    independent = False
    for target, mm in checks:
        if not mm or not math.isfinite(mm) or mm <= 0:
            raise ValueError("Один из контрольных размеров не задан.")
        _, dist = g.features()[target]
        actual = scale * dist
        if abs(actual-mm) > max(0.10, mm*0.005):
            raise ValueError(f"Конфликт размеров. {target}: по геометрии {actual:.3f} мм, введено {mm:g} мм.")
        # Одинаковый опорный отрезок нельзя использовать для собственной проверки.
        dx, dy = abs(b[0]-a[0]), abs(b[1]-a[1])
        same = (target == "Ширина" and dy < 0.001 and abs(dx-dist) < 0.001
                or target == "Высота" and dx < 0.001 and abs(dy-dist) < 0.001)
        if target.startswith(("Ø ", "R ")):
            center, radius = g.circles[int(target.split("C")[1])-1]
            on_circle = [abs(math.dist(p, center)-radius) < 0.001 for p in (a,b)]
            same = (all(on_circle) and abs(math.dist(a,b)-2*radius)<0.001
                    or (a == center or b == center) and any(on_circle))
        independent |= not same
    if not independent:
        raise ValueError("Нужен второй подтверждённый размер на независимом элементе.")
    return scale


def profile_mm(g, scale):
    x0, _, _, y1 = g.bounds

    def xy(p):
        return ((p[0]-x0)*scale, (y1-p[1])*scale)

    loops = [[xy(p) for p in loop] for loop in g.loops]
    circles = [(xy(p), r*scale) for p, r in g.circles]
    return loops, circles


def export_dxf(g, scale):
    loops, circles = profile_mm(g, scale)
    doc = ezdxf.new("R2010", units=ezdxf.units.MM)
    doc.header["$MEASUREMENT"] = 1
    model = doc.modelspace()
    for loop in loops:
        model.add_lwpolyline(loop, close=True)
    for center, radius in circles:
        model.add_circle(center, radius)
    buffer = io.StringIO()
    doc.write(buffer)
    data = buffer.getvalue().encode(doc.output_encoding)
    reopened = ezdxf.read(io.StringIO(data.decode(doc.output_encoding)))
    audit = reopened.audit()
    entities = list(reopened.modelspace())
    if reopened.units != ezdxf.units.MM or audit.errors or audit.fixes or len(entities) != len(loops)+len(circles):
        raise ValueError("Повторное чтение DXF: не прошла проверка единиц, структуры или количества.")
    for entity, expected in zip(entities, loops):
        if entity.dxftype() != "LWPOLYLINE" or not entity.closed:
            raise ValueError("Повторное чтение DXF: потеря замыкания.")
        pts = entity.get_points("xy")
        if len(pts) != len(expected) or any(math.dist(a,b)>1e-7 for a,b in zip(pts,expected)):
            raise ValueError("Повторное чтение DXF: изменены вершины.")
    for entity, (center, radius) in zip(entities[len(loops):], circles):
        if (entity.dxftype() != "CIRCLE" or math.dist(tuple(entity.dxf.center)[:2],center)>1e-7
                or abs(entity.dxf.radius-radius)>1e-7):
            raise ValueError("Повторное чтение DXF: изменена окружность.")
    return data

