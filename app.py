import base64
import hashlib
import io
import math
import re
from pathlib import Path

import streamlit as st
from PIL import ImageDraw

from hub_preview import draw_hub
from hub_review import review_hub
from section_review import review as review_sections
from preview_panel import show as show_part, encode
from raster_preview import reconstruct
from cad import profile_mm, export_dxf, geometry, scale_for
from drawing import metadata, read_view
from vision import MODEL, recognize
from model_install import setup_panel

ROOT = Path(__file__).parent
EXAMPLES = {"Пластина 120 × 70": "plate-120x70.pdf", "Ступенчатая пластина": "step-80x50.pdf"}
FACTORS = {"мм": 1.0, "см": 10.0, "дюйм": 25.4}
st.set_page_config(page_title="Чертёж → DXF", layout="wide")
st.html("""<style>
.stMainBlockContainer{padding-top:1.6rem}
[data-testid="stToolbar"],[data-testid="stMainMenu"] {display:none}
.st-key-source_row [data-testid="stHorizontalBlock"] {gap:16px;align-items:flex-end}
.st-key-source_row [data-testid="stColumn"] {min-width:0}
.st-key-source_row [data-testid="stFileUploaderDropzoneInstructions"] {display:none}
.st-key-source_row [data-testid="stFileUploaderDropzone"] {
    box-sizing:border-box;height:44px;min-height:44px;padding:0;gap:0;overflow:hidden
}
.st-key-source_row [data-testid="stFileUploaderDropzone"] button p {font-size:0}
.st-key-source_row [data-testid="stFileUploaderDropzone"] button p::after {content:"Выбрать файл";font-size:1rem}
.st-key-source_row [data-testid="stFileUploaderDropzone"]:has([data-testid="stFileUploaderDropzoneInstructions"]) {
    border:0;background:transparent
}
.st-key-source_row [data-testid="stFileUploaderDropzone"]:has([data-testid="stFileUploaderDropzoneInstructions"]) > span {width:100%;display:block}
.st-key-source_row [data-testid="stFileUploaderDropzone"]:has([data-testid="stFileUploaderDropzoneInstructions"]) button {
    width:100%;height:44px
}
.st-key-source_row [data-testid="stSelectbox"] [role="group"],
.st-key-source_row [data-testid="stButton"] button {box-sizing:border-box;min-height:44px;height:44px}
@media(min-width:641px) {
    .st-key-source_row [data-testid="stHorizontalBlock"] {display:grid;grid-template-columns:repeat(3,minmax(0,1fr))}
    .st-key-source_row [data-testid="stColumn"] {width:100%;max-width:100%}
}
</style>""")
st.title("Чертёж → DXF")
st.caption("Чертёж и 3D-модель · локальная Gemma 4 · экспорт в миллиметрах")
ss = st.session_state


def set_source(name, data):
    ss.source = (name, data)
    # The content digest, page and region select the cached analysis.


def uploaded(key):
    f = ss[key]
    if f:
        set_source(f.name, f.getvalue())
    else:
        ss.pop("source",None)
        ss.pop("active",None)


def load_example(choice):
    name = EXAMPLES[choice]
    set_source(name,(ROOT/"examples"/name).read_bytes())
    ss.upload_index = ss.get("upload_index",0)+1


def preview(view, g, a, b, zoom, overlay, dimensions, draft):
    img = view.image.copy()
    draw = ImageDraw.Draw(img)
    x,y,r,s = view.render_box or view.roi
    def xy(p):
        return ((p[0]-x)*img.width/(r-x), (p[1]-y)*img.height/(s-y))
    if overlay:
        if draft:
            for label,(left,top,width,height) in draft["boxes"].items():
                draw.rectangle((left,top,left+width-1,top+height-1),outline="#4bdeb0",width=2)
                draw.text((left+3,top+3),{"front":"F","top":"T","side":"S","iso":"ISO"}[label],fill="white",stroke_width=1,stroke_fill="black")
        if draft and draft.get("hub"):
            draw_hub(draw,draft["hub"])
        for p,q in view.lines:
            draw.line((xy(p),xy(q)),fill="#4bdeb0",width=3)
        for i, ((cx,cy),rad) in enumerate(view.circles,1):
            box = [xy((cx-rad,cy-rad)),xy((cx+rad,cy+rad))]
            draw.ellipse(box,outline="#44c8ff",width=3)
            draw.text(xy((cx,cy)),f"C{i}",fill="#36bffa",stroke_width=1,stroke_fill="black")
        for i,d in enumerate(dimensions,1):
            if d.box:
                left,top,right,bottom = d.box
                box = [xy((left,top)),xy((right,bottom))]
                draw.rectangle(box,outline="#ffba73",width=2)
                draw.text(box[0],str(i),fill="white",stroke_width=1,stroke_fill="black")
        if g and a is not None and b is not None:
            draw.line((xy(a),xy(b)), fill="#d897ff",width=2)
            for name,p in (("A",a),("B",b)):
                u,v = xy(p)
                draw.ellipse((u-5,v-5,u+5,v+5), fill="#d897ff")
                draw.text((u+6,v+3),name,fill="white",stroke_width=1,stroke_fill="black")
    buf = io.BytesIO()
    img.save(buf,format="PNG")
    encoded = base64.b64encode(buf.getvalue()).decode("ascii")
    st.html(f'<div style="overflow:auto;max-height:68vh;border:1px solid #43505c"><img alt="Выбранная область чертежа" style="display:block;width:{zoom}%;max-width:none" src="data:image/png;base64,{encoded}"></div>')


