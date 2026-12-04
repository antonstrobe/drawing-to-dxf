"""Inline local Cascade Studio viewport. Only confirmed dimensions enable STEP."""
import base64
import hashlib
import json
from pathlib import Path

import streamlit as st
from streamlit.components.v1 import declare_component

from cad import profile_mm

ROOT = Path(__file__).parent
assets = declare_component("kernel", path=str(ROOT/"runtime/cascade"))
panel = declare_component("viewer", path=str(ROOT/"desktop/solid"))


def encode(model):
    raw = json.dumps(model, separators=(",", ":"), allow_nan=False).encode("ascii")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def show(g, draft, scale, thickness, issue, method, reviewed=None):
    if reviewed:
        model=reviewed
        st.caption("Габариты и элементы в миллиметрах подтверждены вручную. CAD-ядро повторно открывает STEP и сверяет тело.")
    elif g is not None:
        span = max(g.bounds[2]-g.bounds[0],g.bounds[3]-g.bounds[1])
        factor = scale or 100/span
        loops,circles = profile_mm(g,factor)
        checked = bool(scale and thickness)
        model = {"kind":"solid" if checked else "draft","loops":loops,"circles":circles,
                 "thickness":thickness if checked else span*factor*0.065}
        if not checked:
            st.caption("Профиль из PDF. Глубина условная до подтверждения масштаба и ввода толщины.")
    elif draft and draft.get("hub"):
        hub=draft["hub"]
        model={"kind":"hub",**hub["shape"]}
        st.caption(f"Черновик по плану и разрезу. Фланец, коническая ступица, центральное и два боковых отверстия. "
                   f"Совпали {hub['passes']} из 3 проходов. Размеры оценены по изображению.")
        st.caption("Для STEP укажите габариты и проверьте размеры в форме под моделью.")
    elif draft and draft.get("sections"):
        sections = draft["sections"]
        model = {k:sections[k] for k in ("adds","cuts","bores","height")} | {"kind":"sections"}
        st.caption(f"Черновик по совмещённым видам. Объёмов материала: {len(model['adds'])}, "
                   f"выборок: {len(model['cuts'])}, отверстий: {len(model['bores'])}. "
                   f"Согласованных проходов: {sections['passes']} из 3. Размеры оценены по пикселям, отверстия приняты сквозными.")
    elif draft and method == "По изометрии" and draft.get("iso"):
        iso = draft["iso"]
        shape = iso["shape"]
        model = {k:shape[k] for k in ("base","wall","base_depth","wall_depth")} | {"kind":"faces"}
        st.caption(f"Черновик по видимым граням. Силуэт согласован на {shape['agreement']:.0%}, "
                   f"устойчивых проходов: {iso['passes']} из 3. Толщины оценены по изображению, отверстия приняты сквозными.")
    elif draft:
        model = {"kind":"views","profiles":draft["profiles"],"size":draft["size"]}
        count = len(draft["profiles"])
        names = {"front":"спереди","top":"сверху","side":"сбоку"}
        st.caption("Черновик по силуэтам: " + ", ".join(names[k] for k in draft["profiles"]) + ". " +
                   (f"Совпадение обратных проекций {draft['fit']}%. " if count>1 else "Глубина условная. ") +
                   f"Контур согласован в {draft['passes']} из 3 проходов.")
        if draft["depth_mismatch"]:
            st.caption("Глубина на видах сверху и сбоку расходится. В предпросмотре виды совмещены по габариту.")
        if draft["passes"]<2 or draft["fit"]<90:
            st.caption("Есть расхождения. Сверьте виды и уточните область анализа.")
    else:
        st.info("Устойчивый профиль не найден. Выделите вид детали целиком в «Область анализа».")
        if issue:
            st.caption(issue)
        return
    token = encode(model)
    if len(token)>1500000:
        st.warning("Слишком много точек. Выделите меньшую область для 3D.")
        return
    version = hashlib.sha256(token.encode("ascii")).hexdigest()[:20]
    url = f"http://127.0.0.1:8517/component/{panel.name}/view.html?v={version}#{token}"
    st.iframe(url, height=395, alt="Вращаемая 3D-модель детали")
