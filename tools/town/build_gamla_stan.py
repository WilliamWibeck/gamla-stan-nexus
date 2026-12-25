"""Gamla Stan c. 1780 - builds the scene in Blender (run: blender -b -P build_gamla_stan.py, or python with the bpy module).
Ground heights in terrain.py. Street layout traced by hand from OpenStreetMap ((c) OpenStreetMap contributors). Building outlines in plots.json are traced from it too (trace_plots.py); heights, facades and roofs are invented.
Needs shapely in Blender's Python."""
import bpy, math, random, json, os, sys, colorsys
from shapely.geometry import Polygon, LineString, Point, MultiPolygon, box as sbox
from shapely.ops import unary_union, split
from shapely import affinity
random.seed(1780)
OUT=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,OUT); import terrain
S=.7
def P(p): return ((p[0]-764)*S, -(p[1]-202)*S)      # traced pixel -> metres, origin Stortorget, y = north
def C(p): return P((261+.8758*p[0],48+.8758*p[1]))   # second trace sheet
def A(p): return P((p[0],p[1]-478))                  # northern trace sheet
sheet=lambda la,lo:(lambda p:(-46.9+(lo-18.07)*56794+(p[0]-697)*.3497,-177.6+(la-59.3234)*111320-(p[1]-456)*.3497))
N2=sheet(59.326968,18.073341); M1=sheet(59.324732,18.068519); M2=sheet(59.324732,18.073341); R1=sheet(59.325701,18.065); W1=sheet(59.32473,18.0637); S2=sheet(59.32257,18.073341)
PG=lambda f,*a: Polygon([f(p) for p in a]).buffer(0)
# ---------- ground plan ----------
isle=PG(P,(250,0),(300,-53),(352,-98),(540,-98),(600,-123),(760,-203),(890,-283),(925,-300),(962,-268),(1015,-178),(1066,-98),(1108,-28),(1150,62),(1180,132),(1184,212),(1174,302),(1157,400),(1133,480),(1106,560),(1080,650),(1052,716),(1020,712),(960,692),(890,675),(860,650),(830,622),(760,612),(680,602),(640,588),(600,565),(560,535),(520,500),(480,460),(450,410),(430,360),(420,300),(418,240),(405,190),(380,162),(345,122),(300,72),(262,27))
rid=PG(P,(185,10),(100,-8),(30,20),(-5,60),(-12,160),(-18,290),(30,320),(100,388),(185,438),(230,443),(305,432),(345,395),(362,365),(350,310),(330,255),(312,205),(292,165),(262,105),(225,50))
helge=PG(A,(435,310),(440,270),(480,215),(510,165),(560,130),(660,110),(700,92),(750,100),(785,150),(780,200),(755,238),(650,298),(560,348),(500,350))
norr=PG(P,(-3000,-330),(-300,-300),(305,-288),(400,-320),(470,-360),(640,-425),(780,-470),(950,-480),(1080,-430),(1160,-380),(1260,-270),(1330,-230),(1500,-150),(1700,-300),(3000,-500),(3000,-3000),(-3000,-3000))
sod=PG(P,(-3000,860),(-300,800),(300,810),(480,832),(640,830),(760,790),(850,815),(960,850),(1100,872),(1400,900),(3000,1100),(3000,3200),(-3000,3200))
streets=[(s["name"],s["width"],s["main"],s["line"]) for s in json.load(open(OUT+"/streets.json"))]   # from trace_streets.py
LANES=unary_union([LineString(s[3]).buffer(max(.8,min(s[1],3)/2),cap_style=2) for s in streets if s[0]!="Skeppsbron"])
stortorget=PG(M2,(208,338),(354,310),(366,372),(345,388),(244,432))
squares=[stortorget,PG(P,(925,543),(988,536),(978,588),(930,594)),PG(P,(968,176),(1002,176),(1002,205),(972,205)),
 PG(P,(700,592),(748,522),(800,540),(850,590),(890,655),(800,612)),PG(P,(525,470),(566,435),(610,505),(650,585),(560,530)),
 PG(A,(375,615),(395,560),(430,525),(480,568),(455,612),(410,640))]
palhull=PG(A,(640,385),(850,255),(930,212),(1012,382),(952,432),(822,520),(705,508),(668,470))
slottsb=PG(A,(778,522),(822,505),(952,425),(1060,405),(1110,470),(1000,505),(925,545),(790,556))
churchS=PG(A,(686,540),(768,508),(792,585),(715,610))
yardT=PG(C,(600,350),(652,298),(705,340),(690,380),(748,482),(735,500))
riddH=PG(R1,(630,290),(765,195),(945,405),(812,520))
def shorebuf(i0,pts,w): return LineString(pts).buffer(w)
east=LineString([P(p) for p in[(925,-300),(962,-268),(1015,-178),(1066,-98),(1108,-28),(1150,62),(1180,132),(1184,212),(1174,302),(1157,400),(1133,480),(1106,560),(1080,650),(1052,716)]])
west=LineString([P(p) for p in[(890,675),(860,650),(830,622),(760,612),(680,602),(640,588),(600,565),(560,535),(520,500),(480,460),(450,410),(430,360),(420,300),(418,240),(405,190),(380,162)]])
rest=LineString([P(p) for p in[(1052,716),(1020,712),(960,692),(890,675)]])
north=LineString([P(p) for p in[(345,122),(250,0),(352,-98),(540,-98),(600,-123),(760,-203),(925,-300)]])
road=unary_union([LineString(s[3]).buffer(s[1]/2,cap_style=2) for s in streets])
built=isle.difference(unary_union([road,palhull.buffer(9),slottsb,churchS.buffer(5),yardT,riddH,PG(A,(596,385),(760,240),(900,170),(1000,180),(1110,400),(1060,420),(950,440),(640,420)),east.buffer(24),west.buffer(13),rest.buffer(7),north.buffer(9)]+squares))
rtorg=PG(A,(160,640),(275,655),(298,690),(312,742),(280,765),(205,762),(170,735),(60,742),(150,700))
rroads=unary_union([LineString([A(p) for p in a]).buffer(3) for a in[[(60,560),(165,650)],[(205,500),(150,590),(160,650)],[(60,742),(130,820)],[(200,740),(200,900)],[(-10,640),(70,745)]]])
rbuilt=rid.buffer(-11).difference(unary_union([rtorg,rroads]))
hbuilt=helge.buffer(-9).difference(LineString([A((480,215)),A((560,350))]).buffer(5).union(LineString([A((640,90)),A((750,280))]).buffer(6)))
def grid(poly,sx,sy,ang,w):
    c=poly.centroid; o=[]
    for i in range(-30,31):
        o+= [LineString([(c.x+i*sx,c.y-3000),(c.x+i*sx,c.y+3000)]).buffer(w),LineString([(c.x-3000,c.y+i*sy),(c.x+3000,c.y+i*sy)]).buffer(w)]
    return affinity.rotate(unary_union(o),ang,origin=c)
nbuilt=norr.buffer(-22).intersection(sbox(-520,250,560,560)); nbuilt=nbuilt.difference(grid(nbuilt,75,55,28,5))
sbuilt=sod.buffer(-18).intersection(sbox(-520,-660,560,-420)); sbuilt=sbuilt.difference(grid(sbuilt,80,50,-6,5))
def fr(o,ang,k=1): return lambda x,y:(o[0]+x*k*math.cos(ang)-y*k*math.sin(ang),o[1]+x*k*math.sin(ang)+y*k*math.cos(ang))
pal=fr(N2((266,455)),math.atan2(117,190),.3497); PT=lambda u,v:pal(u,-v)
_p0=N2((266,455)); _ca,_sa=math.cos(math.atan2(117,190)),math.sin(math.atan2(117,190))
def UV(x,y): dx,dy=(x-_p0[0])/.3497,(y-_p0[1])/.3497; return dx*_ca+dy*_sa,dx*_sa-dy*_ca     # palace axes: u east, v south
terrain.make(isle)
def sbprofile(u): return 2.3+9.2*terrain.RELIEF*(1-min(1,max(0,(u-130)/300)))
_ss=lambda a,b_,x:(lambda t:t*t*(3-2*t))(min(1,max(0,(x-a)/(b_-a))))
def hill(x,y):
    h=_hill(x,y); u,v=UV(x,y)
    w=_ss(200,290,v)*(1-_ss(450,560,v))*_ss(-240,-150,u)*(1-_ss(420,500,u))
    return h+(sbprofile(u)-h)*w if w>0 else h
def _hill(x,y):   # the town ridge, the rock of Riddarholmen, Soedermalm's cliff, Norrmalm's slope
    h=terrain.ground(x,y)+7.5*math.exp(-((x+398)/52)**2-((y-5)/78)**2)
    if y<-445: h+=25*_ss(-452,-545,y)*(.82+.18*math.sin(x*.011+1))+9*_ss(-540,-760,y)
    if y>300: h+=9*_ss(330,520,y)*(.7+.3*math.sin(x*.008))
    return h
# ---------- mesh collecting ----------
M={}
def face(mat,vs,col):
    m=M.setdefault(mat,([],[],[])); n=len(m[0]); m[0].extend(vs); m[1].append(tuple(range(n,n+len(vs)))); m[2].extend(col if isinstance(col,list) else [col]*len(vs))
def jit(c,a=.06):
    k=1+random.uniform(-a,a); return tuple(min(1,max(0,v*k)) for v in c)
