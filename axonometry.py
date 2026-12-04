"""Fit two adjoining prismatic faces to measured axonometric edges in an image."""
import itertools
import math

import cv2 as cv
import numpy as np
from shapely.geometry import Polygon


def _edges(poly):
    for a,b in zip(poly,np.roll(poly,-1,axis=0)):
        length = np.linalg.norm(b-a)
        if length>1:
            yield a,b,(b-a)/length,length


def _seam(wall,base,span):
    matches=[]
    for a,b,u,length in _edges(wall):
        if length<span*.15 or not 0.15<abs(u[1])<0.83:
            continue
        for c,d,v,size in _edges(base):
            if size<span*.15 or abs(u@v)<0.993:
                continue
            normal=np.array([-u[1],u[0]])
            if max(abs((c-a)@normal),abs((d-a)@normal))>max(6,span*.025):
                continue
            if (a-c)@(a-c)+(b-d)@(b-d) > (a-d)@(a-d)+(b-c)@(b-c):
                c,d=d,c
            if max(np.linalg.norm(a-c),np.linalg.norm(b-d))>max(12,length*.14):
                continue
            matches.append((min(length,size),(a+c)/2,(b+d)/2))
    if not matches:
        return None
    _,a,b=max(matches,key=lambda m:m[0])
    return (a,b) if a[0]<b[0] else (b,a)


def _sweep(mask,poly,shift):
    integer=lambda pts:np.rint(pts).astype(np.int32)
    cv.fillPoly(mask,[integer(poly),],1)
    cv.fillPoly(mask,[integer(poly+shift)],1)
    for a,b in zip(poly,np.roll(poly,-1,axis=0)):
        cv.fillConvexPoly(mask,integer(np.array([a,b,b+shift,a+shift])),1)


def _fit_depths(outline,base,wall,a,b,direction):
    # Fit the two depths independently, then jointly; measure the entire outer silhouette.
    lo=outline.min(axis=0)-2
    scale=150/max(np.ptp(outline,axis=0))
    convert=lambda pts:(pts-lo)*scale+2
    target=np.zeros(tuple(np.ceil(np.ptp(outline,axis=0)[::-1]*scale+8).astype(int)),np.uint8)
    cv.fillPoly(target,[np.rint(convert(outline)).astype(np.int32)],1)
    floor=convert(base);upright=convert(wall);ends=convert(np.array([a,b]))
    def score(y,z):
        draw=np.zeros_like(target)
        rear=-direction*y
        down=np.array([0.,z])
        _sweep(draw,floor,down)
        _sweep(draw,upright,rear)
        _sweep(draw,np.array([ends[0],ends[1],ends[1]+rear,ends[0]+rear]),down)
        return cv.countNonZero(draw&target)/max(1,cv.countNonZero(draw|target))
    best=(0.,0.,0.)
    for step,ys,zs in ((6.,range(3,62,6),range(3,62,6)),(1.,None,None)):
        if ys is None:
            ys=np.arange(max(1,best[1]-6),best[1]+6.1,step)
            zs=np.arange(max(1,best[2]-6),best[2]+6.1,step)
        for y,z in itertools.product(ys,zs):
            fit=score(y,z)
            if fit>best[0]:
                best=(fit,y,z)
    return best[0],best[1]/scale,best[2]/scale


def fit_flange_faces(contours,tree,index,outer):
    span=max(np.ptp(outer,axis=0))
    def children(i):
        j=tree[i][2]
        while j>=0:
            yield j
            j=tree[j][0]
    faces=[i for i in children(index) if cv.contourArea(contours[i])>cv.contourArea(contours[index])*.06]
    if not 2<=len(faces)<=8:
        return None
    approx=lambda c:cv.approxPolyDP(c,max(1.0,cv.arcLength(c,True)*.002),True).reshape(-1,2).astype(float)
    outline=approx(contours[index])
    best=None
    for wall_i,base_i in itertools.permutations(faces,2):
        wall,base=approx(contours[wall_i]),approx(contours[base_i])
        if not any(abs(e[2][0])<0.1 and e[3]>span*.18 for e in _edges(wall)):
            continue
        if any(abs(e[2][0])<0.12 and e[3]>span*.15 for e in _edges(base)):
            continue
        seam=_seam(wall,base,span)
        if not seam:
            continue
        a,b=seam
        u=(b-a)/np.linalg.norm(b-a)
        candidates=[(length,vec) for _,_,vec,length in _edges(base)
                    if abs(u@vec)<.8 and .16<abs(vec[1])<.84 and length>span*.12]
        if not candidates:
            continue
        v=max(candidates,key=lambda r:r[0])[1]
        if v[1]<0:
            v=-v
        vertical=np.array([0.,-1.])
        invbase=np.linalg.inv(np.column_stack((u,v)))
        invwall=np.linalg.inv(np.column_stack((u,vertical)))
        if min(((base-a)@invbase.T)[:,1])<-span*.04 or min(((wall-a)@invwall.T)[:,1])<-span*.04:
            continue
        fit,wall_depth,base_depth=_fit_depths(outline,base,wall,a,b,v)
        if fit<.94 or min(wall_depth,base_depth)<span*.022 or best and fit<=best["agreement"]:
            continue
        scale=100/np.linalg.norm(b-a)
        def face(poly,i,inverse):
            def convert(points,snap=False):
                uv=(points-a)@inverse.T*scale
                if snap:
                    for p in uv:
                        if abs(p[1]) < 5:
                            p[1]=0
                            if abs(p[0])<5:p[0]=0
                            if abs(p[0]-100)<5:p[0]=100
                ring = np.round(uv,4).tolist()
                return [p for i,p in enumerate(ring) if p!=ring[i-1]]
            boundary=convert(poly,True)
            cutouts=[]
            circles=[]
            for j in children(i):
                if cv.contourArea(contours[j])<max(40,cv.contourArea(contours[i])*.006):
                    continue
                pts=convert(approx(contours[j]))
                if len(pts)<3:continue
                polygon=Polygon(pts)
                if not polygon.is_valid or not Polygon(boundary).contains(polygon):
                    return None
                center=np.array(polygon.centroid.coords[0])
                radii=np.linalg.norm(np.asarray(pts)-center,axis=1)
                if len(pts)>=8 and radii.min()>radii.max()*.85:
                    circles.append([center.round(4).tolist(),round(math.sqrt(polygon.area/math.pi),4)])
                else:
                    cutouts.append(pts)
            if not Polygon(boundary,cutouts).is_valid:return None
            return {"outer":boundary,"holes":cutouts,"circles":circles}
        w=face(wall,wall_i,invwall);f=face(base,base_i,invbase)
        if w and f:
            best={"base":f,"wall":w,"base_depth":round(base_depth*scale,4),
                  "wall_depth":round(wall_depth*scale,4),"agreement":fit}
    return best