upload_col, example_col, button_col = st.container(key="source_row").columns(3,vertical_alignment="bottom")
upload_key = f"upload{ss.get('upload_index',0)}"
upload_col.file_uploader("PDF, PNG или JPEG до 25 МБ",type=["pdf","png","jpg","jpeg"],key=upload_key,on_change=uploaded,args=(upload_key,))
choice = example_col.selectbox("Тестовый чертёж",list(EXAMPLES))
button_col.button("Загрузить пример",on_click=load_example,args=(choice,),width="stretch")
if "source" not in ss:
    setup_panel(st)
    st.info("Загрузите файл или выберите тестовый чертёж.")
    st.stop()
name,data = ss.source
digest = hashlib.sha256(data).hexdigest()
is_pdf = data.startswith(b"%PDF-") or name.lower().endswith(".pdf")
try:
    count, size = metadata(data,is_pdf)
    page = st.number_input("Страница PDF",1,count,1,disabled=count==1,key=f"page{digest}")
    if page != 1:
        _,size = metadata(data,is_pdf,page-1)
    w,h = size
    with st.expander("Область анализа"):
        rx = st.slider("Границы по горизонтали, %",0,100,(0,100),key=f"x{digest}{page}")
        ry = st.slider("Границы по вертикали, %",0,100,(0,100),key=f"y{digest}{page}")
    roi = (rx[0]*w/100,ry[0]*h/100,rx[1]*w/100,ry[1]*h/100)
    if min(roi[2]-roi[0],roi[3]-roi[1]) < 1:
        raise ValueError("Увеличьте область анализа.")
    identity = (digest,page,roi)
    if ss.get("active") != identity:
        view = read_view(data,is_pdf,page-1,roi)
        ss.active,ss.view = identity,view
        ss.analysis = None
        ss.problem = None
        ss.auto_read = True
        ss.pop("verified",None)
        ss.pop("shape_draft",None)
        ss.version = ss.get("version",0)+1
    view = ss.view
except Exception as error:
    st.error(f"Не удалось прочитать страницу. {error}")
    st.stop()

left,right = st.container(key="drawing_workspace").columns([1,1])
g = None
try:
    g = geometry(view)
    issue = None
except ValueError as error:
    issue = str(error)

if "shape_draft" not in ss:
    ss.shape_draft = None if g else reconstruct(view.image)
draft = ss.shape_draft
with right:
    st.subheader("3D-модель детали")
    method = "По сечениям" if draft and draft.get("sections") else "По проекциям"
    if draft and draft.get("iso"):
        method = "По изометрии"
        if draft.get("profiles"):
            method = st.selectbox("Построение модели",["По изометрии","По проекциям"],key=f"method{digest}{page}{roi}")
    panel_slot = st.empty()
    thickness = st.number_input("Толщина детали, мм", min_value=0.0, value=None, step=0.5,
                                format="%.3f", placeholder="По документации", disabled=g is None,
                                key=f"thickness{digest}{page}{roi}")

    reviewed = None
    if draft and draft.get("hub") and not ss.get("auto_read"):
        reviewed = review_hub(draft["hub"], f"{digest}/{page}/{roi}")
    if draft and draft.get("sections") and not ss.get("auto_read"):
        reviewed = review_sections(draft["sections"], f"{digest}/{page}/{roi}")

def display_part(scale=None):
    with panel_slot.container():
        show_part(g,draft,scale,thickness,issue,method,reviewed)

