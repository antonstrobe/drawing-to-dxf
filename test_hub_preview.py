import math
import unittest

import cv2 as cv
import numpy as np
from PIL import Image,ImageDraw

from hub_review import verify_hub
from raster_preview import reconstruct


def flange_sheet():
    image=np.full((470,610),255,np.uint8)
    def line(a,b):
        cv.line(image,a,b,0,1,cv.LINE_AA)
    cx,cy,s=238,331,100
    R,r,boss,neck,bore,bolt=74,39,52,36,23,9
    for z in [(35,11,571,459),(426,402,571,459)]:
        cv.rectangle(image,z[:2],z[2:],0,1)
    for y in range(413,459,10):
        line((426,y),(571,y))
    # A convex hull of sampled circles gives an independent outline generator.
    theta=np.linspace(0,2*math.pi,360)
    points=np.vstack([np.column_stack((x+rad*np.cos(theta),cy+rad*np.sin(theta))) for x,rad in
                      [(cx-s,r),(cx,R),(cx+s,r)]])
    cv.polylines(image,[cv.convexHull(np.rint(points).astype(np.int32))],True,0,1,cv.LINE_AA)
    for rad in (bore,boss,neck):
        cv.circle(image,(cx,cy),rad,0,1,cv.LINE_AA)
    for x in (cx-s,cx+s):
        cv.circle(image,(x,cy),bolt,0,1,cv.LINE_AA)
    lo,hi=cx-s-r,cx+s+r
    floor,top,roof=196,158,63
    cv.rectangle(image,(lo,top),(hi,floor),0,1,cv.LINE_AA)
    line((cx-boss,top),(cx-neck,roof))
    line((cx-neck,roof),(cx+neck,roof))
    line((cx+neck,roof),(cx+boss,top))
    line((cx+bore,roof),(cx+bore,floor))
    return Image.fromarray(image)


class HubTests(unittest.TestCase):
    def test_stationery_has_no_solid(self):
        image=Image.new("L",(650,480),255)
        draw=ImageDraw.Draw(image)
        draw.rectangle((30,18,615,450),outline=0,width=2)
        for y in range(390,451,10):
            draw.line((400,y,615,y),fill=0)
        for x in (400,442,470,510,550):
            draw.line((x,390,x,450),fill=0)
        self.assertIsNone(reconstruct(image))

    def test_independent_flange_sheet(self):
        draft=reconstruct(flange_sheet())
        self.assertIsNotNone(draft)
        self.assertIn("hub",draft)
        shape=draft["hub"]["shape"]
        for key,value in (("pitchRadius",100),("flangeRadius",74),("lugRadius",39),
                          ("bore",23),("bolt",9),("foot",52),("neck",36),("height",133)):
            self.assertAlmostEqual(shape[key],value,delta=2.5)
        self.assertGreaterEqual(draft["hub"]["passes"],2)

    def test_plan_alone_cannot_confirm_taper(self):
        draft=reconstruct(flange_sheet().crop((0,235,610,470)))
        self.assertFalse(draft and draft.get("hub"))

    def test_invalid_bore_and_scale(self):
        p=dict(pitchRadius=45,lugRadius=15,flangeRadius=24,bore=19,bolt=5,foot=20,neck=14,
               baseHeight=9,height=46,padHeight=0,padTop=0,padBottom=0,counter=0,counterDepth=0)
        with self.assertRaises(ValueError):
            verify_hub(p,120)
        p["bore"]=7
        with self.assertRaises(ValueError):
            verify_hub(p,135)
        self.assertGreater(verify_hub(p,120)["volume"],0)