def hexc(h): return tuple((int(h[i:i+2],16)/255)**2.2 for i in(0,2,4))
WALL=[hexc(h) for h in"d9a860 cf9450 e0bd84 e6d2ab c98a5a b8694a d8b9a0 cdbb98 a8543c dcc9a4 c7a27a e2c79a b9a78a".split()]
ROOF=[hexc(h) for h in"a5492f b3553a 96402b a9583c 8a3d2c b86546 7c3b2c 4a4340".split()]
COP=hexc("6f9c88"); STONE=hexc("cdbf9f"); PAL=hexc("cfa676"); DARK=hexc("3a3431"); WOOD=hexc("6b4a30"); BRICK=hexc("a4523a")
smoke=[]
def ori(poly): 
    from shapely.geometry.polygon import orient
    return list(orient(poly,1).exterior.coords)[:-1]
def windows(a,b,z0,z1,fl=3.1,sp=2.7,first=1.0):
    L=math.dist(a,b)
    if L<3: return
    ux,uy=(b[0]-a[0])/L,(b[1]-a[1])/L; nx,ny=uy,-ux; n=max(1,int((L-1)/sp)); g=L/n
    f=z0+first
    while f+1.9<z1:
        for i in range(n):
            t=g*(i+.5); w=.52; q=[]
            for s,z in((-w,f),(w,f),(w,f+1.6),(-w,f+1.6)): q.append((a[0]+ux*(t+s)+nx*.06,a[1]+uy*(t+s)+ny*.06,z))
            r=random.random(); face("window",q,[(r,0,0),(r,1,0),(r,1,1),(r,0,1)])
        f+=fl
def house(poly,h,others=None,wall=None,roof=None,base=None,rise=None,win=True,chim=True,detail=0):
    if poly.geom_type!="Polygon" or poly.area<18 or poly.buffer(-1.8).is_empty: return
    poly=Polygon(poly.simplify(1.0 if detail else .4).exterior)
    if not poly.is_valid: return
    c=poly.representative_point(); base=hill(c.x,c.y) if base is None else base
    e=base+h; wall=wall or jit(random.choice(WALL)); roof=roof or jit(random.choice(ROOF))
    r=list(poly.minimum_rotated_rectangle.exterior.coords); d1,d2=math.dist(r[0],r[1]),math.dist(r[1],r[2])
    a,b=(r[0],r[1]) if d1>=d2 else (r[1],r[2]); L=math.dist(a,b); u=((b[0]-a[0])/L,(b[1]-a[1])/L)
    m=poly.minimum_rotated_rectangle.centroid; dist=lambda p: abs((p[0]-m.x)*u[1]-(p[1]-m.y)*u[0])
    ridge=LineString([(m.x-u[0]*400,m.y-u[1]*400),(m.x+u[0]*400,m.y+u[1]*400)])
    dm=max(dist(p) for p in ori(poly)); rs=rise or min(dm*1.05,6.2)
    zt=lambda p: e+rs*(1-dist(p)/dm)
    parts=[g for g in split(poly,ridge).geoms if g.geom_type=="Polygon" and g.area>.2]
    for g in parts:
        o=ori(g); face("roof",[(p[0],p[1],zt(p)+.05) for p in o],roof)
        for p,q in zip(o,o[1:]+o[:1]):
            if dist(p)<.02 and dist(q)<.02: continue
            face("wall",[(p[0],p[1],base-12),(q[0],q[1],base-12),(q[0],q[1],zt(q)),(p[0],p[1],zt(p))],wall)
    o=ori(poly)
    if win:
        for p,q in zip(o,o[1:]+o[:1]):
            L=math.dist(p,q)
            if L<3: continue
            mx,my=(p[0]+q[0])/2+(q[1]-p[1])/L*1.0,(p[1]+q[1])/2-(q[0]-p[0])/L*1.0
            if others is not None and others.contains(Point(mx,my)): continue
            # on a slope each side starts at its own street: more floors downhill, fewer uphill
            g=hill((p[0]+q[0])/2+(q[1]-p[1])/L*2,(p[1]+q[1])/2-(q[0]-p[0])/L*2); b0=base+3.1*(-math.floor((base-g)/3.1+.35) if g<base else min(1,math.floor((g-base)/3.1+.4)))
            windows(p,q,b0,e)
            if detail: facade(p,q,b0,e,wall,detail,abs(zt(p)-zt(q))<.6)
    if detail and rs>3.2 and dm>3.6 and random.random()<.55:
        n=(-u[1],u[0])
        for sg in(-1,1):
            for t in([0] if max(d1,d2)<13 else [-.22,.22]):
                t*=max(d1,d2); dd=dm*.6; x,y=m.x+u[0]*t+sg*n[0]*dd,m.y+u[1]*t+sg*n[1]*dd
                if not poly.buffer(-1.4).contains(Point(x,y)): continue
                z=e+rs*.4-.3; an=math.atan2(n[1]*sg,n[0]*sg); bx(x,y,z-.8,2.6,1.7,2.5,an,"wall",wall); bx(x,y,z+1.7,3,2.1,.7,an,"roof",roof,top=.35)
                k=x+sg*n[0]*1.36,y+sg*n[1]*1.36; w_=.5; rr_=random.random()
                pts=[(k[0]+u[0]*s*w_,k[1]+u[1]*s*w_,zz) for s,zz in((-1,z+.1),(1,z+.1),(1,z+1.4),(-1,z+1.4))]; face("window",pts,[(rr_,0,0),(rr_,1,0),(rr_,1,1),(rr_,0,1)])
    if chim:
        for _ in range(1+(poly.area>150)):
            t=random.uniform(-.35,.35)*max(d1,d2); x,y=m.x+u[0]*t,m.y+u[1]*t
            if poly.contains(Point(x,y)):
                bx(x,y,e+rs-1.5,1.1,1.5,3.2,math.atan2(u[1],u[0]),"wall",jit(hexc("9c6a50"))); smoke.append((x,y,e+rs+1.8))
GOLD=hexc("c79a3a")
def strip(p,q,z,h,out,mat,col):
    L=math.dist(p,q); nx,ny=(q[1]-p[1])/L*out,-(q[0]-p[0])/L*out; a,b_=(p[0]+nx,p[1]+ny),(q[0]+nx,q[1]+ny)
    face(mat,[(*a,z),(*b_,z),(*b_,z+h),(*a,z+h)],col); face(mat,[(*p,z+h),(*a,z+h),(*b_,z+h),(*q,z+h)],col); face(mat,[(*p,z),(*q,z),(*b_,z),(*a,z)],col)
def panel(p,q,t,w,z,h,out,mat,col):
    L=math.dist(p,q); ux,uy=(q[0]-p[0])/L,(q[1]-p[1])/L; c=lambda s,zz:(p[0]+ux*(t+s)+uy*out,p[1]+uy*(t+s)-ux*out,zz)
    face(mat,[c(-w/2,z),c(w/2,z),c(w/2,z+h),c(-w/2,z+h)],col)
DOOR=[hexc(h) for h in"3f5a4a 5b3a26 2f4252 6a2f25 4a3b2c".split()]
def facade(p,q,base,e,wall,detail,level):
    L=math.dist(p,q); lt=tuple(min(1,v*1.25+.04) for v in wall); dk=tuple(v*.55 for v in wall)
    if level: strip(p,q,e-.45,.5,.38,"wall",lt)
    zz=min(hill(*p),hill(*q)); strip(p,q,zz-1,max(1.75,base-zz+1.7),.1,"wall",dk)
    if detail>1: strip(p,q,base+3.55,.22,.12,"wall",lt)
    if L>6:
        for t in ([L*random.uniform(.3,.7)] if L<16 else [L*.27,L*.73]):
            z=hill(p[0]+(q[0]-p[0])*t/L,p[1]+(q[1]-p[1])*t/L)-.1
            panel(p,q,t,2,z,3.1,.14,"quay",STONE); panel(p,q,t,1.3,z,2.6,.18,"wood",random.choice(DOOR))
        if detail>1 and random.random()<.3:
            t=L*random.uniform(.15,.85); ux,uy=(q[0]-p[0])/L,(q[1]-p[1])/L; x,y=p[0]+ux*t+uy*.8,p[1]+uy*t-ux*.8
            bx(x,y,base+3.1,.1,1,.75,math.atan2(uy,ux),"wood",random.choice([GOLD,hexc("33302c"),hexc("7a2f25")])); bx(x,y,base+3.95,.06,1.5,.06,math.atan2(uy,ux),"wood",hexc("2a2623"))
def bx(cx,cy,z,w,d,h,ang,mat,col,top=None,topmat=None,topcol=None,win=False):
    ca,sa=math.cos(ang),math.sin(ang); t=1 if top is None else top
    q=lambda k:[(cx+(x*w/2*ca-y*d/2*sa)*k,cy+(x*w/2*sa+y*d/2*ca)*k) for x,y in((-1,-1),(1,-1),(1,1),(-1,1))]
    b,tp=q(1),q(t)
    for i in range(4):
        j=(i+1)%4; face(mat,[(*b[i],z),(*b[j],z),(*tp[j],z+h),(*tp[i],z+h)],col)
        if win: windows(b[i],b[j],z,z+h,win[0],win[1],win[2])
    if t>0: face(topmat or mat,[(*p,z+h) for p in tp],topcol or col)