with st.container():
    st.subheader("Распознавание")
    st.text(f"{MODEL} · страница {page} · {name}")
    requested = st.button("Распознать",type="primary",help="Повторно прочитать подписи выбранной области.")
    if requested:
        ss.auto_read = True
    if ss.get("auto_read",False):
        ss.analysis = None
        ss.problem = None
        ss.pop("verified",None)
        ss.version += 1
        display_part()
        with left:
            st.subheader("Чертёж")
            preview(view,g,None,None,100,True,view.dimensions,draft)
        setup_panel(st)
        with st.spinner("Gemma читает выбранную область..."):
            try:
                ss.analysis = recognize(view)
            except ValueError as error:
                ss.problem = str(error)
        ss.auto_read = False
        st.rerun()
    setup_panel(st)
    if ss.problem:
        st.error(ss.problem)
    if ss.analysis:
        reading,hypotheses,stats = ss.analysis
        st.caption(f"Получен ответ Gemma. Подписей: {len(hypotheses)}.")
        st.text(reading.view)
        if reading.unclear:
            st.text(reading.unclear)
    else:
        hypotheses = []
    if issue:
        st.warning(issue)
    a = b = None
    if g:
        st.subheader("Опорный отрезок")
        points = g.anchors()
        x0,y0,x1,y1 = g.bounds
        ends = next((((x0,y),(x1,y)) for y in (y0,y1) if (x0,y) in points and (x1,y) in points), tuple(points[:2]))
        fmt = lambda p: f"({p[0]:g}, {p[1]:g}) {view.unit}"
        p1,p2 = st.columns(2)
        a = p1.selectbox("Точка A",points,index=points.index(ends[0]),format_func=fmt,key=f"a{ss.version}")
        b = p2.selectbox("Точка B",points,index=points.index(ends[1]),format_func=fmt,key=f"b{ss.version}")
        st.caption("Начало координат страницы сверху слева. Отрезок A-B показан фиолетовым.")
with left:
    st.subheader("Чертёж")
    z,o = st.columns(2)
    zoom = z.select_slider("Увеличение, %",options=[75,100,150,200,300],value=100)
    overlay = o.checkbox("Показать геометрию",value=True,help="Переключает слой найденных линий, окружностей, подписей и опорного отрезка.")
    o.caption("✓ Слой включён" if overlay else "Слой выключен")
    preview(view,g,a,b,zoom,overlay,view.dimensions+hypotheses,draft)

dims = view.dimensions+hypotheses
st.subheader("Размеры и источники")
if not dims:
    st.info("Читаемых размеров нет.")
rows = []
for i,d in enumerate(dims,1):
    rows.append({"№":i,"Подпись":d.label,"Значение":d.value,"Ед.":d.unit,"Тип":d.kind,
                 "Стр.":d.page,f"Область ({view.unit})": None if d.box is None else ", ".join(f"{n:.1f}" for n in d.box),
                 "Источник":d.source,"Статус":d.status,"Элемент по версии Gemma":d.relation})
table = st.empty()

def stop_with_table(message=None):
    display_part()
    if rows:
        table.dataframe(rows,hide_index=True)
    if message:
        st.info(message)
    st.download_button("Скачать DXF",data=b"",file_name="drawing.dxf",disabled=True)
    st.stop()

if ss.analysis and not g and dims:
    st.subheader("Сверка подписей черновика")
    with st.form(f"draft{ss.version}"):
        corrections = []
        for i,d in enumerate(dims,1):
            st.text(f"№{i}. {d.label} ({d.source})")
            v,u,k = st.columns(3)
            number = v.number_input(f"Значение №{i}",min_value=0.0,value=d.value,format="%.3f")
            units = ["Не указана",*FACTORS]
            unit = u.selectbox(f"Единица №{i}",units,index=units.index(d.unit) if d.unit in units else 0)
            kinds = ["линейный","Ø","R"]
            kind = k.selectbox(f"Тип №{i}",kinds,index=kinds.index(d.kind))
            corrections.append((number,unit,kind))
        if st.form_submit_button("Сохранить исправления черновика"):
            ss.draft = (ss.version,corrections)
    if ss.get("draft",(None,))[0] == ss.version:
        for row,(number,unit,kind) in zip(rows,ss.draft[1]):
            row.update({"Значение":number,"Ед.":unit,"Тип":kind,
                        "Статус":"Сверено вручную" if number and unit in FACTORS else "Нет данных"})
    stop_with_table()
if not ss.analysis or not g or not dims:
    stop_with_table("Для проверки нужны векторный вид, размеры и успешное распознавание.")

# Гипотезы используются только по явному выбору. Исходная подпись всегда видна.
ids = list(range(len(view.dimensions)))
hyp_ids = list(range(len(view.dimensions),len(dims)))
label_for = lambda i: f"{i+1}. {dims[i].label or '?'} ({dims[i].source})"
if hyp_ids:
    ids += st.multiselect("Гипотезы Gemma для ручной сверки",hyp_ids,placeholder="Выберите подписи",format_func=label_for,key=f"hyp{ss.version}")
