"""Independent acceptance check with native cadquery-ocp-novtk 8.0.1.1.0."""
import math
import sys
from pathlib import Path

from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.Bnd import Bnd_Box
from OCP.GProp import GProp_GProps
from OCP.GeomAbs import GeomAbs_Cylinder
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS


def verify(file, dims, section, holes):
    reader = STEPControl_Reader()
    assert reader.ReadFile(str(file)) == IFSelect_RetDone
    assert reader.TransferRoots() == 1
    shape = reader.OneShape()
    assert BRepCheck_Analyzer(shape).IsValid()
    solids = TopExp_Explorer(shape, TopAbs_SOLID)
    assert solids.More()
    solids.Next()
    assert not solids.More()
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, box, False, False)
    bounds = tuple(v for pt in (box.CornerMin(), box.CornerMax()) for v in (pt.X(),pt.Y(),pt.Z()))
    assert all(abs(a-b)<1e-5 for a,b in zip(bounds,(0,0,0,*dims),strict=True)), bounds
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape,props)
    assert math.isclose(props.Mass(),section*dims[2],rel_tol=1e-8)
    faces = TopExp_Explorer(shape,TopAbs_FACE)
    cylinders = []
    while faces.More():
        face = BRepAdaptor_Surface(TopoDS.Face(faces.Current()))
        if face.GetType() == GeomAbs_Cylinder:
            c = face.Cylinder()
            assert abs(abs(c.Axis().Direction().Z())-1)<1e-8
            cylinders.append(tuple(round(value,5) for value in (c.Location().X(),c.Location().Y(),c.Radius())))
        faces.Next()
    assert sorted(cylinders)==sorted(holes),cylinders
    print(f"{file.name}: 1 solid, {dims} mm, volume {props.Mass():.6f} mm3, cylinders {sorted(cylinders)}")


if __name__ == "__main__":
    root = Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).parent/"results"
    verify(root/"plate-120x70.step",(120,70,8),120*70-4*math.pi*5**2,
           [(15,15,5),(105,15,5),(15,55,5),(105,55,5)])
    verify(root/"step-80x50.step",(80,50,5),80*30+52*20-math.pi*6**2,[(22,20,6)])
