import math
import unittest

import numpy as np
from PIL import Image,ImageDraw
from section_preview import fit_sections
from section_review import verify_sections


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.body=[[0,0,0,32,28,12]]

    def test_new_sheet_with_offset_upright_and_two_holes(self):
        image=Image.new("L",(410,350),255)
        draw=ImageDraw.Draw(image)
        # Elevation with a notched upright on the left. The plan is shifted
        # on the page, with two unequal bores on the right of the upright.
        draw.rectangle((38,91,338,123),outline=0,width=2)
        draw.rectangle((38,32,88,92),outline=0,width=2)
        for x in range(39,87,9):
            draw.line((x,49,min(x+5,87),49),fill=0,width=1)
        draw.rectangle((38,165,338,315),outline=0,width=2)
        draw.rectangle((38,183,88,297),outline=0,width=2)
        for y in (209,267):
            draw.line((38,y,88,y),fill=0,width=2)
        for x,y,r in [(160,214,21),(260,265,14)]:
            draw.ellipse((x-r,y-r,x+r,y+r),outline=0,width=2)
        result=fit_sections(np.asarray(image),1)
        self.assertIsNotNone(result)
        self.assertEqual(tuple(len(result[k]) for k in ("adds","cuts","bores")),(2,1,2))
        self.assertGreaterEqual(result["passes"],2)
        self.assertLess(result["adds"][1][0],1)
        self.assertLess(abs(result["bores"][0][0]-(160-38)/3),1)

    def test_pocket_and_hole_volume(self):
        part=verify_sections(self.body,[[10,8,7,22,20,12]],[[16,14,3]],32,28)
        self.assertAlmostEqual(part["volume"],32*28*12-12*12*5-7*math.pi*9)

    def test_signed_extents(self):
        with self.assertRaisesRegex(ValueError,"габарит основания"):
            verify_sections(self.body,[],[],33,28)

    def test_crosses_pocket_wall(self):
        with self.assertRaisesRegex(ValueError,"пересекает стенку"):
            verify_sections(self.body,[[10,8,7,22,20,12]],[[10,14,3]],32,28)

    def test_bore_misses_body(self):
        with self.assertRaisesRegex(ValueError,"мимо тела"):
            verify_sections(self.body,[],[[48,14,3]],32,28)

    def test_blind_layer_gap(self):
        with self.assertRaisesRegex(ValueError,"разделяет деталь"):
            verify_sections(self.body,[[0,0,2,32,28,3]],[],32,28)
