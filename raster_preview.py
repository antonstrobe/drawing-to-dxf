"""Local draft reconstruction from observed closed silhouettes in orthographic views."""
from dataclasses import dataclass
import itertools

import cv2 as cv
import numpy as np
from shapely.geometry import Polygon

from hub_preview import fit_hub
from axonometry import fit_flange_faces
from section_preview import fit_sections


@dataclass
class Outline:
    box: tuple
    outer: list
    holes: list
    area: float
    axon: dict | None = None


def _ring(contour):
    eps = max(0.9, cv.arcLength(contour, True) * 0.0015)
    pts = cv.approxPolyDP(contour, eps, True).reshape(-1, 2).tolist()
    if len(pts) < 3 or len(pts) > 160 or not Polygon(pts).is_valid:
        return None
    return pts


def _outlines(ink, kernel):
    disk = cv.getStructuringElement(cv.MORPH_ELLIPSE, (kernel, kernel))
    mask = cv.morphologyEx(ink, cv.MORPH_OPEN, disk)
    mask = cv.morphologyEx(mask, cv.MORPH_CLOSE, cv.getStructuringElement(cv.MORPH_ELLIPSE, (3, 3)))
    contours, hierarchy = cv.findContours(mask, cv.RETR_TREE, cv.CHAIN_APPROX_SIMPLE)
    if hierarchy is None:
        return []
    tree = hierarchy[0]
    def children(i):
        j = tree[i][2]
        while j >= 0:
            yield j
            j = tree[j][0]

    candidates = []
    height, width = mask.shape
    for i, contour in enumerate(contours):
        if tree[i][3] >= 0:
            continue
        x,y,w,h = cv.boundingRect(contour)
        area = cv.contourArea(contour)
        if min(w,h) < 20 or area < max(100,ink.size*0.0025,w*h*0.14):
            continue
        if w > width*0.97 and h > height*0.97:
            continue
        outer = _ring(contour)
        if not outer:
            continue
        # An ink outline has a nearly matching inner edge. Skip that edge and
        # take enclosed ink loops. A filled silhouette has direct cutouts.
        sub = list(children(i))
        inner = max(sub,key=lambda j:cv.contourArea(contours[j]),default=None)
        outlined = inner is not None and cv.contourArea(contours[inner]) > area*0.77
        indices = list(children(inner)) if outlined else sub
        holes = []
        for j in indices:
            if cv.contourArea(contours[j]) < max(22,area*0.0007):
                continue
            hole = _ring(contours[j])
            if hole:
                holes.append(hole)
        axon = None
        if len(sub)>=2 and area>ink.size*.01:
            axon = fit_flange_faces(contours,tree,i,np.array(outer))
        if len(holes)>32 or (not axon and not Polygon(outer,holes).is_valid):
            continue
        candidates.append(Outline((x,y,w,h),outer,holes,area,axon))
    return sorted(candidates,key=lambda v:v.area,reverse=True)[:20]


def _aligned(a,b,axis):
    # Corresponding orthographic views share a horizontal or vertical extent.
    start, size, other, span = (0,2,1,3) if axis == "x" else (1,3,0,2)
    a,b = a.box,b.box
    tol = max(4, max(a[size],b[size])*0.065)
    separated = a[other]+a[span] < b[other]+2 or b[other]+b[span] < a[other]+2
    return separated and abs(a[start]-b[start]) < tol and abs(a[start]+a[size]-b[start]-b[size]) < tol