def lathe(cx,cy,prof,n,mat,col,rot=0):
    for (r0,z0),(r1,z1) in zip(prof,prof[1:]):
        for i in range(n):
            a,b=rot+2*math.pi*i/n,rot+2*math.pi*(i+1)/n
            v=[(cx+r0*math.cos(a),cy+r0*math.sin(a),z0),(cx+r0*math.cos(b),cy+r0*math.sin(b),z0),(cx+r1*math.cos(b),cy+r1*math.sin(b),z1),(cx+r1*math.cos(a),cy+r1*math.sin(a),z1)]
            if r1<.01: v=v[:3]
            elif r0<.01: v=[v[0],v[2],v[3]]
            face(mat,v,col)
# ---------- land ----------
def landscape(poly,c,st):
    global GREEN; GREEN=1; land(poly,c,st); GREEN=0
GREEN=0
def land(poly,col,step=9):
    x0,y0,x1,y1=poly.bounds; i=math.floor(x0/step)*step
    while i<x1:
        j=math.floor(y0/step)*step
        while j<y1:
            g=poly.intersection(sbox(i,j,i+step,j+step))
            for q in getattr(g,"geoms",[g]):
                if q.geom_type=="Polygon" and q.area>.05:
                    c=q.centroid; k=col
                    if poly is isle:
                        if any(s.contains(c) for s in squares): k=hexc("b3a386")
                        elif yardT.contains(c) or churchS.buffer(4).contains(c): k=hexc("7f8a58")
                        elif any(math.dist((c.x,c.y),s)<0 for s in ()): pass
                    face('grass' if GREEN else 'ground',[(p[0],p[1],hill(*p)) for p in ori(q)],k)
            j+=step
        i+=step
    o=ori(poly)
    for p,q in zip(o,o[1:]+o[:1]): face("quay",[(*p,-3),(*q,-3),(*q,hill(*q)),(*p,hill(*p))],jit(hexc("8f8877")))
for poly,c,s in((isle,hexc("9c8f78"),4),(rid,hexc("988d77"),8),(helge,hexc("93896f"),10),): land(poly,c,s)
for poly,c in((norr,hexc("8c8767")),(sod,hexc("7f8258"))):
    nb=sbox(-900,-900,900,700); n_,f_=poly.intersection(nb),poly.difference(nb); q0,norr_,sod_=None,norr,sod
    for part,st in((n_,20),(f_,150)):
        for g_ in getattr(part,"geoms",[part]):
            if g_.geom_type=="Polygon": landscape(g_,c,st)
# ---------- houses ----------
def parcels(poly,target):
    if poly.area<target: return [poly]
    r=list(poly.minimum_rotated_rectangle.exterior.coords); i=0 if math.dist(r[0],r[1])>=math.dist(r[1],r[2]) else 1
    a,b,c=r[i],r[i+1],r[(i+2)%4]; t=random.uniform(.42,.58)
    m=(a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t); v=(c[0]-b[0],c[1]-b[1])
    ln=LineString([(m[0]-v[0]*3,m[1]-v[1]*3),(m[0]+v[0]*3,m[1]+v[1]*3)])
    g=[q for q in split(poly,ln).geoms if q.geom_type=="Polygon"]
    return [poly] if len(g)<2 else sum((parcels(q,target) for q in g),[])
def quarter(region,target,hr,core=11,win=True,base=None):
    n=0
    for bl in getattr(region,"geoms",[region]):
        if bl.geom_type!="Polygon" or bl.area<40: continue
        inner=bl.buffer(-core); inner=inner if inner.area>70 else Polygon()
        hs=[]
        for p in parcels(bl,target):
            g=p.difference(inner)
            hs+=[q for q in getattr(g,"geoms",[g]) if q.geom_type=="Polygon" and q.area>28]
        un=unary_union([h.buffer(.05) for h in hs]) if hs else None
        for q in hs: house(q,random.uniform(*hr),un,win=win,base=base); n+=1
    return n
_x=[PG(P,(738,138),(795,134),(803,184),(724,184)).buffer(1),PG(A,(866,555),(905,555),(905,590),(866,590)),PG(P,(985,585),(1050,600),(1040,625),(975,606)).buffer(0)]
palzone=Polygon([PT(-200,-110),PT(425,-110),PT(425,310),PT(-95,310),PT(-200,60)])
marks=unary_union([palzone,PG(M2,(100,95),(300,35),(335,160),(150,215)),PG(M2,(175,230),(348,188),(358,306),(210,338)),PG(M2,(365,655),(442,582),(505,640),(430,705)),PG(M2,(510,125),(582,125),(582,195),(510,195)),
 PG(M2,(340,100),(486,95),(486,238),(345,240)),PG(M2,(594,44),(648,27),(674,94),(608,114)),PG(M2,(476,78),(566,48),(580,92),(490,121)),
 PG(W1,(745,475),(930,410),(940,500),(760,540)),riddH.buffer(3),Point(W1((360,90))).buffer(9)])
plots=[]
def pieces(p,depth=0):
    p=p.buffer(0)
    if p.geom_type!="Polygon": return sum((pieces(q,depth) for q in p.geoms),[])
    if p.area<16: return []
    mr=p.minimum_rotated_rectangle; rr=list(mr.exterior.coords); L1,L2=math.dist(rr[0],rr[1]),math.dist(rr[1],rr[2]); big=p.area>620 and depth<4
    if depth>6 or not(p.interiors or big or (p.area/mr.area<.68 and p.area>90)): return [p]
    c=Polygon(p.interiors[0]).centroid if p.interiors else mr.centroid
    k=rr[1] if L1>=L2 else rr[2]; o=rr[2] if L1>=L2 else rr[1+2]
    v=(o[0]-k[0],o[1]-k[1]); ln=LineString([(c.x-v[0]*4,c.y-v[1]*4),(c.x+v[0]*4,c.y+v[1]*4)])
    g=[q for q in split(p,ln).geoms] if not p.interiors else [q for q in getattr(p.difference(ln.buffer(.01)),"geoms",[p])]
    return [p] if len(g)<2 else sum((pieces(q,depth+1) for q in g),[])
ok=unary_union([isle.difference(east.buffer(12)),rid])
for q in json.load(open(OUT+"/plots.json")):
    p=Polygon(q["e"],[h for h in q["h"] if len(h)>2]).buffer(0)
    p=p.simplify(1.25).buffer(0)
    if not p.is_empty and LineString([W1((440,640)),W1((615,752))]).distance(p)<9: continue   # a modern boat
    if p.is_empty or p.intersection(ok).area<.8*p.area or p.intersection(marks).area>.4*p.area: continue
    p=p.difference(LANES)
    plots+=pieces(p)
UN=unary_union([p.buffer(.1) for p in plots]); built=UN
main=unary_union([LineString(s[3]).buffer(7) for s in streets if s[2]])
n1=0; hts=[]
for p in plots:
    w=rid.contains(p.centroid); a=p.area
    hh=random.uniform(6,9) if a<42 else random.uniform(11,15.5) if a<330 else random.uniform(12.5,16.5); hts.append(hh); house(p,hh,UN,detail=1+main.intersects(p)); n1+=1
n2=0
n3=quarter(hbuilt,330,(5,8.5),10); n4=quarter(nbuilt,520,(7,12),13,win=True); n5=quarter(sbuilt,420,(5,9),11,win=True)
# ---------- landmarks ----------
deg=math.radians
def disc(cx,cy,z,ang,rad):
    for r_,c_,o in((rad,GOLD,0),(rad*.82,hexc("e9dfc6"),.05)):
        face("quay",[(cx+math.cos(ang)*o-math.sin(ang)*r_*math.cos(t),cy+math.sin(ang)*o+math.cos(ang)*r_*math.cos(t),z+r_*math.sin(t)) for t in[2*math.pi*i/16 for i in range(16)]],c_)
    for l,t in((.7,1.2),(.5,2.7)): 
        n_=(-math.sin(ang),math.cos(ang)); a=(math.cos(t)*rad*l,math.sin(t)*rad*l); w_=.12; X,Y=cx+math.cos(ang)*.1,cy+math.sin(ang)*.1
        face("wood",[(X-n_[0]*w_,Y-n_[1]*w_,z),(X+n_[0]*w_,Y+n_[1]*w_,z),(X+n_[0]*(a[0]+w_),Y+n_[1]*(a[0]+w_),z+a[1]),(X+n_[0]*(a[0]-w_),Y+n_[1]*(a[0]-w_),z+a[1])],DARK)
def pilasters(p,q,z,h,step,w=1,out=.35,col=None):
    L=math.dist(p,q); n=max(2,round(L/step)); an=math.atan2(q[1]-p[1],q[0]-p[0])
    for i in range(n+1):
        t=min(max(i/n,w/2/L),1-w/2/L); x,y=p[0]+(q[0]-p[0])*t,p[1]+(q[1]-p[1])*t; bx(x,y,z,w,out*2,h,an,"quay",col or STONE); bx(x,y,z+h-.9,w*1.35,out*2.8,.9,an,"quay",col or STONE)
def pediment(p,q,z,h,d,mat="quay",col=None):
    L=math.dist(p,q); nx,ny=(q[1]-p[1])/L*d,-(q[0]-p[0])/L*d; m_=((p[0]+q[0])/2,(p[1]+q[1])/2); f=lambda a,k,zz:(a[0]+nx*k,a[1]+ny*k,zz)
    face(mat,[f(p,1,z),f(q,1,z),f(m_,1,z+h)],col or STONE)
    face("roof",[f(p,1.1,z),f(m_,1.1,z+h),f(m_,-9,z+h),f(p,-9,z)],COP); face("roof",[f(q,1.1,z),f(q,-9,z),f(m_,-9,z+h),f(m_,1.1,z+h)],COP)
