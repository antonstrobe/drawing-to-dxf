"""Приёмка геометрии и отказов, без сетевого доступа."""
import io
import unittest
from pathlib import Path

import ezdxf
import httpx
import pymupdf as pdf
from PIL import Image

from cad import export_dxf, geometry, scale_for
from drawing import metadata, read_view
from vision import recognize

ROOT = Path(__file__).parent
EXAMPLES = ROOT/"examples"
RESULTS = ROOT/"results"


def read_file(name):
    data = (EXAMPLES/name).read_bytes()
    is_pdf = name.endswith(".pdf")
    _,size = metadata(data,is_pdf)
    return read_view(data,is_pdf,0,(0,0,*size))


def verify_file(data, vertices, circles):
    doc = ezdxf.read(io.StringIO(data.decode("cp1252")))
    assert doc.units == 4 and not doc.audit().has_errors
    m = doc.modelspace()
    paths = list(m.query("LWPOLYLINE"))
    assert len(paths) == 1 and paths[0].closed
    pts = {(round(x,4),round(y,4)) for x,y in paths[0].get_points("xy")}
    assert pts == set(vertices), pts
    found = sorted((round(e.dxf.center.x,4),round(e.dxf.center.y,4),round(e.dxf.radius,4)) for e in m.query("CIRCLE"))
    assert found == sorted(circles), found


PLATE = ([(0,0),(120,0),(120,70),(0,70)],[(15,15,5),(105,15,5),(15,55,5),(105,55,5)])
STEP = ([(0,0),(80,0),(80,30),(52,30),(52,50),(0,50)],[(22,20,6)])


class Acceptance(unittest.TestCase):
    def setUp(self):
        self.v = read_file("plate-120x70.pdf")
        self.g = geometry(self.v)
        self.a,self.b = self.g.anchors()[:2]

    def test_examples(self):
        for name,expected,factor in [("plate-120x70",PLATE,3),("step-80x50",STEP,2)]:
            v = read_file(name+".pdf")
            g = geometry(v)
            x,y,r,b = g.bounds
            # Ступенчатый контур имеет разные крайние X на верхней и нижней гранях.
            ref = ((x,b),(r,b))
            d1,d2,d3 = v.dimensions
            controls = [("Высота",d2.value)]
            controls.extend((f"{d3.kind} C{i+1}",d3.value) for i in range(len(g.circles)))
            scale = scale_for(g,*ref,d1.value,controls)
            self.assertAlmostEqual(scale,1/factor)
            data = export_dxf(g,scale)
            verify_file(data,*expected)
            RESULTS.mkdir(exist_ok=True)
            (RESULTS/(name+".dxf")).write_bytes(data)

    def test_conflict(self):
        with self.assertRaisesRegex(ValueError,"Конфликт"):
            scale_for(self.g,self.a,self.b,120,[("Высота",80)])

    def test_missing_scale(self):
        with self.assertRaisesRegex(ValueError,"Нет масштаба"):
            scale_for(self.g,self.a,self.b,None,[("Высота",70)])

    def test_dependent_check(self):
        with self.assertRaisesRegex(ValueError,"независимом"):
            scale_for(self.g,self.a,self.b,120,[("Ширина",120)])

    def test_open_loop(self):
        self.v.lines.pop()
        with self.assertRaisesRegex(ValueError,"не замкнут"):
            geometry(self.v)

    def test_hole_crosses_border(self):
        self.v.circles[0] = ((61,100),15)
        with self.assertRaisesRegex(ValueError,"выходит за контур"):
            geometry(self.v)

    def test_unreadable_scan(self):
        v = read_file("unreadable.png")
        self.assertEqual(v.dimensions,[])
        with self.assertRaisesRegex(ValueError,"Растровый ввод"):
            geometry(v)

    def test_crop_splits_geometry(self):
        data = (EXAMPLES/"plate-120x70.pdf").read_bytes()
        v = read_view(data,True,0,(100,40,480,300))
        with self.assertRaisesRegex(ValueError,"пересекла"):
            geometry(v)

    def test_jpeg_and_pdf_scan(self):
        buf = io.BytesIO()
        Image.new("RGB",(300,150),"gray").save(buf,format="JPEG")
        data = buf.getvalue()
        self.assertFalse(read_view(data,False,0,(0,0,300,150)).vector)
        with pdf.open() as doc:
            p = doc.new_page(width=300,height=150)
            p.insert_image(p.rect,stream=data)
            scan = doc.tobytes()
        self.assertFalse(read_view(scan,True,0,(0,0,300,150)).vector)

    def test_rotated_page(self):
        with pdf.open(EXAMPLES/"plate-120x70.pdf") as doc:
            doc[0].set_rotation(90)
            data = doc.tobytes()
        _,size = metadata(data,True)
        v = read_view(data,True,0,(0,0,*size))
        self.assertEqual(len(geometry(v).circles),4)

    def test_invalid_json_and_schema(self):
        for content in ['{','{"view":0}', '{"view":"нет данных","unclear":null,"labels":[{"raw":"?","value":12,"unit":"mm","kind":"linear","bbox_yxyx_1000":null,"element":"связь неясна"}]}']:
            def respond(req):
                if req.url.path == "/api/show":
                    return httpx.Response(200,json={"capabilities":["vision"]})
                return httpx.Response(200,json={"done":True,"message":{"content":content}})
            with self.assertRaisesRegex(ValueError,"JSON Schema"):
                recognize(self.v,transport=httpx.MockTransport(respond))


if __name__ == "__main__":
    unittest.main(verbosity=2)