def _views(parts):
    if not parts:
        return {}
    layouts = []
    for front in parts:
        tops = [p for p in parts if _aligned(front,p,"x")]
        sides = [p for p in parts if _aligned(front,p,"z")]
        for top, side in itertools.product(tops or [None], sides or [None]):
            views = {k:v for k,v in (("front",front),("top",top),("side",side)) if v is not None}
            # For a pair alone use the upper or left view as the frontal view.
            primary = front is min(views.values(),key=lambda p:(p.box[1]//12,p.box[0]))
            score = (len(views), sum(p.area for p in views.values()),primary)
            layouts.append((score,views))
    best = max(layouts,key=lambda pair:pair[0])[1]
    if len(best)==1 and len(parts)>1 and parts[1].area>parts[0].area*0.35:
        return {}
    return best


def _normalized(part):
    x,y,w,h = part.box
    def coords(ring):
        return [[round((u-x)/(w-1),5),round(1-(v-y)/(h-1),5)] for u,v in ring]
    return [coords(part.outer),*[coords(hole) for hole in part.holes]]


def _mask(loops):
    mask = np.zeros((96,96),np.uint8)
    for i,loop in enumerate(loops):
        pts = np.rint(np.asarray(loop)*95).astype(np.int32)
        cv.fillPoly(mask,[pts],1 if i==0 else 0)
    return mask.astype(bool)


def _agreement(profiles):
    masks = {k:_mask(v) for k,v in profiles.items()}
    front = masks["front"]
    hull = np.broadcast_to(front[:,None,:],(96,96,96)).copy()
    if "top" in masks:
        hull &= masks["top"][None,:,:]
    if "side" in masks:
        hull &= masks["side"][:,:,None]
    projected = {"front":hull.any(axis=1),"top":hull.any(axis=0),"side":hull.any(axis=2)}
    return min(np.sum(projected[k]&v)/max(1,np.sum(projected[k]|v)) for k,v in masks.items())


def remove_sheet_border(gray):
    h,w=gray.shape
    boundary=[]
    for axis,view in enumerate((gray,gray.T)):
        height,width=view.shape
        mask=(view<220).astype(np.uint8)
        line=cv.morphologyEx(mask,cv.MORPH_CLOSE,np.ones((1,max(3,width//180)),np.uint8))
        # Only long continuous lines near the sheet margins qualify.
        length=max(16,int(width*.72))
        long=cv.morphologyEx(line,cv.MORPH_OPEN,np.ones((1,length),np.uint8))
        idx=np.flatnonzero(long.sum(axis=1)>=length)
        boundary.append(([int(k) for k in idx if k<height*.16],
                         [int(k) for k in idx if k>height*.84]))
    if sum(bool(side) for pair in boundary for side in pair)<3:
        return gray,False
    clean=gray.copy()
    for axis,pair in enumerate(boundary):
        view=clean.T if axis else clean
        for line in (*pair[0],*pair[1]):
            view[max(0,line-1):line+2]=255
    return clean,True


def reconstruct(image):
    gray = np.asarray(image.convert("L"))
    h,w = gray.shape
    ratio = min(1.0,1400/max(h,w))
    if ratio < 1:
        gray = cv.resize(gray,None,fx=ratio,fy=ratio,interpolation=cv.INTER_AREA)
    border = np.concatenate((gray[0],gray[-1],gray[:,0],gray[:,-1]))
    if np.median(border)<100:
        gray = 255-gray
    threshold,_ = cv.threshold(gray,0,255,cv.THRESH_BINARY+cv.THRESH_OTSU)
    if float(np.percentile(gray,99))-float(gray.min())<35:
        return None
    gray,framed=remove_sheet_border(gray)
    hub=fit_hub(gray,ratio)
    if hub:
        return {"hub":hub,"boxes":hub["boxes"]}
    sections = fit_sections(gray,ratio)
    if sections:
        return {"sections":sections,"boxes":sections["boxes"]}
    # Re-extract from the original with independent ink thresholds and line widths.
    attempts = []
    axons = []
    for shift,kernel in ((0,3),(-18,3),(12,1)):
        ink = (gray < np.clip(threshold+shift,45,190)).astype(np.uint8)*255
        parts = _outlines(ink,kernel)
        axons.extend((p.axon,p.box) for p in parts if p.axon)
        views = _views([p for p in parts if not p.axon])
        if not views:
            continue
        profiles = {k:_normalized(v) for k,v in views.items()}
        fit = _agreement(profiles)
        if "side" in profiles and "top" in profiles:
            flipped = dict(profiles,side=[[[1-u,v] for u,v in r] for r in profiles["side"]])
            other = _agreement(flipped)
            if other > fit+0.02:
                profiles,fit = flipped,other
        attempts.append((views,profiles,fit))
    iso = None
    if axons:
        shape,box = max(axons,key=lambda pair:pair[0]["agreement"])
        support_iso = sum(max(abs(a-b) for a,b in zip(box,other))<=6 and
                          abs(s["wall_depth"]-shape["wall_depth"])<max(3,shape["wall_depth"]*.12) and
                          abs(s["base_depth"]-shape["base_depth"])<max(3,shape["base_depth"]*.12)
                          for s,other in axons)
        if support_iso>=2:
            iso = {"shape":shape,"box":[round(n/ratio) for n in box],"passes":int(support_iso)}
    if not attempts:
        return {"iso":iso,"boxes":{"iso":iso["box"]}} if iso else None

    masks={id(a):{k:_mask(rings) for k,rings in a[1].items()} for a in attempts}
    def support(attempt):
        views,_,_ = attempt
        votes=0
        for candidate in attempts:
            other=candidate[0]
            if other.keys()!=views.keys():
                continue
            for k,v in views.items():
                a,b=masks[id(attempt)][k],masks[id(candidate)][k]
                if (len(other[k].holes)!=len(v.holes) or
                    max(abs(s-t) for s,t in zip(v.box,other[k].box))>max(5,max(v.box[2:])*.03) or
                    np.count_nonzero(a & b)<.94*np.count_nonzero(a | b)):
                    break
            else:
                votes+=1
        return votes

    attempts_ok=[a for a in attempts if support(a)>=2 and (not framed or len(a[0])>=2) and a[2]>=.88]
    if not attempts_ok:
        return {"iso":iso,"boxes":{"iso":iso["box"]}} if iso else None
    best = max(attempts_ok,key=lambda a:(support(a)>=2,len(a[0]),support(a),a[2]))
    views,profiles,fit = best
    front = views["front"]
    width,height = front.box[2:]
    depth = 7.0
    if "top" in views:
        depth = 100*views["top"].box[3]/width
    elif "side" in views:
        depth = 100*views["side"].box[2]/width
    depth_mismatch = "top" in views and "side" in views and abs(views["side"].box[2]-views["top"].box[3])>0.08*views["top"].box[3]
    return {"iso":iso,"profiles":profiles,"size":[100,round(depth,4),round(100*height/width,4)],
            "fit":round(float(fit)*100), "passes":support(best), "depth_mismatch":depth_mismatch,
            "boxes":{k:[round(n/ratio) for n in v.box] for k,v in views.items()} | ({"iso":iso["box"]} if iso else {})}