def urn(x,y,z,k=1): lathe(x,y,[(.45*k,z),(.3*k,z+.4*k),(.75*k,z+1.1*k),(.8*k,z+1.5*k),(.45*k,z+1.9*k),(.6*k,z+2.1*k),(0,z+2.5*k)],8,"quay",STONE)
def figure(x,y,z,k=1): lathe(x,y,[(.5*k,z),(.36*k,z+1*k),(.52*k,z+1.7*k),(.18*k,z+2.2*k),(.27*k,z+2.6*k),(0,z+2.95*k)],6,"quay",STONE)
def arch(p,q,t,w,z,h,out,mat,col):
    L=math.dist(p,q); ux,uy=(q[0]-p[0])/L,(q[1]-p[1])/L; pts=[(-w/2,z),(w/2,z)]+[(w/2*math.cos(a),z+h-w/2+w/2*math.sin(a)) for a in[math.pi*i/8 for i in range(9)]]
    face(mat,[(p[0]+ux*(t+s)+uy*out,p[1]+uy*(t+s)-ux*out,zz) for s,zz in pts],col if mat!="window" else [(.3,.5+s/w,(zz-z)/h) for s,zz in pts])
def southportal(z):   # the triumphal south front, after Heland's drawing
    ang=math.atan2(117,190); a,c=PT(66,299),PT(154,299); L=math.dist(a,c); g=z+.8; LT=hexc("ddceab")
    X,Y=PT(110,303); bx(X,Y,g-2,L,3.4,3.6,ang,"quay",LT); bx(X,Y,g+14.6,L+.6,3.8,1.5,ang,"quay",LT); bx(X,Y,g+16.1,L-1,2.6,2.6,ang,"quay",LT); bx(X,Y,g+18.7,L,3.2,.5,ang,"quay",LT)
    for u in(69,77,95,103,117,125,143,151):
        x,y=PT(u,305); lathe(x,y,[(.95,g+1.6),(.95,g+2.1),(.72,g+2.3),(.66,g+9),(.6,g+13.2),(.95,g+13.9),(1,g+14.6)],10,"quay",LT)
    for u in(73,99,121,147): figure(*PT(u,304),g+19.2,1.05)
    for t in(.18,.5,.82):
        arch(a,c,L*t,4.2,g-.2,7.6,.35,"quay",LT); arch(a,c,L*t,3,g-.2,6.6,.45,"wood",hexc("2c2621")); arch(a,c,L*t,3,g+8.4,5.4,.4,"window",None)
def palace():
    ang=math.atan2(117,190); z=sbprofile(0)-1.1; K_=.3497
    def wing(u0,u1,v0,v1,h,order=0):
        X,Y=PT((u0+u1)/2,(v0+v1)/2); w,d=(u1-u0)*K_,(v1-v0)*K_
        # the wings stand on a stone basement that reaches the ground on the low sides, towards Lejonbacken and Skeppsbron
        bx(X,Y,-1,w+.7,d+.7,z-3,ang,"wall",STONE,win=(6.2,3.9,6.5)); bx(X,Y,z-4,w+1.1,d+1.1,.5,ang,"quay",STONE)
        bx(X,Y,z-4.5,w,d,h+4.5,ang,"wall",PAL,win=(6.2,3.9,6)); bx(X,Y,z+6.1,w+.5,d+.5,.5,ang,"quay",STONE); bx(X,Y,z+h,w+1.6,d+1.6,.9,ang,"quay",STONE)
        bx(X,Y,z+h+.9,w-3,d-3,1.6,ang,"roof",hexc("5d6b62"),top=.86)
        for a,c in(((u0,v1),(u1,v1)),((u1,v1),(u1,v0)),((u1,v0),(u0,v0)),((u0,v0),(u0,v1))):   # balustrade
            a_,c_=PT(*a),PT(*c); L=math.dist(a_,c_); n=int(L/2.2); an=math.atan2(c_[1]-a_[1],c_[0]-a_[0])
            for i in range(n+1): t=i/n; bx(a_[0]+(c_[0]-a_[0])*t,a_[1]+(c_[1]-a_[1])*t,z+h+.9,.45,.45,1.1,an,"quay",STONE)
            bx((a_[0]+c_[0])/2,(a_[1]+c_[1])/2,z+h+2,L,.6,.28,an,"quay",STONE)
    wing(-54,274,-52,0,23); wing(-54,274,252,299,23); wing(-54,0,0,252,23); wing(223,274,0,252,23)
    wing(274,412,-52,7,14); wing(274,416,253,299,14); wing(-192,-54,-52,2,14); wing(-87,-54,236,299,9)
    def portal(a,c,w=4.4):   # tall gateway with columns
        a_,c_=PT(*a),PT(*c); L=math.dist(a_,c_); panel(a_,c_,L/2,w+3,z-3,12,.5,"quay",STONE); panel(a_,c_,L/2,w,z-3,9.6,.6,"wood",hexc("2c2621"))
    southportal(z); pilasters(PT(274.6,190),PT(274.6,70),z+7,15,5,1.1,.45)
    pilasters(PT(-54.6,70),PT(-54.6,180),z+7,15,4.8,1.1,.45); portal((-54,70),(-54,180)); portal((150,-52),(70,-52))
    for u0,u1 in((110,-190),(110,410)):   # Lejonbacken, the double ramp on the north side
        s=1 if u1>u0 else -1; a,b_,c,d=PT(u0,-53),PT(u1,-53),PT(u1,-72),PT(u0,-72); h0,h1=z-.5,2.4
        face("ground",[(*a,h0),(*b_,h1),(*c,h1),(*d,h0)],hexc("a79a80")); face("quay",[(*d,0),(*c,0),(*c,h1+1),(*d,h0+1)],STONE)
    g=[PT(275,8),PT(420,8),PT(420,252),PT(275,252)]; face("ground",[(*p,z+.3) for p in g],hexc("7d9156")); 
    for p,q in((g[1],g[2]),(g[0],g[1]),(g[2],g[3])): face("quay",[(*p,0),(*q,0),(*q,z+1.2),(*p,z+1.2)],STONE)
    for u in(296,320,376,400):
        for v in range(30,245,24): tree(*PT(u,v),z,.55)
    lathe(*PT(348,130),[(5,z+.3),(5,z+1),(4.5,z+1),(4.5,z+.7),(0,z+.7)],14,"quay",STONE); lathe(*PT(348,130),[(.8,z+.6),(.4,z+2.4),(1.5,z+2.6),(0,z+3)],10,"quay",STONE)
    c=N2((225,628))
    for a0,a1 in((113,202),(-132,-62)):   # curved guard wings
        n=8; th=[deg(a0+(a1-a0)*i/n) for i in range(n+1)]
        for s,t in zip(th,th[1:]):
            q=[(c[0]+r_*math.cos(k),c[1]+r_*math.sin(k)) for r_,k in((32,s),(42,s),(42,t),(32,t))]
            for i,j in((0,1),(1,2),(2,3),(3,0)):
                a,b_=q[i],q[j]
                if i in(1,3): 
                    p1,p2=(b_,a) if i==1 and False else (a,b_); face("wall",[(*p1,0),(*p2,0),(*p2,z+7),(*p1,z+7)],PAL); cc=((a[0]+b_[0])/2-c[0],(a[1]+b_[1])/2-c[1]); out=(b_[1]-a[1])*cc[0]-(b_[0]-a[0])*cc[1]>0
                    e1,e2=(a,b_) if out==(i==1) else (b_,a); windows(e1,e2,z-1,z+7,3.4,2.8,1.2); strip(e1,e2,z+6.6,.6,.35,"quay",STONE)
                elif (s==th[0] and i==0) or (t==th[-1] and i==2): face("wall",[(*a,0),(*b_,0),(*b_,z+7),(*a,z+7)],PAL)
            m1,m2=[((q[i][0]+q[j][0])/2,(q[i][1]+q[j][1])/2) for i,j in((0,1),(2,3))]
            face("roof",[(*q[1],z+7.1),(*q[2],z+7.1),(*m2,z+9.6),(*m1,z+9.6)],hexc("5d6b62")); face("roof",[(*q[3],z+7.1),(*q[0],z+7.1),(*m1,z+9.6),(*m2,z+9.6)],hexc("5d6b62"))
def tree(x,y,z,k=1):
    lathe(x,y,[(.25,z),(.2,z+3*k)],5,"wood",WOOD); lathe(x,y,[(0,z+2.2*k),(2.4*k,z+4*k),(2.2*k,z+6*k),(0,z+8.4*k)],7,"leaf",jit(hexc("5f7a3a"),.15),random.random())
def buttress(p,q,z,h,step,col):
    L=math.dist(p,q); n=max(1,round(L/step)); an=math.atan2(q[1]-p[1],q[0]-p[0])
    for i in range(n+1): bx(p[0]+(q[0]-p[0])*i/n,p[1]+(q[1]-p[1])*i/n,z-4,1.1,2.2,h+3,an,"wall",col,top=.8)
