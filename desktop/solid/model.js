// These two functions run inside the bundled Cascade Studio CAD worker.
export function makePart(p) {
  function prism(points) {
    return Extrude(Polygon(points.map(([x, y]) => [x, y, 0])), [0, 0, p.thickness]);
  }
  function cylinder([[x, y], radius]) {
    return Translate([x, y, 0], Cylinder(radius, p.thickness));
  }
  let body;
  if (p.loops.length) {
    body = prism(p.loops[0]);
    const cutters = [...p.loops.slice(1).map(prism), ...p.circles.map(cylinder)];
    if (cutters.length) body = Difference(body, cutters);
  } else {
    body = cylinder(p.circles[0]);
  }
  self.sceneShapes = [body];
  console.log("PART_BUILT");
}

export function inspectStep(p) {
  const shape = self.externalShapes["part.step"];
  if (!shape || shape.IsNull()) throw Error("STEP не удалось повторно открыть.");
  const check = new oc.BRepCheck_Analyzer(shape, true, false, false);
  if (!check.IsValid_2()) throw Error("OpenCascade обнаружил дефект B-Rep.");
  let solids = 0, shells = 0;
  ForEachSolid(shape, () => solids++);
  ForEachShell(shape, (_, shell) => {
    if (!oc.BRep_Tool.IsClosed_1(shell)) throw Error("Оболочка STEP не замкнута.");
    shells++;
  });
  if (solids !== 1 || shells !== 1) throw Error("Ожидалось одно цельное тело с замкнутой оболочкой.");
  const near = (a, b) => Math.abs(a - b) <= 0.0001;
  const vertices = [];
  ForEachVertex(shape, vertex => {
    const point = oc.BRep_Tool.Pnt(vertex);
    vertices.push([point.X(), point.Y(), point.Z()]);
    point.delete();
  });
  if (!vertices.length || vertices.some(v => !near(v[2], 0) && !near(v[2], p.thickness)))
    throw Error("Высота STEP отличается от заданной толщины.");
  for (const loop of p.loops) {
    for (const [x, y] of loop) {
      for (const z of [0, p.thickness]) {
        if (!vertices.some(v => near(x,v[0]) && near(y,v[1]) && near(z,v[2])))
          throw Error("Не совпадают вершины профиля STEP.");
      }
    }
  }
  // Opposite points on a full analytic circle recover its center and radius.
  const rings = [];
  ForEachEdge(shape, (_, edge) => {
    const c = new oc.BRepAdaptor_Curve_2(edge);
    if (c.GetType() === oc.GeomAbs_CurveType.GeomAbs_Circle) {
      const t = c.FirstParameter(), end = c.LastParameter();
      if (!near(end - t, 2 * Math.PI)) throw Error("Вместо полной окружности получена дуга.");
      const a = c.Value(t), b = c.Value((t + end) / 2);
      rings.push([(a.X()+b.X())/2, (a.Y()+b.Y())/2, a.Z(), a.Distance(b)/2]);
      a.delete(); b.delete();
    }
    c.delete();
  });
  if (rings.length !== 2*p.circles.length) throw Error("Изменилось количество окружностей STEP.");
  for (const [[x,y], r] of p.circles) {
    for (const z of [0,p.thickness]) {
      if (!rings.some(v => near(v[0],x) && near(v[1],y) && near(v[2],z) && near(v[3],r)))
        throw Error("Центр или радиус окружности STEP не совпадает с профилем.");
    }
  }
  function area(loop) {
    return Math.abs(loop.reduce((sum, [x,y], i) => {
      const [u,v] = loop[(i+1) % loop.length];
      return sum + x*v - y*u;
    }, 0))/2;
  }
  const discs = p.circles.reduce((s, [,r]) => s + Math.PI*r*r, 0);
  const section = p.loops.length ? area(p.loops[0]) - p.loops.slice(1).reduce((s,l) => s+area(l),0) - discs : discs;
  const expected = section*p.thickness, volume = Volume(shape);
  if (!(expected > 0 && volume > 0) || Math.abs(volume-expected) > Math.max(1e-6, expected*1e-7))
    throw Error("Объём STEP не совпадает с площадью профиля, умноженной на толщину.");
  check.delete();
  self.sceneShapes = [shape];
  console.log("STEP_VERIFIED " + volume);
}
