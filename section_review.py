"""Review raster-derived prismatic geometry in millimetres before STEP export."""
import hashlib
import json
import math

import streamlit as st
from shapely.geometry import Point,box
from shapely.ops import unary_union


def verify_sections(adds,cuts,bores,width,depth):
    if not all(math.isfinite(v) and v>0 for v in (width,depth)) or not adds or any(len(b)!=6 or not all(math.isfinite(v) for v in b) or
                       any(b[i+3]-b[i]<=0 for i in range(3)) for b in adds+cuts):
        raise ValueError("Для каждого блока задайте конечные координаты и положительные длины.")
    height=max(b[5] for b in adds)
    for b in adds+cuts:
        if min(b[:3])<0 or any(b[i+3]>limit+.001 for i,limit in enumerate((width,depth,height))):
            raise ValueError("Граница блока выходит за габарит детали.")
    if any(abs(a-b)>.01 for a,b in zip(
            [min(p[i] for p in adds) for i in range(3)]+[max(p[i+3] for p in adds) for i in range(2)],
            [0,0,0,width,depth])):
        raise ValueError("Исправьте габарит основания в таблице по обоим подтверждённым размерам.")
    for i,(x,y,r) in enumerate(bores):
        if not all(math.isfinite(v) for v in (x,y,r)) or r<=0:
            raise ValueError("Радиус отверстия должен быть положительным.")
        if any(math.hypot(x-u,y-v)<=r+s for u,v,s in bores[:i]):
            raise ValueError("Отверстия пересекаются или касаются.")
    zlevels=sorted({b[i] for b in adds+cuts for i in (2,5)})
    expected=0
    hits=set()
    for z0,z1 in zip(zlevels,zlevels[1:]):
        z=(z0+z1)/2
        def footprint(blocks):
            return unary_union([box(b[0],b[1],b[3],b[4]) for b in blocks if b[2]<z<b[5]])
        material=footprint(adds).difference(footprint(cuts))
        area=material.area
        if area<=0:
            raise ValueError("Пустое сечение между высотами разделяет деталь.")
        for i,(x,y,r) in enumerate(bores):
            center=Point(x,y)
            if material.boundary.distance(center)<=r+.00001:
                raise ValueError(f"Отверстие №{i+1} касается границы или пересекает стенку.")
            if material.contains(center):
                area-=math.pi*r*r
                hits.add(i)
        expected+=area*(z1-z0)
    if len(hits)!=len(bores) or expected<=0:
        raise ValueError("Один из цилиндров проходит мимо тела или отсутствует объём.")
    return dict(kind="reviewed",adds=adds,cuts=cuts,bores=bores,height=height,
                dims=[width,depth,height],volume=expected)


def review(draft,key):
    with st.expander("Уточнить размеры для STEP"):
        st.caption("Начало координат в нижнем левом углу вида сверху. X вправо, Y вверх, Z от основания. Введите два подписанных габарита этого вида.")
        width=st.number_input("Габарит по X, мм",min_value=0.,value=None,key="width"+key)
        depth=st.number_input("Контрольный габарит по Y, мм",min_value=0.,value=None,key="depth"+key)
        if not width or not depth:
            return
        scale=width/100
        projected=draft["adds"][0][4]*scale
        if abs(projected-depth)>max(.1,depth*.035):
            st.warning(f"Конфликт масштаба. По ширине получается глубина {projected:.2f} мм, введено {depth:g} мм.")
            return
        st.caption("Сверьте каждую координату и радиус с документацией. Начальные значения оценены по пикселям. Блоки добавления объединяются, затем удаляются выборки и сквозные отверстия.")
        tables=[]
        for field,title,columns in (("adds","Материал",["X₁","Y₁","Z₁","X₂","Y₂","Z₂"]),
                                   ("cuts","Выборки",["X₁","Y₁","Z₁","X₂","Y₂","Z₂"]),
                                   ("bores","Сквозные отверстия",["X","Y","R"])):
            initial="\n".join("  ".join(f"{v*scale:.2f}" for v in row) for row in draft[field])
            values=st.text_area(title+" ("+"  ".join(columns)+"), мм",initial,height=75,
                                key=f"{key}/{field}/{width}/{depth}",help="Одна строка на элемент. Разделяйте координаты пробелами.")
            try:
                rows=[[float(v.replace(",",".")) for v in row.split()] for row in values.splitlines() if row.strip()]
                if len(rows)>64 or any(len(row)!=len(columns) for row in rows):
                    raise ValueError
            except ValueError:
                st.warning(f"Проверьте поле «{title}». Ожидается чисел в каждой строке: {len(columns)}.")
                return
            tables.append(rows)
        try:
            model=verify_sections(*tables,width,depth)
        except (ValueError,TypeError) as error:
            st.warning(str(error))
            return
        digest=hashlib.sha256(json.dumps(model,sort_keys=True).encode()).hexdigest()[:16]
        if st.checkbox("Подтверждаю все элементы и их размеры по чертежу",key=key+digest,
                       help="Разрешает проверку модели и подготовку STEP с указанными координатами в миллиметрах."):
            st.caption("✓ Геометрия подтверждена.")
            return model
