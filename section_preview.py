"""Pair aligned orthographic elevations with rectangular plans and measured circular edges."""
import itertools
import cv2 as cv
import numpy as np


def groups(values, gap=3):
    values = np.asarray(values, dtype=int)
    if not values.size:
        return []
    return np.split(values, np.flatnonzero(np.diff(values) > gap) + 1)


def peaks(mask, axis, length):
    src = mask.T.copy() if axis == "v" else mask
    line = cv.morphologyEx(src, cv.MORPH_OPEN, np.ones((1, length), np.uint8))
    counts = np.count_nonzero(line, axis=1)
    return [int(b[np.argmax(counts[b])]) for b in groups(np.flatnonzero(counts >= length), 2)]


def strip(mask, axis, t, lo, hi):
    a = mask.T if axis == "v" else mask
    return a[max(0,t-1):t+2,lo+2:hi-1].any(axis=0)


def covered(mask, axis, t, lo, hi):
    line = strip(mask, axis, t, lo, hi)
    return float(line.mean()) if line.size else 0.


def line_weight(gray, axis, t, lo, hi):
    a = gray.T if axis == "v" else gray
    line = a[max(0,t-2):t+3,lo+3:hi-2]
    return float((255.-line).sum(axis=0).mean()/255) if line.size else 0.


def rims(gray, box):
    x,y,r,b = box
    crop = gray[y:b+1,x:r+1].copy()
    limit = min(crop.shape)//2
    if limit < 7:
        return []
    found = cv.HoughCircles(crop,cv.HOUGH_GRADIENT,1,8,param1=85,param2=15,
                            minRadius=5,maxRadius=limit)
    if found is None:
        return []
    theta=np.linspace(0,2*np.pi,100,endpoint=False)
    dx,dy=np.cos(theta),np.sin(theta)
    out=[]
    seeds = list(found[0][:60])
    for cx,cy,radius in seeds:
        if any(np.hypot(cx-u,cy-v)<rr*.7 for u,v,rr in out):
            continue
        best=(0,None)
        us,vs,hs=np.meshgrid(np.arange(round(cx)-2,round(cx)+3),np.arange(round(cy)-2,round(cy)+3),
                             np.arange(max(4,radius-3),radius+3.1,.5),indexing="ij")
        us,vs,hs=[v.reshape(-1,1) for v in (us,vs,hs)]
        keep=(np.minimum.reduce([us,vs,crop.shape[1]-1-us,crop.shape[0]-1-vs])>=hs+1)[:,0]
        if not keep.any():
            continue
        us,vs,hs=[v[keep] for v in (us,vs,hs)]
        def sample(offset):
            xx=np.clip(np.rint(us+(hs+offset)*dx).astype(int),0,crop.shape[1]-1)
            yy=np.clip(np.rint(vs+(hs+offset)*dy).astype(int),0,crop.shape[0]-1)
            return crop[yy,xx]
        middle=sample(0)
        edge=np.minimum.reduce([sample(-.8),middle,sample(.8)])
        scores=((edge<158)&(sample(4)>160)&(sample(-4)>160)).mean(axis=1)+.12*((255.-middle)/255).mean(axis=1)
        idx=int(scores.argmax())
        best=(scores[idx],(int(us[idx,0]),int(vs[idx,0]),float(hs[idx,0])))
        if best[0]>.83:
            out.append(best[1])
            if len(seeds)<74:
                u,v,h=best[1]
                seeds.append((crop.shape[1]-1-u,v,h))
    return [(u+x,v+y,h) for u,v,h in out]


