"""Measured draft of a tapered hub on a symmetric two-lug flange.

Coordinates are local image units until a drawing has been dimensionally reviewed.
A hypothesis must explain circular edges in plan and the same taper in elevation.
"""
import itertools

import cv2 as cv
import numpy as np


def runs(values):
    values=np.asarray(values,dtype=int)
    return np.split(values,np.flatnonzero(np.diff(values)>1)+1) if values.size else []


class Evidence:
    def __init__(self,gray,cutoff):
        self.distance=cv.distanceTransform((gray>cutoff).astype(np.uint8),cv.DIST_L2,3)

    def sample(self,x,y):
        h,w=self.distance.shape
        x,y=np.broadcast_arrays(np.rint(x).astype(int),np.rint(y).astype(int))
        inside=(x>=0)&(y>=0)&(x<w)&(y<h)
        return inside & (self.distance[y.clip(0,h-1),x.clip(0,w-1)]<1.38)

    def arcs(self,x,y,lo,hi,angles):
        radii=np.arange(max(3,int(lo)),int(hi)+1)
        if not len(radii):
            return []
        pixels=self.sample(x+radii[:,None]*np.cos(angles),y+radii[:,None]*np.sin(angles))
        scores=pixels.mean(1)
        return [float(radii[band].mean()) for band in runs(np.flatnonzero(scores>.79))
                if len(band)<=max(6,hi*.07)]

    def line(self,x,y,u,v):
        t=np.linspace(.08,.92,48)
        return float(self.sample(x+t*(u-x),y+t*(v-y)).mean())


