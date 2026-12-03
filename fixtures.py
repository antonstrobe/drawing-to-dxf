"""Синтетические контрольные чертежи. Координаты отверстий заданы в мм от низа слева."""
from pathlib import Path
import pymupdf as pdf
from PIL import Image

ROOT = Path(__file__).parent
EXAMPLES = ROOT / "examples"
EXAMPLES.mkdir(exist_ok=True)


def sheet(name, vertices, holes, factor, width, height, size_label):
    doc = pdf.open()
    left, top = 60, 55
    h = max(y for _,y in vertices)
    w = max(x for x,_ in vertices)
    page = doc.new_page(width=left+factor*w+100, height=top+factor*h+65)
    ink = (0.91,0.93,0.97)
    paper = (0.075,0.095,0.12)
    page.draw_rect(page.rect,color=None,fill=paper)
    def xy(x,y):
        return left+x*factor, top+(h-y)*factor
    shape = page.new_shape()
    shape.draw_polyline([xy(x,y) for x,y in vertices])
    shape.finish(closePath=True, color=ink, width=1.6)
    shape.commit()
    for x,y,r in holes:
        page.draw_circle(xy(x,y),r*factor,color=ink,width=1.4)
    for pos,txt in [((left+w*factor/2-18,top-12),width),
                    ((left+w*factor+9,top+h*factor/2),height),
                    ((left+10,top+h*factor+29),size_label)]:
        page.insert_text(pos,txt,color=ink,fontsize=14)
    doc.save(EXAMPLES/name)
    doc.close()


if __name__ == "__main__":
    sheet("plate-120x70.pdf",[(0,0),(120,0),(120,70),(0,70)],
          [(15,15,5),(105,15,5),(15,55,5),(105,55,5)],3,"120 mm","70 mm","4 x Ø10 mm")
    sheet("step-80x50.pdf",[(0,0),(80,0),(80,30),(52,30),(52,50),(0,50)],
          [(22,20,6)],2,"80 mm","50 mm","R6 mm")
    Image.new("RGB",(640,360),(148,148,148)).save(EXAMPLES/"unreadable.png")

