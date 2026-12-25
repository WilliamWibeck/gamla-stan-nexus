"""The ground of Stadsholmen: heights in metres above the water on a 2 m grid (terrain.npz), read by hill() in build_gamla_stan.py.

Where the steep edges run is taken from Lantmaeteriet's terrain shading of the bare ground (minkarta.lantmateriet.se):
an almost cliff-like step just west of Oesterlaanggatan, a second one between Praestgatan and Vaesterlaanggatan.
The heights themselves are estimates: Maarten Trotzigs graend climbs 36 steps, about 6 m; the squares and slopes are fitted round that.
Heights are fixed at the points below and solved along the street network, so streets always meet at one level."""
import json, math, os
import numpy as np
from scipy.sparse import coo_matrix, diags
from scipy.sparse.linalg import spsolve
from scipy.spatial import cKDTree
from scipy.interpolate import LinearNDInterpolator
from scipy.ndimage import gaussian_filter
HERE=os.path.dirname(os.path.abspath(__file__))
X0,Y0,X1,Y1,CELL=-360,-330,340,420,2
RELIEF=1.5   # the hill is drawn this much higher than it is (buildings are not), so it reads from above; 1 = true scale
QUAY=2.0
CONTROLS={   # street: [(share of its length, height)]
 "Västerlånggatan":[(0,4.6),(.25,6.0),(.5,6.8),(.65,6.6),(.8,5.2),(1,3.8)],
 "Prästgatan":[(0,8.6),(.3,11.6),(.5,12.2),(.7,11.6),(.9,9.6)],
 "Österlånggatan":[(0,5.2),(.25,5.4),(.4,4.9),(.6,4.4),(.8,4.1),(1,3.6)],
 "Köpmangatan":[(0,14),(.5,13.2),(1,11.0)], "Köpmanbrinken":[(0,5.3),(.5,11.0),(1,4.9)],
 "Baggensgatan":[(0,11.2),(.5,10.8),(.9,9.6)], "Själagårdsgatan":[(0,12.0),(.6,11.6),(1,11.0)],
 "Svartmangatan":[(0,14),(.5,13),(.85,11.2)], "Skomakargatan":[(0,14),(.5,13.6),(1,12.4)], "Kindstugatan":[(.5,12.8)],
 "Tyska Stallplan":[(.5,9.8)], "Mårten Trotzigs gränd":[(0,9.6),(1,3.9)],
 "Trångsund":[(.5,13.2)], "Storkyrkobrinken":[(0,3.4),(.9,12.0)], "Trädgårdsgatan":[(.5,13.2)], "Bollhusgränd":[(.5,11.6)],
 "Stora Nygatan":[(0,3.4),(.5,3.9),(1,3.0)], "Lilla Nygatan":[(0,3.0),(.5,3.0),(1,2.8)], "Munkbrogatan":[(.5,2.6)], "Munkbron":[(.5,2.3)],
 "Myntgatan":[(0,3.2),(1,4.4)], "Skeppsbron":[(0,2.3),(.5,2.2),(1,2.3)], "Järntorgsgatan":[(1,2.7)], "Kornhamnstorg":[(.5,2.5)]}
POINTS=[((0,0),14.0),((-52,76),12.6),((30,150),11.6)]
def along(line,step=4):
    out=[];d=0;tot=sum(math.dist(a,b) for a,b in zip(line,line[1:]))
    for a,b in zip(line,line[1:]):
        L=math.dist(a,b); n=max(1,round(L/step))
        for i in range(n): out.append((a[0]+(b[0]-a[0])*i/n,a[1]+(b[1]-a[1])*i/n,(d+L*i/n)/tot))
        d+=L
    return out+[(*line[-1],1)]
def solve(streets,shore):
    P=[];E=[];W=[];C=[];wd=[]
    for s in streets:
        if s["name"]=="Skeppsbron": pass
        pts=along(s["line"]); k=len(P); P+=[p[:2] for p in pts]; wd+=[s["width"]]*len(pts); f=np.array([p[2] for p in pts])
        for i in range(len(pts)-1): E.append((k+i,k+i+1)); W.append(4/max(.5,math.dist(pts[i][:2],pts[i+1][:2])))
        for t,h in CONTROLS.get(s["name"],[]): C.append((k+int(np.argmin(abs(f-t))),h,s["name"]))
    P=np.array(P)
    for a,b in cKDTree(P).query_pairs(4.2): E.append((a,b)); W.append(6)      # crossings and joints share a level
    n=len(P); i,j=np.array(E).T; w=np.array(W); L=coo_matrix((w,(i,j)),(n,n)); L=L+L.T; L=diags(np.asarray(L.sum(1)).ravel())-L
    d=np.zeros(n); r=np.zeros(n)
    for k,h,_ in C: d[k]+=20; r[k]+=20*h
    # streets no height reaches fall back on a low, flat shore level
    h=spsolve((L+diags(d+1e-5)).tocsc(),r+1e-5*3.0)
    for k,t,name in C:
        if abs(h[k]-t)>.9: print("compromise",name,"wanted",t,"got",round(h[k],1))
    pts=[];hs=[]
    N=cKDTree(P)
    for s0 in range(n):
        near=N.query_ball_point(P[s0],6); q=P[near]-P[near].mean(0); u=np.linalg.svd(q)[2][0] if len(near)>2 else np.array([1,0]); m=np.array([-u[1],u[0]])*min(wd[s0]/2,4)*.8
        for o in(-1,0,1): pts.append(P[s0]+m*o); hs.append(h[s0])           # level across the street
    for p,t in POINTS: pts.append(p); hs.append(t)
    for p in shore: pts.append(p); hs.append(2.0)
    for p in((X0-60,Y0-60),(X1+60,Y0-60),(X1+60,Y1+60),(X0-60,Y1+60)): pts.append(p); hs.append(2.0)
    gx,gy=np.meshgrid(np.arange(X0,X1+1,CELL),np.arange(Y0,Y1+1,CELL)); return gaussian_filter(LinearNDInterpolator(np.array(pts),np.array(hs))(gx,gy),1.1)
def make(isle):
    st=json.load(open(HERE+"/streets.json")); b=isle.exterior; shore=[b.interpolate(d).coords[0] for d in range(0,int(b.length),8)]
    np.savez_compressed(HERE+"/terrain.npz",h=solve(st,shore).astype("f4"))
_g=None
def ground(x,y):
    global _g
    if _g is None: _g=np.load(HERE+"/terrain.npz")["h"].tolist()
    i,j=(x-X0)/CELL,(y-Y0)/CELL
    if not(0<=i<len(_g[0])-1 and 0<=j<len(_g)-1): return 2.0
    a,b=int(i),int(j); u,v=i-a,j-b
    h=(_g[b][a]*(1-u)+_g[b][a+1]*u)*(1-v)+(_g[b+1][a]*(1-u)+_g[b+1][a+1]*u)*v
    return QUAY+(h-QUAY)*RELIEF