if not ids:
    stop_with_table("Выберите подпись для ручной сверки.")
st.subheader("Калибровка и сверка")
ref = st.selectbox("Подпись для длины A-B",ids,format_func=label_for,key=f"ref{ss.version}")
features = g.features()
checks = []
length = None
errors = []
edits = []
for i in ids:
    d = dims[i]
    prefix = f"{ss.version}_{i}"
    st.text(label_for(i))
    val_col,unit_col,type_col,target_col = st.columns([1,1,1,1.7])
    value = val_col.number_input(f"Значение №{i+1}",min_value=0.0,value=d.value,step=0.1,format="%.3f",key="v"+prefix)
    units = ["Выберите",*FACTORS]
    unit = unit_col.selectbox(f"Единица №{i+1}",units,index=units.index(d.unit) if d.unit in units else 0,key="u"+prefix)
    kinds = ["линейный","Ø","R"]
    kind = type_col.selectbox(f"Тип №{i+1}",kinds,index=kinds.index(d.kind),key="k"+prefix)
    multiple = re.match(r"\s*(\d+)\s*[xх×]",d.label,re.I)
    group = kind in {"Ø","R"} and multiple and int(multiple[1]) == len(g.circles)
    targets = [k for k,(t,_) in features.items() if t == kind]
    suggested = "Выберите"
    if kind == "линейный" and d.box:
        x0,y0,x1,y1 = g.bounds
        if d.box[3] < y0 or d.box[1] > y1:
            suggested = "Ширина"
        elif d.box[0] > x1 or d.box[2] < x0:
            suggested = "Высота"
    if group:
        targets.insert(0,"Все окружности")
        suggested = targets[0]
    elif len(targets) == 1:
        suggested = targets[0]
    if i == ref:
        target = "Отрезок A-B"
        target_col.text_input("Опорный элемент",target,disabled=True)
    else:
        options = ["Выберите",*targets,"Исключить подпись"]
        target = target_col.selectbox(f"Элемент №{i+1}", options,index=options.index(suggested),
                                      key="t"+prefix+kind)
    edits.append((i,value,unit,kind,target))
    if target == "Исключить подпись":
        continue
    if not value or unit not in FACTORS or target == "Выберите":
        errors.append("Нет масштаба. Задайте положительную длину A-B и единицу." if i == ref else f"№{i+1}: уточните значение, единицу и элемент.")
        continue
    mm = value*FACTORS[unit]
    if i == ref:
        length = mm
        if kind != "линейный":
            center_match = any(abs(math.dist(a,b)-(2 if kind=="Ø" else 1)*r)<0.001 and
                               (kind=="Ø" and abs(math.dist(a,c)-r)<0.001 and abs(math.dist(b,c)-r)<0.001
                                or kind=="R" and (a==c or b==c)) for c,r in g.circles)
            if not center_match:
                errors.append("Опорные точки не задают выбранный радиус или диаметр.")
    elif target == "Все окружности":
        checks.extend((f"{kind} C{n+1}",mm) for n in range(len(g.circles)))
    else:
        checks.append((target,mm))

signature = (ss.version,a,b,ref,tuple(edits))
if ss.get("verified", (None,))[0] != signature:
    ss.pop("verified",None)
if st.button("Подтвердить геометрию и размеры",help="Подтверждает показанный контур, опорный отрезок и выбранные подписи. Проверяет масштаб и повторно открывает DXF."):
    try:
        if errors:
            raise ValueError(" ".join(errors))
        scale = scale_for(g,a,b,length,checks)
        ss.verified = (signature,export_dxf(g,scale),scale)
    except ValueError as error:
        st.error(str(error))
if "verified" not in ss:
    stop_with_table("Проверка ожидает подтверждения геометрии и размеров.")
for i,value,unit,kind,target in edits:
    rows[i].update({"Значение":value,"Ед.":unit,"Тип":kind,"Статус":"Исключён" if target=="Исключить подпись" else "Подтверждён","Элемент":target})
table.dataframe(rows,hide_index=True)
st.success(f"Проверено. Масштаб {ss.verified[2]:.6g} мм/{view.unit}. DXF повторно открыт.")
st.download_button("Скачать DXF",ss.verified[1],file_name=f"{Path(name).stem}-p{page}.dxf",mime="application/dxf")

display_part(ss.verified[2])
if thickness and math.isfinite(thickness):
    loops, circles = profile_mm(g, ss.verified[2])
    token = encode({"loops":loops,"circles":circles,"thickness":thickness})
    if len(token)<1500000:
        st.link_button("Открыть 3D в Cascade Studio", "http://127.0.0.1:8517/cascade#" + token)