def eastfront(T,ang,z):   # the baroque front towards Slottsbacken
    Y=hexc("e2b877"); LT=hexc("efe0bb"); cx,cy=T(36,0)
    bx(cx,cy,z-2,2.6,33,18,ang,"wall",Y); bx(cx,cy,z+15.4,3.4,34,1,ang,"quay",LT)
    x,y=T(37.6,0); bx(x,y,z-2,2.6,13,20.2,ang,"wall",Y); bx(x,y,z+17.6,3.6,14,1,ang,"quay",LT)
    p,q=T(38.9,-6.5),T(38.9,6.5); pilasters(p,q,z,17.6,4.3,1.1,.4,LT)
    arch(p,q,6.5,3.6,z-.4,6.2,.12,"quay",LT); arch(p,q,6.5,2.5,z-.4,5.4,.2,"wood",hexc("3a2a20"))
    X,Y_=T(39.02,0); 
    for r_,c_,o in((2.5,LT,0),(1.9,hexc("26313a"),.08)): face("quay" if o==0 else "wood",[(X+math.cos(ang)*o-math.sin(ang)*r_*math.cos(t),Y_+math.sin(ang)*o+math.cos(ang)*r_*math.cos(t),z+11.6+r_*math.sin(t)) for t in[2*math.pi*i/20 for i in range(20)]],c_)
    for s in(-1,1):
        P_,Q_=(T(37.3,-16.5),T(37.3,-6.5)) if s<0 else (T(37.3,6.5),T(37.3,16.5)); pilasters(P_,Q_,z,15.4,4.8,1.1,.4,LT); arch(P_,Q_,5,3,z+3.6,8.4,.15,"quay",LT); arch(P_,Q_,5,2.2,z+4,7.6,.22,"window",None)
        urn(*T(36,s*15.6),z+16.4,1.1); urn(*T(37.6,s*6.2),z+18.6,1.1)
        a,b_=T(37.4,s*5),T(37.4,s*11.5); face("quay",[(*a,z+16.4),(*b_,z+16.4),((a[0]*.72+b_[0]*.28),(a[1]*.72+b_[1]*.28),z+19.2),(*a,z+22.4)],LT)      # volutes
        a,b_=T(38,s*16.5),T(38,s*29); m_=((a[0]+b_[0])/2,(a[1]+b_[1])/2); bx(*m_,z-2,.9,12.5,7.6,ang,"wall",Y); bx(*m_,z+5.6,1.4,13,.5,ang,"quay",LT); urn(*T(38,s*28),z+6.1,.9)
    x,y=T(37.4,0); bx(x,y,z+18.6,2.2,9.6,5,ang,"wall",Y); bx(x,y,z+23.6,3,10.6,.7,ang,"quay",LT); p,q=T(38.5,-4.8),T(38.5,4.8); arch(p,q,4.8,2.4,z+19.3,3.6,.1,"window",None); pediment(p,q,z+24.3,2.6,.5,"quay",LT)
def storkyrkan():
    ang=deg(18.4); c0=M2((222,128)); T=fr(c0,ang); cx,cy=T(5.5,0); z=hill(cx,cy); Y=hexc("d8a35c"); LT=hexc("ead9b0")
    r=Polygon([T(x,y) for x,y in((-24,-16),(35,-16),(35,16),(-24,16))])
    house(r,14.5,None,wall=Y,roof=hexc("7d3b2b"),base=z,rise=10,win=False,chim=False)
    o=ori(r)
    for p,q in zip(o,o[1:]+o[:1]):
        tall(p,q,z+3.5,8.5,7); strip(p,q,z+13.9,.7,.5,"wall",LT)
        if math.dist(p,q)>40: pilasters(p,q,z,14,7,1.2,.4,LT)
    x,y=T(-30,0); bx(x,y,z-2,13,13,32,ang,"wall",Y); bx(x,y,z+30,14.4,14.4,1,ang,"quay",LT); bx(x,y,z+31,10.6,10.6,11,ang,"wall",Y); bx(x,y,z+42,12,12,.9,ang,"quay",LT)
    for sx in(-1,1):
        for sy in(-1,1):
            X,Y_=T(-30+sx*6.2,sy*6.2); bx(X,Y_,z-1,1.7,1.7,31,ang,"quay",LT); lathe(X,Y_,[(.7,z+31),(.9,z+32),(.3,z+33.4),(0,z+34.4)],8,"quay",LT)
    for k in range(4):
        a=ang+k*math.pi/2; s=lambda d:(x+math.cos(a)*d,y+math.sin(a)*d); disc(*s(6.62),z+26.4,a,2.1)
        n_=(-math.sin(a),math.cos(a)); f=s(5.4); p,q=(f[0]-n_[0]*5,f[1]-n_[1]*5),(f[0]+n_[0]*5,f[1]+n_[1]*5); panel(p,q,5,3,z+32.6,6.6,.08,"wood",DARK); panel(p,q,5,3.8,z+32.2,7.6,.04,"quay",LT)
        f=s(6.5); p,q=(f[0]-n_[0]*6,f[1]-n_[1]*6),(f[0]+n_[0]*6,f[1]+n_[1]*6)
        for zz in(8,15): panel(p,q,6,2.6,z+zz,4.4,.1,"quay",LT); tall((f[0]-n_[0]*1.6,f[1]-n_[1]*1.6),(f[0]+n_[0]*1.6,f[1]+n_[1]*1.6),z+zz+.4,3.6,9)
    lathe(x,y,[(7.2,z+42.9),(6.8,z+45),(4.6,z+48.4),(2.9,z+50.4),(2.6,z+51),(2.6,z+55.4),(3.3,z+56),(2.5,z+58.6),(.9,z+60.6),(.35,z+61.6),(.3,z+64)],8,"roof",COP,ang+math.pi/8)
    for i in range(8): a=ang+math.pi/4*i; panel((x+math.cos(a)*2.45-math.sin(a)*-1,y+math.sin(a)*2.45+math.cos(a)*-1),(x+math.cos(a)*2.45-math.sin(a),y+math.sin(a)*2.45+math.cos(a)),1,.9,z+51.6,3,.06,"wood",DARK)
    lathe(x,y,[(0,z+64),(.8,z+64.7),(0,z+65.4)],8,"quay",GOLD); lathe(x,y,[(.12,z+65),(.08,z+67.5),(0,z+67.6)],4,"quay",GOLD)
    eastfront(T,ang,z)
    for p in((200,205),(225,200),(250,192),(280,182),(300,176)): tree(*M2(p),hill(*M2(p)),.7)
def tall(p,q,z,h,sp):
    L=math.dist(p,q); n=max(1,int(L/sp)); ux,uy=(q[0]-p[0])/L,(q[1]-p[1])/L; nx,ny=uy,-ux
    for i in range(n):
        t=L*(i+.5)/n; r=random.random()*.5; c=lambda s,zz:(p[0]+ux*(t+s)+nx*.08,p[1]+uy*(t+s)+ny*.08,zz)
        face("window",[c(-1.1,z),c(1.1,z),c(1.1,z+h*.8),c(0,z+h),c(-1.1,z+h*.8)],[(r,0,0),(r,1,0),(r,1,.8),(r,.5,1),(r,0,.8)])
def tyska():
    ang=deg(42); T=fr(M2((436,648)),ang); cx,cy=T(0,0); z=hill(cx,cy); ST=hexc("b9a98a")
    r=Polygon([T(x,y) for x,y in((-12,-12),(15,-12),(17,0),(15,12),(-12,12))]); house(r,13,None,wall=BRICK,roof=hexc("5f7f70"),base=z,rise=10,win=False,chim=False)
    o=ori(r)
    for p,q in zip(o,o[1:]+o[:1]): tall(p,q,z+3,8,6); buttress(p,q,z,11,6.5,jit(BRICK,.03)); strip(p,q,z+12.4,.6,.4,"quay",ST)
    x,y=T(-16.5,0); bx(x,y,z-2,9.5,9.5,34,ang,"wall",BRICK); bx(x,y,z+32,10.6,10.6,1,ang,"quay",ST); bx(x,y,z+19,10,10,.5,ang,"quay",ST)
    for k in range(4):
        a=ang+k*math.pi/2; n_=(-math.sin(a),math.cos(a)); f=(x+math.cos(a)*4.75,y+math.sin(a)*4.75); p,q=(f[0]-n_[0]*4,f[1]-n_[1]*4),(f[0]+n_[0]*4,f[1]+n_[1]*4)
        disc(f[0]+math.cos(a)*.1,f[1]+math.sin(a)*.1,z+29,a,1.6)
        for t in(2.6,5.4): panel(p,q,t,1.5,z+21,5,.08,"wood",DARK)
        lathe(x+math.cos(a+.785)*6,y+math.sin(a+.785)*6,[(.8,z+33),(.8,z+35.4),(0,z+39)],6,"roof",COP)
    lathe(x,y,[(6.6,z+33),(4.6,z+37),(3.4,z+39),(3.2,z+44),(3.9,z+44.5),(2.6,z+48),(1.3,z+55),(.5,z+66),(.12,z+73),(0,z+73)],8,"roof",COP,ang+math.pi/8)
    lathe(x,y,[(0,z+72.6),(.7,z+73.3),(0,z+74)],8,"quay",GOLD); lathe(x,y,[(.1,z+74),(0,z+76.5)],4,"quay",GOLD)
    for p in((385,700),(400,725),(425,745),(455,735),(485,705),(505,680),(440,785),(465,815),(490,845)): tree(*M2(p),hill(*M2(p)),.85)