def bolt_pairs(gray):
    h,w=gray.shape
    # The small-circle pass proposes centers only. Refit all radii against ink.
    radius=max(9,min(h,w)//16)
    seeds=cv.HoughCircles(gray,cv.HOUGH_GRADIENT,1,6,param1=75,param2=19,
                          minRadius=4,maxRadius=radius)
    if seeds is None:
        return []
    theta=np.linspace(0,2*np.pi,100,endpoint=False)
    evidence=Evidence(gray,170)
    bores=[]
    for cx,cy,r in seeds[0][:260]:
        if cy<h*.16:
            continue
        x,y=float(cx),float(cy)
        rr=np.arange(max(3,int(r)-3),int(r)+4)
        offsets=np.arange(-2,3)
        xx,yy,rad=np.meshgrid(x+offsets,y+offsets,rr,indexing="ij")
        xx,yy,rad=[a.reshape(-1,1) for a in (xx,yy,rad)]
        inside=evidence.sample(xx+rad*np.cos(theta),yy+rad*np.sin(theta))
        outer=evidence.sample(xx+(rad+3)*np.cos(theta),yy+(rad+3)*np.sin(theta))
        inner=evidence.sample(xx+(rad-3)*np.cos(theta),yy+(rad-3)*np.sin(theta))
        scores=inside.mean(1)-.35*(inner.mean(1)+outer.mean(1))
        idx=int(scores.argmax())
        u,v,br=float(xx[idx,0]),float(yy[idx,0]),float(rad[idx,0])
        if scores[idx]>.72 and not any(np.hypot(a-u,b-v)<5 for a,b,_ in bores):
            bores.append((u,v,br))
    pairs=[]
    for first,second in itertools.combinations(sorted(bores),2):
        x1,y1,r1=first; x2,y2,r2=second
        span=x2-x1
        if span<max(38,5*max(r1,r2)) or span>w*.9 or abs(y1-y2)>max(3,span*.014):
            continue
        if abs(r1-r2)>max(2.0,.15*max(r1,r2)):
            continue
        pairs.append(((x1+x2)/2,(y1+y2)/2,span/2,(r1+r2)/2))
    return sorted(pairs,key=lambda p:-p[2])[:48]


def tangent_match(e,cx,cy,s,outer,ear):
    q=(outer-ear)/s
    if not 0.035<q<.88:
        return False
    t=np.sqrt(1-q*q)
    return min(e.line(cx+sx*q*outer,cy+sy*t*outer,
                      cx+sx*(s+q*ear),cy+sy*t*ear)
               for sx in (-1,1) for sy in (-1,1))>.74


def elevation(e,lines,cx,cy,s,ear,rings,boss):
    # Find independent, opposed sides of a tapered boss above this plan.
    edges=[]
    for x,y,u,v in lines:
        if v<y:
            x,y,u,v=u,v,x,y
        side=np.sign(x-cx)
        if v>=cy or v-y<max(12,boss*.40) or not .025<(u-x)*side/(v-y)<.9:
            continue
        if .3*boss<abs(x-cx)<boss+3 and .76*boss<abs(u-cx)<1.17*boss:
            edges.append((side,x,y,u,v))
    def vertical(x,y,v):
        return max(e.line(x+dx,y,x+dx,v) for dx in (-1.5,0,1.5))
    for left,right in itertools.product([a for a in edges if a[0]<0],[a for a in edges if a[0]>0]):
        _,x,y,u,v=left
        _,a,b,c,d=right
        if min(v,d)-max(y,b)<max(v-y,d-b)*.64 or abs(v-d)>boss*.15+3:
            continue
        low=round((v+d)/2)
        top_radius=min(rings,key=lambda r:abs(r-(a-x)/2))
        if abs(top_radius-(a-x)/2)>max(3,boss*.10) or not .4<top_radius/boss<.98:
            continue
        # The top edge can meet a dimension extension. Require a horizontal cap.
        cap=[z for z in range(max(0,round(min(y,b)-boss*.18)),round(max(y,b)+boss*.16)+1)
             if e.line(cx-top_radius,z,cx+top_radius,z)>.93]
        if not cap:
            continue
        roof=int(round(runs(cap)[-1].mean()))
        ledges=[z for z in range(low-3,low+6) if min(e.line(cx+i*(boss+2),z,cx+i*(s-3),z) for i in (-1,1))>.82]
        if ledges:
            low=int(round(runs(ledges)[0].mean()))
        extent=s+ear
        floors=[z for z in range(low+4,int(cy-ear)) if
                e.line(cx-extent,z,cx+extent,z)>.94 and
                vertical(cx-extent,z-7,z)>.85 and vertical(cx+extent,z-7,z)>.85]
        if not floors:
            continue
        floor=int(round(runs(floors)[0].mean()))
        ends=[z for z in range(low-3,min(floor-4,low+round(boss*.4)+4))
              if min(e.line(cx+i*extent,z,cx+i*(s+.72*ear),z) for i in (-1,1))>.87]
        if not ends:
            continue
        shoulder=int(round(runs(ends)[0].mean()))
        if not roof<low+1<=shoulder+3<floor:
            continue
        # Find the bore side in the section. Half-sections need only one side.
        inner=rings[0]
        if max(vertical(cx+i*inner,roof+3,low-2) for i in (-1,1))<.82:
            continue
        return roof,low,shoulder,floor,top_radius
    return None


def fit_pass(e,lines,pairs,ratio):
    theta=np.linspace(0,2*np.pi,120,endpoint=False)
    for cx,cy,s,bolt in pairs:
        rings=e.arcs(cx,cy,bolt*1.13,s*.82,theta)
        if len(rings)<2:
            continue
        ear_rings=[]
        for sign in (-1,1):
            angles=theta[sign*np.cos(theta)>.66]
            ear_rings.append(e.arcs(cx+sign*s,cy,bolt*1.5,s*.8,angles))
        ears=[(a+b)/2 for a in ear_rings[0] for b in ear_rings[1] if abs(a-b)<max(3,s*.028)]
        # Upper and lower arcs and four straight common tangents fix the exterior.
        caps=e.arcs(cx,cy,max(bolt*2,rings[1]),s*1.3,theta[abs(np.cos(theta))<.18])
        outlines=[(r,k) for r in reversed(caps) for k in sorted(ears,reverse=True)
                  if tangent_match(e,cx,cy,s,r,k)]
        for outer,ear in outlines:
            for boss in reversed([r for r in caps if rings[1]<r+2 and r<outer-3]):
                front=elevation(e,lines,cx,cy,s,ear,rings,boss)
                if not front:
                    continue
                roof,low,shoulder,floor,top=front
                # A shallow pad is drawn only when both lugs have matching
                # intermediate arcs and the plan shows straight joining edges.
                pads=[]
                for rad in sorted(ears):
                    if not bolt+2<rad<ear-2:
                        continue
                    if min(e.line(cx+i*s,cy+j*rad,cx+i*boss,cy+j*rad)
                           for i in (-1,1) for j in (-1,1))>.75:
                        if not pads or rad-pads[-1]>3:
                            pads.append(rad)
                step=max(0,shoulder-low)
                if step and not pads:
                    continue
                # A counterbore needs both an axial step and its horizontal ledge.
                counter=counter_h=0.
                for side in (-1,1):
                    for x,y,u,v in lines:
                        if abs(x-u)>2.2 or not rings[0]+3<side*((x+u)/2-cx)<top-2:
                            continue
                        yy,zz=sorted((y,v))
                        rad=abs((x+u)/2-cx)
                        if (abs(zz-floor)<5 and 4<floor-yy<floor-low+3 and
                            max(e.line(cx+side*rings[0],z,cx+side*rad,z) for z in range(round(yy)-3,round(yy)+4))>.88):
                            counter,counter_h=float(rad),float(floor-yy)
                            break
                    if counter:
                        break
                values=[s,ear,outer,rings[0],bolt,boss,top,floor-shoulder,floor-roof,
                        step,pads[0] if pads and step else 0,pads[-1] if pads and step else 0,counter,counter_h]
                def box(x,y,w,h):
                    return [round(float(v)/ratio) for v in (x,y,w,h)]
                return {"values":[round(float(v),3) for v in values],
                        "boxes":{"top":box(cx-s-ear,cy-outer,2*(s+ear),2*outer),
                                 "front":box(cx-s-ear,roof,2*(s+ear),floor-roof)}}
    return None


def _fit_at_size(gray,ratio,limit):
    # Bound circle detection on large scans; boxes map back to the original ROI.
    scale=min(1.,limit/max(gray.shape))
    work=cv.resize(gray,None,fx=scale,fy=scale,interpolation=cv.INTER_AREA) if scale<1 else gray
    if min(work.shape)<55:
        return None
    pairs=bolt_pairs(work)
    if not pairs:
        return None
    detected=cv.createLineSegmentDetector().detect(work)[0]
    if detected is None:
        return None
    lines=[tuple(map(float,line)) for line in detected.reshape(-1,4) if np.hypot(line[2]-line[0],line[3]-line[1])>5]
    attempts=[fit_pass(Evidence(work,t),lines,pairs,ratio*scale) for t in (169,188,205)]
    valid=[a for a in attempts if a]
    if not valid:
        return None
    for a in valid:
        a["passes"]=sum(np.allclose(a["values"][:12],b["values"][:12],rtol=.055,atol=2.) and
                          np.allclose(a["boxes"]["top"],b["boxes"]["top"],atol=3/ratio/scale,rtol=0) and
                          np.allclose(a["boxes"]["front"],b["boxes"]["front"],atol=3/ratio/scale,rtol=0)
                          for b in valid)
    best=max(valid,key=lambda a:a["passes"])
    if best["passes"]<2:
        return None
    counter=best["values"][12:]
    if sum(np.allclose(counter,b["values"][12:],atol=2.,rtol=.04) for b in valid)<2:
        best["values"][12:]=[0.,0.]
    keys=("pitchRadius","lugRadius","flangeRadius","bore","bolt","foot","neck","baseHeight",
          "height","padHeight","padTop","padBottom","counter","counterDepth")
    return {"shape":dict(zip(keys,best["values"])),"passes":best["passes"],"boxes":best["boxes"]}


def fit_hub(gray,ratio):
    model=_fit_at_size(gray,ratio,800)
    if not model and max(gray.shape)>630:
        model=_fit_at_size(gray,ratio,600)
    return model


def draw_hub(draw,hub):
    p=hub["shape"]
    x,y,w,h=hub["boxes"]["top"]
    cx,cy=x+w/2,y+h/2
    s,r,R=p["pitchRadius"],p["lugRadius"],p["flangeRadius"]
    fx,fy=w/(2*(s+r)),h/(2*R)
    theta=np.linspace(0,2*np.pi,100,endpoint=False)
    circles=[np.column_stack((cx+(u+rad*np.cos(theta))*fx,cy+rad*np.sin(theta)*fy))
             for u,rad in [(-s,r),(0,R),(s,r)]]
    hull=cv.convexHull(np.rint(np.vstack(circles)).astype(np.int32)).reshape(-1,2).tolist()
    draw.line([tuple(a) for a in hull+[hull[0]]],fill="#34bd93",width=2)
    for u,rad in ((0,p["bore"]),(-s,p["bolt"]),(s,p["bolt"])):
        draw.ellipse((cx+(u-rad)*fx,cy-rad*fy,cx+(u+rad)*fx,cy+rad*fy),outline="#25aadb",width=2)
    x,y,w,h=hub["boxes"]["front"]
    cx=x+w/2
    f=w/(2*(s+r))
    shoulder=y+h*(1-(p["baseHeight"]+p["padHeight"])/p["height"])
    draw.line([(cx-p["foot"]*f,shoulder),(cx-p["neck"]*f,y),(cx+p["neck"]*f,y),
               (cx+p["foot"]*f,shoulder)],fill="#34bd93",width=2)
