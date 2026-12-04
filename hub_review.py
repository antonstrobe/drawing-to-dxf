"""Nominal dimension review for a symmetric tapered hub. All checked lengths are mm."""
import hashlib
import json
import math

import numpy as np
import streamlit as st


FIELDS=(
    ("Фланец",("межосевое расстояние","R торцов","ширина по Y","толщина основания","Ø креплений"),
     ("pitchRadius","lugRadius","flangeRadius","baseHeight","bolt"),(2,1,2,1,2)),
    ("Ступица",("Ø снизу","Ø сверху","Ø сквозного отверстия"),("foot","neck","bore"),(2,2,2)),
    ("Площадки креплений",("высота","R верхней кромки","R нижней кромки"),("padHeight","padTop","padBottom"),(1,1,1)),
    ("Расточка снизу",("Ø","глубина"),("counter","counterDepth"),(2,1)),
)


def hub_volume(p):
    s,r,R=p["pitchRadius"],p["lugRadius"],p["flangeRadius"]
    q=(R-r)/s
    t=math.sqrt(1-q*q)
    # Integrate the upper boundary of a quadrant: central arc, tangent, lug arc.
    sector=(math.asin(q)+q*t)/2
    quarter=R*R*sector+(s+q*r-q*R)*(R+r)*t/2+r*r*(math.pi/4-sector)
    volume=4*quarter*p["baseHeight"]
    foot,neck,pad=p["foot"],p["neck"],p["padHeight"]
    if pad:
        # The pad cross-section is a stadium united with the foot of the hub.
        nodes,weights=np.polynomial.legendre.leggauss(16)
        radii=p["padBottom"]+(nodes+1)*(p["padTop"]-p["padBottom"])/2
        y=np.minimum(foot,radii)
        extra=math.pi*foot**2-2*(y*np.sqrt(foot**2-y**2)+foot**2*np.arcsin(y/foot))
        volume+=pad*float(np.dot(weights,4*s*radii+math.pi*radii*radii+extra))/2
    rise=p["height"]-p["baseHeight"]-pad
    volume+=math.pi*rise*(foot*foot+foot*neck+neck*neck)/3
    volume-=math.pi*(p["height"]*p["bore"]**2+2*(p["baseHeight"]+pad)*p["bolt"]**2)
    if p["counter"]:
        volume-=math.pi*p["counterDepth"]*(p["counter"]**2-p["bore"]**2)
    return volume


def verify_hub(p,width):
    if not all(math.isfinite(v) and 0<=v<5000 for v in p.values()) or not math.isfinite(width) or width<=0:
        raise ValueError("Введите конечные положительные размеры в миллиметрах.")
    s,r,R=p["pitchRadius"],p["lugRadius"],p["flangeRadius"]
    if abs(2*(s+r)-width)>.05:
        raise ValueError("Габарит по X должен равняться межосевому расстоянию плюс два радиуса торца.")
    if not (0<R-r<s and 0<p["bolt"]<r and 0<p["bore"]<p["neck"]<p["foot"]<R and p["bolt"]+p["foot"]<s):
        raise ValueError("Окружности, боковые отверстия или конус выходят за границы фланца.")
    pad=p["padHeight"]
    if not 0<p["baseHeight"]<=p["baseHeight"]+pad<p["height"]:
        raise ValueError("Для конуса должна оставаться высота над фланцем и площадками.")
    if pad and not p["bolt"]<p["padTop"]<=p["padBottom"]<r:
        raise ValueError("Проверьте радиусы площадок и крепёжных отверстий.")
    if not pad and (p["padTop"] or p["padBottom"]):
        raise ValueError("При отсутствии площадок укажите три нуля.")
    if p["counter"] or p["counterDepth"]:
        if not (p["bore"]<p["counter"]<p["foot"] and 0<p["counterDepth"]<=p["baseHeight"]):
            raise ValueError("Проверьте диаметр и глубину нижней расточки. При её отсутствии укажите два нуля.")
    return {**p,"kind":"checkedHub","volume":hub_volume(p),"dims":[width,2*R,p["height"]]}


def review_hub(hub,key):
    with st.expander("Уточнить размеры подпятника для STEP"):
        st.caption("Проверьте симметрию, сквозные отверстия и коническую ступицу по исходному чертежу. Модель содержит номинальные поверхности и площадки. Скругления переходов и допуски требуют отдельной проработки.")
        width=st.number_input("Габарит фланца по X, мм",value=None,min_value=0.,key="hubX"+key)
        height=st.number_input("Общая высота по Z, мм",value=None,min_value=0.,key="hubZ"+key)
        if not width or not height:
            return
        shape=hub["shape"]
        scale=width/(2*(shape["pitchRadius"]+shape["lugRadius"]))
        estimated=scale*shape["height"]
        if abs(estimated-height)>max(.1,.035*height):
            st.warning(f"Конфликт масштаба. Высота по ширине изображения {estimated:.2f} мм, введено {height:g} мм.")
            return
        p={"height":height}
        for name,labels,keys,multipliers in FIELDS:
            st.caption("Порядок чисел в мм: "+", ".join(labels)+".")
            initial="  ".join(f"{shape[k]*m*scale:.2f}" for k,m in zip(keys,multipliers))
            value=st.text_input(name,initial,key=f"hub/{key}/{width}/{height}/{name}")
            try:
                numbers=[float(v.replace(",",".")) for v in value.split()]
                if len(numbers)!=len(keys):
                    raise ValueError
            except ValueError:
                st.warning(f"В поле «{name}» требуется чисел: {len(keys)}.")
                return
            p.update({k:v/m for k,v,m in zip(keys,numbers,multipliers)})
        try:
            model=verify_hub(p,width)
        except ValueError as exc:
            st.warning(str(exc))
            return
        fingerprint=hashlib.sha256(json.dumps(model,sort_keys=True).encode()).hexdigest()[:16]
        if st.checkbox("Подтверждаю номинальные размеры и упрощения подпятника",key=key+fingerprint):
            st.caption("✓ Размеры и форма подтверждены вручную.")
            return model