def riddarholm():
    ang=deg(14); T=fr(W1((842,473)),ang); z=hill(*T(-6,0))+.3; ST=hexc("b9a98a")
    r=Polygon([T(x,y) for x,y in((-24,-10.5),(24,-10.5),(30,-4),(30,4),(24,10.5),(-24,10.5))]); house(r,15,None,wall=BRICK,roof=hexc("47403c"),base=z,rise=9.5,win=False,chim=False)
    o=ori(r)
    for p,q in zip(o,o[1:]+o[:1]): tall(p,q,z+3,10,6); buttress(p,q,z,13,7,jit(BRICK,.03))
    for sx,sy,w in((-8,-15.5,10),(9,-16,12),(12,15.5,12),(-6,14.5,9)):   # royal burial chapels
        X,Y=T(sx,sy); bx(X,Y,z-4,w,w,15,ang,"wall",hexc("c9a583")); bx(X,Y,z+11,w+1,w+1,.7,ang,"quay",ST); lathe(X,Y,[(w*.66,z+11.7),(w*.6,z+14.4),(w*.32,z+17.4),(1,z+18.4),(.9,z+20),(.2,z+21),(0,z+23)],8,"roof",COP,ang+math.pi/8)
        for k in range(4): a=ang+k*math.pi/2; n_=(-math.sin(a),math.cos(a)); f=(X+math.cos(a)*w/2,Y+math.sin(a)*w/2); tall((f[0]-n_[0]*2,f[1]-n_[1]*2),(f[0]+n_[0]*2,f[1]+n_[1]*2),z+3,6,9)
    x,y=T(-29,0); bx(x,y,z-4,11,11,40,ang,"wall",BRICK); bx(x,y,z+35.4,12,12,.8,ang,"quay",ST); lathe(x,y,[(7.4,z+36),(5,z+42),(3.2,z+52),(1.4,z+66),(.15,z+80),(0,z+80)],8,"roof",hexc("5b7467"),ang+math.pi/8)
    lathe(x,y,[(0,z+79.6),(.7,z+80.4),(0,z+81.2)],8,"quay",GOLD)
    for k in range(4):
        a=ang+k*math.pi/2; n_=(-math.sin(a),math.cos(a)); f=(x+math.cos(a)*5.5,y+math.sin(a)*5.5); p,q=(f[0]-n_[0]*5,f[1]-n_[1]*5),(f[0]+n_[0]*5,f[1]+n_[1]*5)
        for t in(3.4,6.6): panel(p,q,t,1.7,z+25,6.5,.08,"wood",DARK); panel(p,q,t,1.5,z+13,5,.08,"wood",DARK)
        X,Y=x+math.cos(a+.785)*6.6,y+math.sin(a+.785)*6.6; lathe(X,Y,[(1.1,z+36),(1.1,z+38),(0,z+45)],6,"roof",hexc("5b7467"))
def riddarhuset():
    ang=deg(40.4); T=fr((-289,103.6),ang); z=2.4; bc=hexc("b5604a"); L,W=54,19; x,y=T(0,0)
    for g in(((660,262),(738,220),(850,297),(722,392)),((768,460),(900,357),(940,408),(812,515))): face("ground",[(*R1(p),2.35) for p in g[::-1]],hexc("7d9156"))
    bx(x,y,z-1,L,W,17,ang,"wall",bc,win=(6.8,3.9,3)); bx(x,y,z-.6,L+.5,W+.5,2,ang,"quay",STONE); bx(x,y,z+16,L+1.6,W+1.6,1.1,ang,"quay",STONE)
    cs=[T(sx*L/2,sy*W/2) for sx,sy in((-1,-1),(1,-1),(1,1),(-1,1))]
    for i in range(4): pilasters(cs[i],cs[(i+1)%4],z+1.4,14.6,4.5,1.05,.4)
    def roofpart(l0,w0,l1,w1,z0,z1,mat="roof",col=COP):
        a=[T(sx*l0/2,sy*w0/2) for sx,sy in((-1,-1),(1,-1),(1,1),(-1,1))]; c=[T(sx*l1/2,sy*w1/2) for sx,sy in((-1,-1),(1,-1),(1,1),(-1,1))]
        for i in range(4): j=(i+1)%4; face(mat,[(*a[i],z0),(*a[j],z0),(*c[j],z1),(*c[i],z1)],col)
        return c
    roofpart(L+.8,W+.8,L-3,W-3,z+17.1,z+20.6); roofpart(L-3,W-3,L-9,W-8,z+20.6,z+23)            # the curved, two-stage saetteri roof
    c=roofpart(L-9.4,W-8.4,L-9.4,W-8.4,z+23,z+24.9,"wall",hexc("e3d2ae"))
    for i in range(4): windows(c[i],c[(i+1)%4],z+23,z+26.4,9,3,.15)
    roofpart(L-7.8,W-6.8,L-13,W-10.6,z+24.9,z+28); k=roofpart(L-13,W-10.6,L-24,.4,z+28,z+31)
    for sy in(-1,1):
        p,q=(T(-6.8*-sy,sy*W/2),T(6.8*-sy,sy*W/2)) if sy>0 else (T(-6.8,-W/2),T(6.8,-W/2)); pediment(p,q,z+17.1,4.6,.7)
        for t,h in((0,21.9),(-6.4,17.4),(6.4,17.4)): X,Y=T(t,sy*(W/2+.4)); lathe(X,Y,[(.5,z+h),(.35,z+h+1),(.5,z+h+1.7),(.18,z+h+2.2),(.26,z+h+2.6),(0,z+h+2.9)],6,"quay",STONE)
        P0,P1=(T(L/2,W/2),T(-L/2,W/2)) if sy>0 else (T(-L/2,-W/2),T(L/2,-W/2)); panel(P0,P1,L/2,4.4,z-.4,6.6,.55,"quay",STONE); panel(P0,P1,L/2,2.6,z-.3,5,.65,"wood",hexc("3a2a20")); 
        X,Y=T(0,sy*(W/2+1.6)); bx(X,Y,z-1,7,3,1.4,ang,"quay",STONE)
    for sx in(-1,1): X,Y=T(sx*13,0); bx(X,Y,z+28,3.4,1.8,5.6,ang,"wall",hexc("a86a50")); bx(X,Y,z+33.6,3.9,2.3,.4,ang,"quay",STONE); smoke.append((X,Y,z+34.5))
    for p in((700,268),(730,250),(760,262),(790,280),(815,300),(690,300),(705,330),(720,358),(800,470),(830,478),(860,455),(890,430),(915,408),(800,450),(840,420),(870,395)): tree(*R1(p),2.3,.6)
    for a,b_ in(((812,517),(874,466)),((888,454),(942,409))): p,q=R1(a),R1(b_); LL=math.dist(p,q); bx((p[0]+q[0])/2,(p[1]+q[1])/2,1.6,LL,.5,1.8,math.atan2(q[1]-p[1],q[0]-p[0]),"quay",STONE)
    for p in((874,466),(888,454)): X,Y=R1(p); bx(X,Y,1.6,1.3,1.3,4,ang,"quay",STONE); lathe(X,Y,[(0,5.6),(.6,6.2),(0,6.8)],8,"quay",STONE)
def borshuset():
    ang=deg(14); T=fr(M2((271,268)),ang); x,y=T(0,0); z=hill(x,y); L,W=47,30; LT=hexc("e8dabb")
    bx(x,y,z-2,L,W,16,ang,"wall",hexc("d9b98c"),win=(4.4,3.4,3)); bx(x,y,z+4.4,L+.6,W+.6,.4,ang,"quay",LT); bx(x,y,z+14,L+1.4,W+1.4,.9,ang,"quay",LT); bx(x,y,z+14.9,L,W,4.5,ang,"roof",hexc("4d4a47"),top=.84); bx(x,y,z+19.4,L*.84,W*.84,2.6,ang,"roof",hexc("55514e"),top=.3)
    a,b_=T(-9,-W/2),T(9,-W/2); pilasters(a,b_,z+4.8,9.2,4.5,1,.45,LT); pediment(a,b_,z+14.9,3.6,.8,"quay",LT); disc(*T(0,-W/2-1),z+16.3,ang-math.pi/2,1)
    for t in(-5.6,0,5.6): panel(T(-L/2,-W/2),T(L/2,-W/2),L/2+t,2.6,z-1,4.6,.1,"wood",hexc("3a2a20"))
    for sx in(-1,1): X,Y=T(sx*15,2); bx(X,Y,z+17,2.6,1.4,5.5,ang,"wall",hexc("9c6a50")); smoke.append((X,Y,z+23))
    lathe(x,y,[(3.6,z+20),(3.4,z+25.4),(4.1,z+25.8),(3.3,z+28.4),(1.1,z+30.8),(.3,z+31.8),(0,z+35)],8,"roof",COP); lathe(x,y,[(0,z+34.6),(.5,z+35.1),(0,z+35.6)],8,"quay",GOLD)
    for i in range(8): a=math.pi/4*(i+.5); c=(x+math.cos(a)*3.22,y+math.sin(a)*3.22); n_=(-math.sin(a),math.cos(a)); panel((c[0]-n_[0],c[1]-n_[1]),(c[0]+n_[0],c[1]+n_[1]),1,1.2,z+21.6,3,.12,"window",[(.2,0,0),(.2,1,0),(.2,1,1),(.2,0,1)])
