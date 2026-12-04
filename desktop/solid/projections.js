// Construct the visual hull of the observed orthographic silhouettes.
export function makeProjections(p) {
  const [width,depth,height] = p.size;
  function prism(axis, ring) {
    const points = ring.map(([u,v]) => {
      if (axis === "front") return [u*width,0,v*height];
      if (axis === "side") return [0,u*depth,v*height];
      return [u*width,v*depth,0];
    });
    const vector = axis==="front" ? [0,depth,0] : axis==="side" ? [width,0,0] : [0,0,height];
    return Extrude(Polygon(points),vector);
  }
  const projections = [];
  for (const [axis,rings] of Object.entries(p.profiles)) {
    const base=prism(axis,rings[0]);
    const holes=rings.slice(1).map(ring=>prism(axis,ring));
    projections.push(holes.length ? Difference(base,holes) : base);
  }
  const body=projections.length===1 ? projections[0] : Intersection(projections);
  if (!body || body.IsNull() || Math.abs(Volume(body))<1e-6) throw Error("Силуэты не образуют объём.");
  const check=new oc.BRepCheck_Analyzer(body,true,false,false);
  const valid=check.IsValid_2(); check.delete();
  if (!valid) throw Error("Не удалось согласовать топологию силуэтов.");
  self.sceneShapes=[body];
  console.log("PART_BUILT");
}

// Two measured face outlines share a crease. Carry the upright down to the
// underside of the base so the two extrusions meet across a complete face.
export function makeFlanges(p) {
  function sheet(face, vertical, depth) {
    const vector=vertical ? [0,-depth,0] : [0,0,-depth];
    function wire(ring, extend) {
      return Polygon(ring.map(([x,y])=>vertical ? [x,0,extend && y===0 ? -p.base_depth : y] : [x,y,0]));
    }
    const base=Extrude(wire(face.outer,true),vector);
    const tools=face.holes.map(ring=>Extrude(wire(ring,false),vector));
    for (const [[x,y],r] of face.circles) {
      let disc=Circle(r);
      if (vertical) disc=Rotate([1,0,0],90,disc);
      disc=Translate(vertical ? [x,0,y] : [x,y,0],disc);
      tools.push(Extrude(disc,vector));
    }
    return tools.length ? Difference(base,tools) : base;
  }
  const body=Translate([0,0,p.base_depth],Union([sheet(p.base,false,p.base_depth),sheet(p.wall,true,p.wall_depth)]));
  const check=new oc.BRepCheck_Analyzer(body,true,false,false);
  let count=0; ForEachSolid(body,()=>count++);
  const valid=check.IsValid_2(); check.delete();
  if (!valid || count!==1 || Math.abs(Volume(body))<1e-6) throw Error("Ступени и отверстия не образуют цельную деталь.");
  self.sceneShapes=[body];
  console.log("PART_BUILT");
}

export function makeSections(p) {
  function block([x,y,z,u,v,w]) {
    const face=Polygon([[x,y,z],[u,y,z],[u,v,z],[x,v,z]]);
    return Extrude(face,[0,0,w-z]);
  }
  const material=p.adds.map(block);
  let body=material.length===1 ? material[0] : Union(material);
  for (const cut of p.cuts) body=Difference(body,[block(cut)]);
  for (const [x,y,r] of p.bores)
    body=Difference(body,[Translate([x,y,-1],Cylinder(r,p.height+2))]);
  let solids=0;
  ForEachSolid(body,()=>solids++);
  const check=new oc.BRepCheck_Analyzer(body,true,false,false);
  const valid=check.IsValid_2(); check.delete();
  if (!valid || solids!==1 || Volume(body)<=0) throw Error("Элементы не образуют одно корректное тело.");
  self.sceneShapes=[body];
  console.log("PART_BUILT");
}

export function inspectSections(p) {
  const shape=self.externalShapes["part.step"];
  if (!shape || shape.IsNull()) throw Error("STEP не удалось повторно открыть.");
  const check=new oc.BRepCheck_Analyzer(shape,true,false,false);
  const valid=check.IsValid_2(); check.delete();
  let solids=0, shells=0;
  ForEachSolid(shape,()=>solids++);
  ForEachShell(shape,(_,s)=>{
    if (!oc.BRep_Tool.IsClosed_1(s)) throw Error("Оболочка открыта.");
    shells++;
  });
  const volume=Volume(shape);
  if (!valid || solids!==1 || shells!==1 || Math.abs(volume-p.volume)>Math.max(.0001,p.volume*1e-7))
    throw Error("Топология или объём STEP отличаются от контрольных сечений.");
  const low=[Infinity,Infinity,Infinity], high=[-Infinity,-Infinity,-Infinity];
  ForEachVertex(shape,v=>{
    const a=oc.BRep_Tool.Pnt(v);
    [a.X(),a.Y(),a.Z()].forEach((value,i)=>{low[i]=Math.min(low[i],value); high[i]=Math.max(high[i],value);});
    a.delete();
  });
  if (p.dims.some((n,i)=>Math.abs(high[i]-n)>.0001 || Math.abs(low[i])>.0001)) throw Error("Габариты STEP расходятся с таблицей.");
  const holes=new Set();
  ForEachEdge(shape,(_,e)=>{
    const c=new oc.BRepAdaptor_Curve_2(e);
    if(c.GetType()===oc.GeomAbs_CurveType.GeomAbs_Circle) {
      const t=c.FirstParameter(),end=c.LastParameter();
      const a=c.Value(t),b=c.Value((t+end)/2);
      const x=(a.X()+b.X())/2,y=(a.Y()+b.Y())/2,r=a.Distance(b)/2;
      const i=p.bores.findIndex(h=>Math.max(Math.abs(h[0]-x),Math.abs(h[1]-y),Math.abs(h[2]-r))<.0001);
      if (i<0 || Math.abs(end-t-2*Math.PI)>.0001) throw Error("Окружность в STEP не совпадает с заданным отверстием.");
      holes.add(i); a.delete(); b.delete();
    }
    c.delete();
  });
  if (holes.size!==p.bores.length) throw Error("В STEP отсутствует заданное отверстие.");
  self.sceneShapes=[shape];
  console.log("STEP_VERIFIED "+volume);
}