def paired_views(gray, mask):
    length=max(16,int(max(gray.shape)*.035))
    sparse = mask & (1-cv.morphologyEx(mask,cv.MORPH_OPEN,np.ones((7,7),np.uint8)))
    xs,ys=peaks(sparse,"v",length),peaks(sparse,"h",length)
    h,w=gray.shape
    if len(xs)>120 or len(ys)>120:
        return None
    candidates=[]
    for left,right in itertools.combinations(xs,2):
        width=right-left
        if width<max(45,w*.075) or width>w*.88:
            continue
        rows=[y for y in ys if covered(mask,"h",y,left,right)>.93]
        for top,bottom in itertools.combinations(rows,2):
            depth=bottom-top
            if depth<max(30,width*.17) or depth>width*2:
                continue
            if min(covered(mask,"v",x,top,bottom) for x in (left,right))<.94:
                continue
            # A matching elevation must close at its lower left and right corners.
            for floor in rows:
                if floor>=top-12 or min(covered(mask,"v",x,floor-max(8,width//20),floor) for x in (left,right))<.93:
                    continue
                # Dimension extensions cross corners but generally carry less ink.
                weight=min(line_weight(gray,"v",x,top,bottom) for x in (left,right))
                if min(line_weight(gray,"h",y,left,right) for y in (top,bottom)) < max(1.0,weight*.83):
                    continue
                if abs(line_weight(gray,"h",top,left,right)-line_weight(gray,"h",bottom,left,right))>weight*.3:
                    continue
                if max(line_weight(gray,"v",x,top,bottom) for x in (left,right))>weight*1.55:
                    continue
                edges=[y for y in ys if 8<floor-y<width*1.6]
                levels=[]
                for y in edges:
                    for part in groups(np.flatnonzero(mask[max(0,y-1):y+2,left:right+1].any(axis=0)),3):
                        if part[-1]-part[0]<max(15,width*.10):
                            continue
                        x0,x1=int(part[0])+left,int(part[-1])+left
                        if line_weight(gray,"h",y,x0,x1)<weight*.78:
                            continue
                        supports=[x for x in xs if x0-2<=x<=x1+2 and covered(mask,"v",x,y,y+max(8,int(width*.055)))>.94 and
                                  line_weight(gray,"v",x,y,y+max(8,int(width*.055)))>weight*.75]
                        if len(supports)>=2:
                            levels.append((y,min(supports),max(supports)))
                if not levels:
                    continue
                # Higher unrelated views cannot cross an empty row in the elevation.
                levels=[p for p in levels if all(mask[k,left:right+1].any() for k in range(p[0],floor))]
                if not levels:
                    continue
                roof=min(levels)
                if floor-roof[0]<12:
                    continue
                candidates.append((width*depth,(left,top,right,bottom),floor,roof,weight))
    for _,box,floor,roof,weight in sorted(candidates,reverse=True)[:12]:
        circles=rims(gray,box)
        if circles:
            return box,floor,roof,weight,circles
    return None


def plan_edges(mask,box):
    left,top,right,bottom=box
    roi=mask[top:bottom+1,left:right+1]
    result=[]
    # Close short gaps in hidden lines before detecting their span.
    gap=max(7,round((right-left)*.035)) | 1
    bridged=cv.morphologyEx(roi,cv.MORPH_CLOSE,np.ones((1,gap),np.uint8))
    vertical=cv.morphologyEx(roi,cv.MORPH_CLOSE,np.ones((gap,1),np.uint8))
    xs=peaks(vertical,"v",max(12,roi.shape[0]//8))
    xs=sorted(set([0,roi.shape[1]-1,*[x for x in xs if 3<x<roi.shape[1]-4]]))
    for x0,x1 in itertools.combinations(xs,2):
        if x1-x0<max(12,(right-left)*.07) or x1-x0>(right-left)*.96:
            continue
        yr=[y for y in range(3,roi.shape[0]-3)
            if covered(bridged,"h",y,x0,x1)>.96 and covered(roi,"h",y,x0,x1)>.55]
        rows=[]
        for band in groups(yr):
            mid=int(round(float(np.mean(band))))
            # A real feature ends at the two sides. Discard longer center/extension lines.
            outside=[roi[max(0,mid-1):mid+2,max(0,a):min(roi.shape[1],b)].any(axis=0)
                     for a,b in [(x0-10,x0-3),(x1+4,x1+11)] if a>=0 and b<=roi.shape[1]]
            if outside and all(s.size and s.mean()>.7 for s in outside):
                continue
            rows.append(mid)
        if len(rows)<2:
            continue
        ymin,ymax=rows[0],rows[-1]
        if ymax-ymin<10 or min(covered(vertical,"v",x,ymin,ymax) for x in (x0,x1))<.91:
            continue
        result.append((x0+left,x1+left,[y+top for y in rows]))
    return result


def machined(gray, mask, ratio):
    pair=paired_views(gray,mask)
    if not pair:
        return None
    box,floor,roof,weight,circles=pair
    left,top,right,bottom=box
    ceiling,roof_left,roof_right=roof
    width,depth,height=right-left,bottom-top,floor-ceiling
    edges=plan_edges(mask,box)
    edges=[(a,b,rows) for a,b,rows in edges if not any((u<a-4 or v>b+4) and u<=a+3 and v>=b-3 and abs(other[0]-rows[0])+abs(other[-1]-rows[-1])<5 for u,v,other in edges)]
    scale=100/width
    def cuboid(x0,y0,z0,x1,y1,z1):
        return [round(v*scale,4) for v in (x0-left,bottom-y1,z0,x1-left,bottom-y0,z1)]
    def levels(a,b,hidden=False):
        strokes=(gray<175).astype(np.uint8) if hidden else mask
        strip_width=b-a
        found=[]
        for y in range(ceiling+4,floor-3):
            values=strip(strokes,"h",y,a,b)
            if len(values) and values.mean()>.47:
                found.append(y)
        return [int(round(float(np.mean(row)))) for row in groups(found) if row[-1]-row[0]<max(6,strip_width*.13)]
    adds=[]; cuts=[]
    raised=roof_right-roof_left<width*.92
    if raised:
        candidates=[(a,b,rows) for a,b,rows in edges if abs(a-roof_left)<5 and abs(b-roof_right)<5]
        if not candidates:
            return None
        a,b,rows=max(candidates,key=lambda q:q[2][-1]-q[2][0])
        main=(b,right) if a-left<right-b else (left,a)
        base_lines=levels(*main)
        if len(base_lines)!=1:
            return None
        zbase=floor-base_lines[0]
        adds=[cuboid(left,top,0,right,bottom,zbase),cuboid(a,rows[0],zbase,b,rows[-1],height)]
        inside=[r for r in rows[1:-1] if line_weight(gray,"h",r,a,b)>weight*.72]
        top_levels=[v for v in levels(a,b,hidden=True) if v<base_lines[0]-3]
        if inside:
            if len(inside)!=2 or len(top_levels)!=1:
                return None
            cuts.append(cuboid(a,inside[0],floor-top_levels[0],b,inside[1],height))
    else:
        adds=[cuboid(left,top,0,right,bottom,height)]
        requests=[]
        for a,b,rows in edges:
            rows=[r for i,r in enumerate(rows) if i in (0,len(rows)-1) or not any(abs(r-y)<4 for x,y,rad in circles)]
            if len(rows)!=2:
                continue
            # A dimensioned half-section can show a floor on only half of the feature.
            mids=(a,(a+b)//2,b)
            zrows=sorted(set(levels(a,b)+levels(*mids[:2])+levels(*mids[1:])))
            support=[]
            for y in zrows:
                if any(line_weight(gray,"h",y,u,v)>weight*.66 and covered(mask,"h",y,u,v)>.9 for u,v in
                       [(a,b),(mids[0],mids[1]),(mids[1],mids[2])]):
                    support.append(y)
            hidden=np.mean([covered(mask,"h",r,a,b) for r in rows])<.94
            requests.append((a,b,rows,hidden,groups(support)))
        for a,b,rows,hidden,support in requests:
            # Transfer a section height only between matching mirror footprints.
            if not support:
                for u,v,rr,hh,ss in requests:
                    if hh==hidden and max(abs((left+right-a)-v),abs((left+right-b)-u),abs(rr[0]-rows[0]),abs(rr[-1]-rows[-1]))<6:
                        support=ss
                        break
            if len(support)!=1:
                continue
            level=floor-int(round(float(np.mean(support[0]))))
            cuts.append(cuboid(a,rows[0],0 if hidden else level,b,rows[-1],level if hidden else height))
    holes=[[round((x-left)*scale,4),round((bottom-y)*scale,4),round(rad*scale,4)] for x,y,rad in circles]
    return {"adds":adds,"cuts":cuts,"bores":sorted(holes),"height":round(height*scale,4),
            "boxes":{k:[round(v/ratio) for v in vals] for k,vals in
                (("front",(left,ceiling,width+1,height+1)),("top",(left,top,width+1,depth+1)))}}


def fit_sections(gray,ratio):
    attempts=[]
    for threshold in (114,133,152):
        model=machined(gray,(gray<threshold).astype(np.uint8),ratio)
        if model:
            attempts.append(model)
    def agrees(a,b):
        for key in ("adds","cuts","bores"):
            if len(a[key])!=len(b[key]) or (a[key] and not np.allclose(a[key],b[key],atol=1.6,rtol=.007)):
                return False
        return True
    for model in attempts:
        votes=sum(agrees(model,other) for other in attempts)
        model["passes"]=votes
    best=max(attempts,key=lambda a:a["passes"],default=None)
    return best if best and best["passes"]>=2 else None