def wrangel():
    WH=hexc("e0d3b8")
    for p in((510,287),(543,408)): x,y=W1(p); g=hill(x,y)-2; lathe(x,y,[(6.8,0),(6.8,19+g),(7.3,19.2+g),(7.3,20+g)],16,"wall",WH); lathe(x,y,[(7.6,20+g),(6.1,24+g),(2.4,26.4+g),(1.9,29+g),(2.3,29.4+g),(.3,33+g),(0,36+g)],16,"roof",COP)
    x,y=W1((360,90)); lathe(x,y,[(7,0),(6.8,14),(7.3,14.4),(7.3,15.4)],18,"wall",hexc("e6ddc8")); lathe(x,y,[(7.6,15.4),(2.4,18),(2,20.4),(0,23)],18,"roof",hexc("55514e"))   # Birger Jarls torn
def crane(t):
    p,q=east.interpolate(t,normalized=True),isle.centroid; L=math.dist((p.x,p.y),(q.x,q.y)); ux,uy=(q.x-p.x)/L,(q.y-p.y)/L; x,y=p.x+ux*7,p.y+uy*7; a=math.atan2(-uy,-ux)
    bx(x,y,2,4.4,4.4,4.6,a,"wood",hexc("8a5f3c")); bx(x,y,6.6,5,5,3.2,a,"roof",ROOF[3],top=.1); bx(x,y,6,.8,.8,8,a,"wood",WOOD)
    for i in range(6): k=i/6; bx(x-ux*(k*10+.8),y-uy*(k*10+.8),9.5+k*5,1.9,.5,1.1,a,"wood",WOOD)
    bx(x-ux*10,y-uy*10,5,.08,.08,9.6,a,"wood",DARK); bx(x-ux*10,y-uy*10,3.8,1.3,1.3,1.3,a,"wood",hexc("9b7b52"))
crane(.40);crane(.66)
exec(open(os.path.join(OUT,'slottsbacken.py')).read())
palace();storkyrkan();tyska();riddarholm();riddarhuset();borshuset();wrangel()
x,y=M2((546,160)); house(affinity.translate(sbox(-10,-9.5,10,9.5),x,y),9,None,wall=hexc("d9a860"),roof=hexc("8a3d2c"),base=hill(x,y))
x,y=stortorget.centroid.x,stortorget.centroid.y; zz=hill(x,y); lathe(x,y,[(1.9,zz),(1.9,zz+1),(.9,zz+1.1),(.8,zz+3.4),(1.1,zz+3.6),(0,zz+5)],8,"quay",STONE)   # the well
# market stalls, quay goods
CL=[hexc(h) for h in"b9ad93 a8553f 7c8a91 c9b98a".split()]
for sq,n in((stortorget,9),(squares[1],6),(squares[3],8),(squares[4],8)):
    x0,y0,x1,y1=sq.bounds
    for _ in range(n*3):
        x,y=random.uniform(x0,x1),random.uniform(y0,y1)
        if n and sq.buffer(-5).contains(Point(x,y)) and Point(x,y).distance(stortorget.centroid)>6:
            n-=1; a=random.random()*3; z=hill(x,y); bx(x,y,z,2.6,1.5,1,a,"wood",WOOD); bx(x,y,z+2.1,3.2,2.2,.8,a,"cloth",jit(random.choice(CL)),top=.12)
for i in range(330):
    p=east.interpolate(random.uniform(.12,.97),normalized=True); q=isle.centroid; L=math.dist((p.x,p.y),(q.x,q.y)); d=random.uniform(3,9)
    x,y=p.x+(q.x-p.x)/L*d,p.y+(q.y-p.y)/L*d
    if random.random()<.5: lathe(x,y,[(.42,2),(.52,2.55),(.42,3.1),(0,3.1)],7,"wood",jit(WOOD,.2))
    else: bx(x,y,2,random.uniform(.9,2),1.1,random.uniform(.7,1.5),random.random()*3,"wood",jit(hexc("8a6a45"),.2))
# bridges
def bridge(a,b,w,z0,z1,mat="wood",col=WOOD,piers=5):
    L=math.dist(a,b); ang=math.atan2(b[1]-a[1],b[0]-a[0]); ca,sa=math.cos(ang),math.sin(ang); k=12
    T=lambda t,s:(a[0]+(b[0]-a[0])*t-sa*s,a[1]+(b[1]-a[1])*t+ca*s); Z=lambda t:z0+(z1-z0)*t+1.1*math.sin(math.pi*t)
    for i in range(k):
        t,u=i/k,(i+1)/k
        face(mat,[(*T(t,-w/2),Z(t)),(*T(u,-w/2),Z(u)),(*T(u,w/2),Z(u)),(*T(t,w/2),Z(t))],jit(col))
        for s in(-w/2,w/2):
            face(mat,[(*T(t,s),Z(t)-.7),(*T(u,s),Z(u)-.7),(*T(u,s),Z(u)+1),(*T(t,s),Z(t)+1)],jit(col))
    for i in range(1,piers+1):
        t=i/(piers+1); x,y=T(t,0); bx(x,y,-3,1.6,w,Z(t)+2.6,ang,mat,jit(col,.1))
bridge(A((640,45)),A((672,112)),11,2,2.1,piers=4); bridge(A((730,232)),A((768,285)),11,2.1,2.2,piers=3); bridge(A((545,340)),A((575,378)),8,2,2,piers=2); bridge(A((425,120)),A((488,218)),7,2,2,piers=6)
bridge(A((400,620)),A((288,670)),9,hill(*A((400,620)))+.1,hill(*A((288,670)))+.1,piers=5)
bridge(P((1030,705)),P((985,862)),16,2,3,"quay",hexc("9a917d"),4); bridge(P((940,680)),P((890,835)),8,2,3,piers=6)
lx,ly=P((1010,780)); house(affinity.translate(affinity.rotate(sbox(-5,-9,5,9),15,origin=(0,0)),lx+16,ly),6,None,wall=hexc("a8543c"),base=2)   # lock-keeper
# ---------- ships ----------
def shipmesh(name,L,sails):
    global M; keep=M; M={}
    w=L*.13; sec=[]
    for i in range(11):
        t=i/10; k=math.sin(math.pi*min(1,.12+t*.95))**.55 if t<1 else .04; k*=1 if t<.8 else (1-t)/.2*.9+.1
        z=.9+L*.075+L*.05*(2*t-1)**2; sec.append(((t-.5)*L,w*k,z))
    for a,b in zip(sec,sec[1:]):
        for s in(1,-1):
            f=lambda p,k,z:(p[0]*(1 if z>0 else .93),s*p[1]*k,z)
            face("wood",[f(a,.7,-1),f(b,.7,-1),f(b,1,b[2]*.55),f(a,1,a[2]*.55)],hexc("3d2f26")); face("wood",[f(a,1,a[2]*.55),f(b,1,b[2]*.55),f(b,.95,b[2]),f(a,.95,a[2])],hexc("b98a4a"))
        face("wood",[(a[0],-a[1]*.95,a[2]-.7),(b[0],-b[1]*.95,b[2]-.7),(b[0],b[1]*.95,b[2]-.7),(a[0],a[1]*.95,a[2]-.7)],hexc("9b7b52"))
    a=sec[0]; face("wood",[(a[0],-a[1],0),(a[0],a[1],0),(a[0],a[1],a[2]),(a[0],-a[1],a[2])],hexc("7a5a36"))
    def spar(p,q,r):
        d=[q[i]-p[i] for i in range(3)]; up=(0,0,1) if abs(d[2])<max(abs(d[0]),abs(d[1])) else (1,0,0)
        c=lambda a,b:(a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]); n=lambda v:[x/(math.hypot(*v) or 1) for x in v]
        e=n(c(d,up)); f=n(c(d,e)); rg=lambda o,k:[tuple(o[i]+(e[i]*math.cos(t)+f[i]*math.sin(t))*r*k for i in range(3)) for t in(0,2.09,4.19)]
        A_,B_=rg(p,1),rg(q,.6)
        for i in range(3): j=(i+1)%3; face("wood",[A_[i],A_[j],B_[j],B_[i]],WOOD)
    masts=((-.27,.72),(0.02,1),(.29,.88)) if L>22 else ((.05,1),)
    H=L*.95
    for mx,mh in masts:
        x=mx*L; h=H*mh; spar((x,0,0),(x,0,h),L*.011)
        for k,yw in((.42,.5),(.66,.4),(.86,.27)):
            z=h*k; W=L*yw/2*mh; spar((x,-W,z),(x,W,z),L*.006)
            if sails:
                zl=h*{.42:.17,.66:.44,.86:.68}[k]; W2=W*1.12; cr=hexc("e2d6bb")
                for a,b in((0,.5),(.5,1)):
                    bl=lambda t:.07*L*math.sin(math.pi*t)*.6
                    face("cloth",[(x+bl(a),-(W+(W2-W)*a),z+(zl-z)*a),(x+bl(a),(W+(W2-W)*a),z+(zl-z)*a),(x+bl(b),(W+(W2-W)*b),z+(zl-z)*b),(x+bl(b),-(W+(W2-W)*b),z+(zl-z)*b)],jit(cr,.03))
            else: spar((x,-W*.9,z-.35),(x,W*.9,z-.35),L*.012); 
    spar((L*.46,0,L*.11),(L*.72,0,L*.25),L*.009)
    x=masts[0][0]*L; hh=L*.16
    zf=sec[0][2]+1; X=sec[0][0]
    face("cloth",[(X,0,zf),(X,0,zf+L*.09),(X-L*.13,.3,zf+L*.09),(X-L*.13,.3,zf)],hexc("2d5d8c")); face("cloth",[(X,.05,zf+L*.036),(X,.05,zf+L*.054),(X-L*.13,.35,zf+L*.054),(X-L*.13,.35,zf+L*.036)],hexc("e8bf3a")); face("cloth",[(X,-.05,zf+L*.036),(X,-.05,zf+L*.054),(X-L*.13,.25,zf+L*.054),(X-L*.13,.25,zf+L*.036)],hexc("e8bf3a"))
    spar((X,0,zf-1),(X,0,zf+L*.1),.12)
    o=make(name,M); M=keep; return o
