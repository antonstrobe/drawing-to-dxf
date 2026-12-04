// Three measured circular arcs with four common tangents form the flange.
export function makeHub(p) {
  const s=p.pitchRadius,R=p.flangeRadius,r=p.lugRadius;
  const nx=(R-r)/s, ny=Math.sqrt(1-nx*nx);
  const a=nx*R,b=ny*R,c=s+nx*r,d=ny*r;
  const base=new Sketch([-a,b]).ArcTo([0,R],[a,b]).LineTo([c,d])
    .ArcTo([s+r,0],[c,-d]).LineTo([a,-b]).ArcTo([0,-R],[-a,-b])
    .LineTo([-c,-d]).ArcTo([-s-r,0],[-c,d]).End(true).Face();
  const solids=[Extrude(base,[0,0,p.baseHeight])];
  if (p.padHeight) {
    function stadium(radius,z) {
      const ring=new Sketch([-s,radius]).LineTo([s,radius]).ArcTo([s+radius,0],[s,-radius])
        .LineTo([-s,-radius]).ArcTo([-s-radius,0],[-s,radius]).End().Wire();
      return Translate([0,0,z],ring);
    }
    solids.push(Loft([stadium(p.padBottom,p.baseHeight),stadium(p.padTop,p.baseHeight+p.padHeight)]));
    solids.push(Translate([0,0,p.baseHeight],Cylinder(p.foot,p.padHeight)));
  }
  const neckZ=p.baseHeight+p.padHeight;
  solids.push(Translate([0,0,neckZ],Cone(p.foot,p.neck,p.height-neckZ)));
  let body=Union(solids);
  for (const [x,rad] of [[-s,p.bolt],[s,p.bolt],[0,p.bore]]) {
    body=Difference(body,[Translate([x,0,-1],Cylinder(rad,p.height+2))]);
  }
  if(p.counter) body=Difference(body,[Translate([0,0,-1],Cylinder(p.counter,p.counterDepth+1))]);
  const check=new oc.BRepCheck_Analyzer(body,true,false,false);
  const valid=check.IsValid_2(); check.delete();
  let solidsCount=0; ForEachSolid(body,()=>solidsCount++);
  if (!valid || solidsCount!==1 || Volume(body)<=0) throw Error("Фланец и ступица не образуют цельное тело.");
  self.sceneShapes=[body];
  console.log("PART_BUILT");
}

export function inspectHub(p) {
  const shape=self.externalShapes["part.step"];
  if (!shape || shape.IsNull()) throw Error("STEP не удалось повторно открыть.");
  const check=new oc.BRepCheck_Analyzer(shape,true,false,false);
  const valid=check.IsValid_2(); check.delete();
  let solids=0,shells=0;
  ForEachSolid(shape,()=>solids++);
  ForEachShell(shape,(_,s)=>{
    if (!oc.BRep_Tool.IsClosed_1(s)) throw Error("Оболочка открыта.");
    shells++;
  });
  const volume=Volume(shape);
  if (!valid || solids!==1 || shells!==1 || Math.abs(volume-p.volume)>Math.max(.0001,p.volume*.00003))
    throw Error("Топология или объём STEP расходятся с рассчитанными сечениями.");
  const rings=[],low=[Infinity,Infinity,Infinity],high=[-Infinity,-Infinity,-Infinity];
  ForEachEdge(shape,(_,edge)=>{
    const c=new oc.BRepAdaptor_Curve_2(edge),start=c.FirstParameter(),end=c.LastParameter();
    for(let i=0;i<=40;i++) {
      const pt=c.Value(start+(end-start)*i/40);
      [pt.X(),pt.Y(),pt.Z()].forEach((v,j)=>{low[j]=Math.min(low[j],v);high[j]=Math.max(high[j],v);});
      pt.delete();
    }
    if(c.GetType()===oc.GeomAbs_CurveType.GeomAbs_Circle && Math.abs(end-start-2*Math.PI)<1e-5) {
      const a=c.Value(start),b=c.Value((start+end)/2);
      rings.push([(a.X()+b.X())/2,(a.Y()+b.Y())/2,a.Z(),a.Distance(b)/2]); a.delete(); b.delete();
    }
    c.delete();
  });
  const [x,y,z]=p.dims;
  if ([-x/2,-y/2,0,x/2,y/2,z].some((v,i)=>Math.abs([...low,...high][i]-v)>Math.max(.01,Math.abs(v)*.0004)))
    throw Error("Габариты STEP не совпадают с размерами фланца.");
  const top=p.baseHeight+p.padHeight;
  const expected=[[0,p.height,p.bore],[0,p.height,p.neck],[0,p.counter?p.counterDepth:0,p.bore]];
  if (p.counter) expected.push([0,0,p.counter],[0,p.counterDepth,p.counter]);
  for (const x of [-p.pitchRadius,p.pitchRadius]) expected.push([x,0,p.bolt],[x,top,p.bolt]);
  for (const [x,z,r] of expected) {
    if (!rings.some(a=>Math.max(Math.abs(a[0]-x),Math.abs(a[1]),Math.abs(a[2]-z),Math.abs(a[3]-r))<1e-4))
      throw Error("Положение отверстия или ступени не совпадает с заданным.");
  }
  self.sceneShapes=[shape];
  console.log("STEP_VERIFIED "+volume);
}