# ---------- write to Blender ----------
bpy.ops.wm.read_factory_settings(use_empty=True)
mats={}
def mat(n):
    if n in mats: return mats[n]
    m=bpy.data.materials.new(n); m.use_nodes=True; nt=m.node_tree; b=next(x for x in nt.nodes if x.type=="BSDF_PRINCIPLED"); b.inputs["Roughness"].default_value=.35 if n=="window" else .9
    m.use_backface_culling=False
    if n=="window": b.inputs["Base Color"].default_value=(.03,.04,.05,1)
    else:
        a=nt.nodes.new("ShaderNodeVertexColor"); a.layer_name="Color"; nt.links.new(a.outputs["Color"],b.inputs["Base Color"])
    mats[n]=m; return m
def meshdata(n,data,ms):
    me=bpy.data.meshes.new(n); V=[];F=[];K=[];I=[]
    for i,(k,(v,f,c)) in enumerate(data.items()):
        o=len(V); V+=v; F+=[tuple(j+o for j in q) for q in f]; K+=c; I+=[i]*len(f); me.materials.append(mat(k))
    me.from_pydata(V,[],F); at=me.color_attributes.new("Color","BYTE_COLOR","POINT")
    at.data.foreach_set("color",[x for c in K for x in(*c,1)]); me.color_attributes.active_color=at; me.color_attributes.render_color_index=0
    me.polygons.foreach_set("material_index",I); me.update(); return me
def make(n,data):
    o=bpy.data.objects.new(n,meshdata(n,data,None)); bpy.context.scene.collection.objects.link(o); return o
city=M
for k in list(city): make(k,{k:city[k]})
protos=[shipmesh("ship_moored_large",34,False),shipmesh("ship_moored_small",20,False),shipmesh("ship_sailing",32,True)]
def place(p,x,y,r,s,n):
    o=p if not p.get("used") else bpy.data.objects.new(n,p.data)
    if o is not p: bpy.context.scene.collection.objects.link(o)
    p["used"]=1; o.name=n; o.location=(x,y,0); o.rotation_euler=(0,0,r); o.scale=(s,)*3
k=0
for i in range(13):
    t=.2+i*.058; p,q=east.interpolate(t,normalized=True),east.interpolate(t+.01,normalized=True)
    a=math.atan2(q.y-p.y,q.x-p.x); off=8+(i%3==1)*11; place(protos[i%4==2],p.x-math.sin(a)*off,p.y+math.cos(a)*off,a+(math.pi if i%2 else 0)+random.uniform(-.04,.04),random.uniform(.85,1.08),f"ship_{k:02d}"); k+=1
for x,y,r in((410,120,2.2),(390,-150,1.2),(470,-20,1.9),(350,-330,.6),(420,260,2.6)): place(protos[2],x,y,r,1,f"ship_{k:02d}"); k+=1
for q in((700,640),(610,610),(790,650),(500,530),(560,590),(385,300)):
    x,y=P(q); place(protos[1],x,y,random.random()*6,.62,f"ship_{k:02d}"); k+=1
sc=bpy.context.scene
sun=bpy.data.objects.new("Sun",bpy.data.lights.new("Sun","SUN")); sun.data.energy=3.5; sun.data.color=(1,.86,.68); sun.rotation_euler=(deg(58),0,deg(130)); sc.collection.objects.link(sun)
wm=bpy.data.meshes.new("water"); wm.from_pydata([(-900,-800,0),(900,-800,0),(900,800,0),(-900,800,0)],[],[(0,1,2,3)]); wo=bpy.data.objects.new("water",wm); sc.collection.objects.link(wo)
m=bpy.data.materials.new("water"); m.use_nodes=True; b=next(x for x in m.node_tree.nodes if x.type=="BSDF_PRINCIPLED"); b.inputs["Base Color"].default_value=(.03,.08,.09,1); b.inputs["Roughness"].default_value=.12; wm.materials.append(m)
cam=bpy.data.objects.new("Camera",bpy.data.cameras.new("Camera")); cam.location=(470,-470,330); cam.rotation_euler=(deg(63),0,deg(45)); cam.data.lens=32; cam.data.clip_end=5000; sc.collection.objects.link(cam); sc.camera=cam
w=bpy.data.worlds.new("World"); sc.world=w; w.use_nodes=True
for n in w.node_tree.nodes:
    if n.type=="BACKGROUND": n.inputs[0].default_value=(.55,.66,.75,1); n.inputs[1].default_value=.7
bpy.ops.wm.save_as_mainfile(filepath=OUT+"/gamla-stan-1780.blend",compress=True)
bpy.data.objects.remove(wo)
bpy.ops.export_scene.gltf(filepath=OUT+"/site/city.glb",export_format="GLB",export_normals=False,export_texcoords=False,export_vertex_color="ACTIVE",export_cameras=False,export_lights=False,export_yup=True,export_animations=False)
# ---------- things the page needs ----------
r1=lambda v:round(v,1); random.shuffle(smoke)
solid=unary_union([UN,marks.difference(riddH).difference(PG(M2,(594,44),(648,27),(674,94),(608,114))),obst])
walks=[]
def walk(l,k):
    run=[]; d=0
    while d<=l.length:
        p=l.interpolate(d); d+=3
        if solid.contains(p):
            if len(run)>4: walks.append([k,run])
            run=[]
        else: run.append([r1(p.x),r1(hill(p.x,p.y)),r1(-p.y)])
    if len(run)>4: walks.append([k,run])
for s in streets: walk(LineString(s[3]),1 if s[1]>=5 else 0)
walks.append([5,[[r1(PT(u,336)[0]),r1(hill(*PT(u,336))),r1(-PT(u,336)[1])] for u in range(-60,440,9)]])
for off in(9,14,19): walk(LineString([((p[0]-isle.centroid.x)*(1-off/290)+isle.centroid.x,(p[1]-isle.centroid.y)*(1-off/330)+isle.centroid.y) for p in list(east.coords)[1:]]),2)
walk(LineString([N2(p) for p in((330,790),(560,700),(660,640),(790,590))]),1); walk(LineString([R1(p) for p in((790,570),(960,440),(1010,400))]),1)
stand=[]
guards=[[r1(PT(u,v)[0]),r1(hill(*PT(u,v))),r1(-PT(u,v)[1])] for v in(322,327,332) for u in range(-88,24,5)]
for _ in range(60):
    p=PT(random.uniform(-110,400),random.uniform(312,430))
    if not solid.contains(Point(p)): stand.append([r1(p[0]),r1(hill(*p)),r1(-p[1])])
for sq,n in((stortorget,46),(squares[1],20),(squares[2],8),(squares[3],24),(squares[4],20),(squares[5],14)):
    x0,y0,x1,y1=sq.bounds; g=0
    while n and g<4000:
        g+=1; p=Point(random.uniform(x0,x1),random.uniform(y0,y1))
        if sq.buffer(-2).contains(p) and not solid.contains(p): stand.append([r1(p.x),r1(hill(p.x,p.y)),r1(-p.y)]); n-=1
inner=[s for s in smoke if isle.contains(Point(s[0],s[1]))]
lamps=[]
for s in streets:
    l=LineString(s[3]); d=9
    while d<l.length:
        p=l.interpolate(d)
        if solid.contains(p): d+=5; continue
        lamps.append((r1(p.x),r1(p.y),r1(hill(p.x,p.y)+3))); d+=24
d=10
while d<east.length-20:
    p=east.interpolate(d); q=isle.centroid; L=math.dist((p.x,p.y),(q.x,q.y)); lamps.append((r1(p.x+(q.x-p.x)/L*6),r1(p.y+(q.y-p.y)/L*6),4.5)); d+=26
lab=[]
for n,wd,main,pts in streets:
    l=LineString(pts); p=l.interpolate(.5,normalized=True); lab.append([n,r1(p.x),r1(p.y),r1(hill(p.x,p.y)+17),main])
json.dump(dict(smoke=[[r1(v) for v in s] for s in inner[:110]],lamps=lamps,labels=lab,walks=walks,stand=stand,guards=guards),open(OUT+"/meta.json","w"),ensure_ascii=False,separators=(",",":"))
import gzip,base64
z=base64.b64encode(gzip.compress(open(OUT+"/site/city.glb","rb").read(),9)).decode(); open(OUT+"/site/city.json","w").write(json.dumps([z[i:i+20000] for i in range(0,len(z),20000)],indent=0)); print("packed MB",len(z)/1e6)
json.dump([dict(id=f"h{i:03d}",base=round(hill(p.representative_point().x,p.representative_point().y),1),height=round(h,1),ring=[[round(x,2),round(y,2)] for x,y in p.exterior.coords]) for i,(p,h) in enumerate(zip(plots,hts))],open(OUT+"/houses.json","w"),separators=(",",":"))
print("houses",n1,n2,n3,n4,n5,{k:(len(v[1])) for k,v in city.items()},"glb MB",os.path.getsize(OUT+"/site/city.glb")/1e6)
