# Slottsbacken c. 1780 and street-level ground detail. Run from build_gamla_stan.py.
# Placement: E. Palmstedt's plan of kvarteret Europa (c. 1790) and J. Brolin's map (1771). Appearance: M. R. Heland's drawing (1780s) and Suecia antiqua (1702).
WHITE=hexc("e9e2d0"); TILE=hexc("a5492f"); RED=hexc("a4523a"); FLAG=hexc("b5a98f"); DIRT=hexc("8a7a5f"); GRASS=hexc("7a8a4e"); SOIL=hexc("5f4d39"); IRON=hexc("2e2c2b")
GR=[]
def overlay(poly,mat_,col,dz=.07,step=8,zf=None):
    if poly.is_empty: return
    from shapely.prepared import prep
    pp=prep(poly); x0,y0,x1,y1=poly.bounds; i=math.floor(x0/step)*step
    while i<x1:
        j=math.floor(y0/step)*step
        while j<y1:
            c=sbox(i,j,i+step,j+step)
            if pp.intersects(c):
                g=c if pp.contains(c) else poly.intersection(c)
                for q in getattr(g,"geoms",[g]):
                    if q.geom_type!="Polygon" or q.area<.02: continue
                    if q.interiors:
                        m=q.representative_point(); qs=[k for a in(sbox(i,j,m.x,j+step),sbox(m.x,j,i+step,j+step)) for k in getattr(q.intersection(a),"geoms",[q.intersection(a)])]
                    else: qs=[q]
                    for k in qs:
                        if k.geom_type=="Polygon" and k.area>.02: face(mat_,[(p[0],p[1],(zf or hill)(*p)+dz) for p in ori(k)],col)
            j+=step
        i+=step
def hip(cx,cy,z,L,W,h,ang,col,mat_="roof",ov=.6):
    T=fr((cx,cy),ang); a=[T(sx*(L/2+ov),sy*(W/2+ov)) for sx,sy in((-1,-1),(1,-1),(1,1),(-1,1))]; k=(L-W*.9)/2; r0,r1_=T(-k,0),T(k,0)
    face(mat_,[(*a[0],z),(*a[1],z),(*r1_,z+h),(*r0,z+h)],col); face(mat_,[(*a[2],z),(*a[3],z),(*r0,z+h),(*r1_,z+h)],col); face(mat_,[(*a[1],z),(*a[2],z),(*r1_,z+h)],col); face(mat_,[(*a[3],z),(*a[0],z),(*r0,z+h)],col)
def wall(p,q,h,t=.7,col=WHITE,cap=STONE,step=4):
    L=math.dist(p,q); n=max(1,int(L/step)); an=math.atan2(q[1]-p[1],q[0]-p[0])
    for i in range(n):
        x,y=p[0]+(q[0]-p[0])*(i+.5)/n,p[1]+(q[1]-p[1])*(i+.5)/n; z=hill(x,y); bx(x,y,z-1,L/n+.02,t,h+1,an,"wall",col); bx(x,y,z+h,L/n+.02,t+.35,.25,an,"quay",cap)
# --- Stora Bollhuset, the royal theatre (built 1627, pulled down 1793)
ang=deg(18.8); cx,cy=M2((528,85)); z=hill(cx,cy); T=fr((cx,cy),ang)
bx(cx,cy,z-2,31.5,14.5,11.4,ang,"wall",WHITE,win=(4.6,4.2,3.2)); bx(cx,cy,z+9,32.3,15.3,.5,ang,"quay",STONE); hip(cx,cy,z+9.4,31.5,14.5,8,ang,TILE)
x,y=T(3,0); bx(x,y,z+13,2.6,2.6,8,ang,"wall",hexc("c9b79a")); bx(x,y,z+21,3.1,3.1,.5,ang,"quay",STONE); smoke.append((x,y,z+22))
x,y=T(-2,8.7); bx(x,y,z-2,19,3.6,6.2,ang,"wall",WHITE,win=(3,3.4,3)); bx(x,y,z+4.2,19.6,4.2,1.6,ang,"roof",TILE,top=.7)
x,y=T(-6,-8.6); bx(x,y,z-2,12,3,5.6,ang,"wall",WHITE); bx(x,y,z+3.6,12.5,3.6,1.4,ang,"roof",TILE,top=.7)
p,q=T(15.8,-7),T(15.8,7); panel(p,q,7,3,z-.2,4.2,.1,"quay",STONE); panel(p,q,7,2,z-.2,3.4,.16,"wood",DOOR[3])
for t in(-7.5,3.5): p,q=T(8,10.5),T(-12,10.5); panel(p,q,10+t,1.5,z-.2,2.7,.1,"wood",DOOR[1])
obst=PG(M2,(476,78),(566,48),(582,94),(490,123)).buffer(1.5)
# --- Tessin's palace: seven bays, attic, walled forecourt with urns
ang=deg(18.4); fx,fy=M2((633,67)); T=fr((fx,fy),ang); L,W=19,13; cx,cy=T(0,-W/2); z=hill(fx,fy); PL=hexc("e3cfa8")
bx(cx,cy,z-2,L,W,17,ang,"wall",PL,win=(4.6,2.6,3.2)); bx(cx,cy,z+4.6,L+.4,W+.4,.4,ang,"quay",STONE); bx(cx,cy,z+15,L+1.4,W+1.4,.9,ang,"quay",STONE); bx(cx,cy,z+15.9,L-.6,W-.6,2.4,ang,"wall",PL,win=(9,2.6,.5)); bx(cx,cy,z+18.3,L+.2,W+.2,1.8,ang,"roof",hexc("5d6b62"),top=.7); bx(cx,cy,z+20.1,6,3,1,ang,"quay",STONE)
p,q=T(L/2,0),T(-L/2,0); 
for t in(L/2-2.7,L/2,L/2+2.7): arch(p,q,t,2.1,z-.2,4,.14,"wood",hexc("33271f"))
for t in(-1.35,1.35): x,y=T(t,.7); figure(x,y,z,1.35)
x,y=T(0,.7); bx(x,y,z+4.1,6,1.6,.7,ang,"quay",STONE); figure(*T(-1.6,.7),z+4.8,.5); figure(*T(1.6,.7),z+4.8,.5)
for s,m_,o_ in((1,(657,59),(646,31)),(-1,(609,75),(597,47))):
    p,q=M2(m_),M2(o_); wall(p,q,5.4,1.1,PL,STONE,3); x,y=q; zz=hill(x,y); bx(x,y,zz-1,2,2,7,ang,"quay",STONE); bx(x,y,zz+6,2.6,2.6,.4,ang,"quay",STONE); urn(x,y,zz+6.4,1.25)
    L_=math.dist(p,q); a,c=(p,q) if s<0 else (q,p)
    for t in(2.6,5.2,7.8): arch(a,c,min(t,L_-1),1.3,hill(*p)+1.2,2.9,.62,"wood",hexc("6e5f49"))
overlay(PG(M2,(609,75),(657,59),(646,31),(597,47)),"flag",FLAG,.09)
# --- Indebetou's house, its small wing and the walled formal garden
for poly,h in((PG(M2,(357,196),(486,172),(483,228),(361,236)),11),(PG(M2,(350,133),(396,122),(396,160),(353,172)),7.5)): house(poly,h,None,wall=hexc("dcc08c"),roof=TILE,detail=2); obst=obst.union(poly)
G=[(402,112),(474,92),(486,122),(486,166),(406,182)]; gp=PG(M2,*G); overlay(gp,"flag",hexc("c0ad88"),.08); obst=obst.union(gp)
for a,c in zip(G,G[1:]+G[:1]): wall(M2(a),M2(c),2.8,.5)
for i in range(2):
    for j in range(2):
        c0=(412+i*38,118-i*9+j*30); q=PG(M2,(c0[0],c0[1]),(c0[0]+31,c0[1]-7),(c0[0]+31,c0[1]+17),(c0[0],c0[1]+24)).intersection(gp.buffer(-1)); overlay(q,"grass",GRASS,.14); ring=q.exterior.coords if q.geom_type=="Polygon" else []
        for a,c in zip(ring,ring[1:]): L=math.dist(a,c); L>.5 and bx((a[0]+c[0])/2,(a[1]+c[1])/2,hill(*a)+.05,L,.45,.6,math.atan2(c[1]-a[1],c[0]-a[0]),"leaf",hexc("4f6a34"))
        x,y=q.centroid.x,q.centroid.y; tree(x,y,hill(x,y),.6)
# --- terrace, great stair and the sloping carriageway
ang=math.atan2(117,190); BR=hexc("a5684c"); top=sbprofile(0)+.05
def slab(u0,u1,v0,v1,z0,z1,mat_,col,cap=None):
    X,Y=PT((u0+u1)/2,(v0+v1)/2); bx(X,Y,z0,(u1-u0)*.3497,(v1-v0)*.3497,z1-z0,ang,mat_,col,topmat=cap or mat_,topcol=FLAG if cap else col)
slab(132,206,374,428,3,top,"wall",BR,"flag"); slab(206,280,374,384,3,top-.2,"wall",BR,"flag")
ns_=19; zb=sbprofile(276)
for i in range(ns_): slab(206,206+70*(i+1)/ns_,384,416,zb-1.5,top-(top-zb)*(i+1)/ns_+.02,"quay",jit(hexc("b7ac95"),.06))
slab(206,280,416,422,3,top-.2,"wall",BR,"flag"); slab(206,280,422,428,3,top-.9,"wall",BR,"flag")
for u,v in((206,379),(278,379),(206,419),(278,419)): x,y=PT(u,v); bx(x,y,top-.4,1.5,1.5,1.7,ang,"quay",STONE); urn(x,y,top+1.3,.7)
obst=obst.union(Polygon([PT(130,372),PT(282,372),PT(282,430),PT(130,430)]))
def chain(pts,h=1.15):
    pp=[(p[0],p[1],hill(*p)) for p in pts]
    for x,y,zz in pp: lathe(x,y,[(.3,zz-.3),(.3,zz+h*.75),(.36,zz+h*.8),(.2,zz+h*1.1),(0,zz+h*1.2)],7,"quay",STONE)
    for a,c in zip(pp,pp[1:]):
        for i in range(5):
            f=lambda t:(a[0]+(c[0]-a[0])*t,a[1]+(c[1]-a[1])*t,a[2]+(c[2]-a[2])*t+h*.82-.42*4*t*(1-t)); p,q=f(i/5),f((i+1)/5); face("wood",[p,q,(q[0],q[1],q[2]+.09),(p[0],p[1],p[2]+.09)],IRON)
chain([PT(u,368) for u in range(20,436,11)]); chain([PT(u,308) for u in range(168,410,11)]); chain([PT(u,308) for u in range(-46,58,11)]); chain([PT(132+i*10,373) for i in range(8)])
road=Polygon([PT(u,v) for u,v in((-128,312),(455,312),(455,362),(-128,362))]); overlay(road,"ground",hexc("a89c84"),.06)
for v in(311,363): overlay(Polygon([PT(-128,v-1.6),PT(455,v-1.6),PT(455,v+1.6),PT(-128,v+1.6)]),"flag",hexc("c3b799"),.1)
overlay(Polygon([PT(-132,300),PT(420,300),PT(420,310),PT(-132,310)]),"flag",FLAG,.09)
for u in range(-120,130,31): overlay(Polygon([PT(u,364),PT(u+2.6,364),PT(u+2.6,412),PT(u,412)]),"flag",hexc("c3b799"),.09)
# building timber and dressed stone, as in Heland's foreground
for k in range(4):
    for i in range(7-k): x,y=PT(318+k*1.4,384+i*3+k*1.5); bx(x,y,hill(x,y)+k*.62,9,.62,.6,ang+random.uniform(-.03,.03),"wood",jit(hexc("8f6d49"),.15))
for i in range(16): x,y=PT(random.uniform(352,392),random.uniform(384,414)); bx(x,y,hill(x,y),random.uniform(1,2),random.uniform(.7,1.1),random.uniform(.5,1.2),ang+random.uniform(-.5,.5),"quay",jit(STONE,.1))
# sentry boxes
for u in(60,160): 
    x,y=PT(u,313); zz=hill(x,y); bx(x,y,zz,1.3,1.3,2.4,ang,"wood",hexc("2f4b70")); bx(x,y,zz+2.4,1.6,1.6,.8,ang,"roof",hexc("d8b23c"),top=.1)
# ================= ground everywhere =================
allb=unary_union([UN,obst]); free=isle.difference(unary_union([allb,palzone.difference(Polygon([PT(-130,300),PT(425,300),PT(425,310),PT(-130,310)]))]))
ap=UN.buffer(1.15,join_style=2).difference(UN.buffer(-.4)).intersection(isle.union(rid)).difference(obst); overlay(ap,"flag",FLAG,.075)
yards=[]
for g in getattr(UN.buffer(1.3).buffer(-1.3),"geoms",[UN]):
    for h_ in g.interiors: yards.append(Polygon(h_))
for y_ in yards:
    if not 25<y_.area<2600: continue
    w=random.random(); overlay(y_.difference(UN.buffer(1)),"grass" if w<.35 else "dirt",GRASS if w<.35 else jit(DIRT,.1),.06)
mainl=unary_union([LineString(s[3]).buffer(.32) for s in streets if s[1]>=3.4]).intersection(free).difference(UN.buffer(1)); overlay(mainl,"flag",hexc("6f6656"),.09)          # gutters
mainr=unary_union([LineString(s[3]).buffer(s[1]/2+.6) for s in streets if s[2]]).intersection(free).difference(UN.buffer(1)); overlay(mainr,"ground",hexc("a39781"),.05)
for sq in squares: 
    q=sq.intersection(free); overlay(q,"ground",hexc("b0a288"),.05); c=sq.centroid
    for k in range(8):
        a=k*math.pi/4+.2; overlay(LineString([(c.x+math.cos(a)*5,c.y+math.sin(a)*5),(c.x+math.cos(a)*70,c.y+math.sin(a)*70)]).buffer(.45).intersection(q),"flag",hexc("c6ba9d"),.085)
    for rr in(5,12): overlay(c.buffer(rr+.45).difference(c.buffer(rr-.45)).intersection(q),"flag",hexc("c6ba9d"),.085)
q1=east.buffer(24).intersection(isle).difference(allb); overlay(east.buffer(7).intersection(isle),"wood",hexc("7f664a"),.08,6)                                  # timber-decked quay edge
overlay(east.buffer(14.4).difference(east.buffer(13.6)).intersection(isle),"flag",hexc("c3b799"),.09)
overlay(west.buffer(5).intersection(isle),"dirt",DIRT,.07)
for poly in(yardT.intersection(free),churchS.buffer(3).intersection(free)): overlay(poly,"grass",GRASS,.08)
# Riddarholmen: cobbled square, lanes, grass towards the lake
rf=rid.difference(unary_union([UN,PG(W1,(745,475),(930,410),(940,500),(760,540))])); overlay(rf.difference(rtorg).difference(rroads.buffer(1)).buffer(-1.5),"grass",hexc("7e8a55"),.05); overlay(rtorg.intersection(rf),"ground",hexc("aa9e86"),.06); overlay(UN.buffer(4).difference(UN).intersection(rid).buffer(0),"dirt",DIRT,.07)
overlay(PG(W1,(735,455),(935,395),(955,510),(750,560)).difference(PG(W1,(750,478),(925,415),(932,495),(765,530))),"grass",GRASS,.09)
for reg in(nbuilt,sbuilt): overlay(reg.buffer(9).buffer(-1).intersection(unary_union([norr,sod])),"dirt",hexc("8f8064"),.12,20)
overlay(hbuilt.buffer(6).intersection(helge),"dirt",DIRT,.06)
# --- props
def barrel(x,y,z,k=1): lathe(x,y,[(.36*k,z),(.46*k,z+.5*k),(.36*k,z+1*k),(0,z+.98*k)],7,"wood",jit(WOOD,.25))
def crate(x,y,z): s=random.uniform(.7,1.2); bx(x,y,z,s,s*.8,s*.8,random.random()*3,"wood",jit(hexc("8a6a45"),.2))
def woodpile(x,y,z,a):
    for k in range(3): bx(x,y,z+k*.42,2.6,.9,.4,a+random.uniform(-.03,.03),"wood",jit(hexc("97754f"),.2))
def hay(x,y,z): lathe(x,y,[(1.1,z),(.95,z+.7),(.4,z+1.25),(0,z+1.4)],7,"cloth",jit(hexc("bfa25c"),.1))
def bench(x,y,z,a): bx(x,y,z+.42,1.9,.4,.09,a,"wood",WOOD); [bx(x+math.cos(a)*s,y+math.sin(a)*s,z,.12,.36,.42,a,"wood",WOOD) for s in(-.7,.7)]
def handcart(x,y,z,a):
    bx(x,y,z+.55,1.9,1,.35,a,"wood",jit(hexc("8a6540"),.15)); n=(-math.sin(a),math.cos(a))
    for s in(-1,1): X,Y=x+n[0]*.6*s,y+n[1]*.6*s; face("wood",[(X+math.cos(a)*.48*math.cos(t),Y+math.sin(a)*.48*math.cos(t),z+.48+.48*math.sin(t)) for t in[math.pi*i/5 for i in range(10)]],hexc("4a3524")); bx(x+math.cos(a)*1.6+n[0]*.35*s,y+math.sin(a)*1.6+n[1]*.35*s,z+.62,1.6,.07,.07,a,"wood",WOOD)
def pump(x,y,z): bx(x,y,z,.5,.5,2.3,0,"wood",hexc("3f5a4a")); bx(x,y,z+2.3,.7,.7,.3,0,"wood",hexc("3f5a4a"),top=.2); bx(x+.8,y,z,1.3,.8,.6,0,"quay",STONE); bx(x-.45,y,z+1.2,.08,.08,1,0,"wood",IRON)
def tuft(x,y,z): 
    for k in range(3): a=random.random()*3.1; h=random.uniform(.25,.6); face("leaf",[(x-math.cos(a)*.22,y-math.sin(a)*.22,z),(x+math.cos(a)*.22,y+math.sin(a)*.22,z),(x+random.uniform(-.2,.2),y+random.uniform(-.2,.2),z+h)],jit(hexc("7d8f45"),.2))
n_p=0
for p in plots:
    o=ori(p.simplify(1))
    for a,c in zip(o,o[1:]+o[:1]):
        L=math.dist(a,c)
        if L<5 or random.random()>.42: continue
        t=random.uniform(1.5,L-1.5); nx,ny=(c[1]-a[1])/L,-(c[0]-a[0])/L; x,y=a[0]+(c[0]-a[0])*t/L+nx*.95,a[1]+(c[1]-a[1])*t/L+ny*.95
        if allb.contains(Point(x+nx*2.4,y+ny*2.4)) or allb.contains(Point(x,y)): continue
        z=hill(x,y)+.07; an=math.atan2(c[1]-a[1],c[0]-a[0]); w=random.random(); n_p+=1
        if w<.28: [barrel(x+math.cos(an)*k*.95,y+math.sin(an)*k*.95,z,random.uniform(.8,1.05)) for k in range(random.randint(1,3))]
        elif w<.45: crate(x,y,z); crate(x+math.cos(an)*1.2,y+math.sin(an)*1.2,z)
        elif w<.62: woodpile(x,y,z,an)
        elif w<.74: bench(x,y,z,an)
        elif w<.84: handcart(x+nx*.6,y+ny*.6,z,an)
        elif w<.9: hay(x+nx*.4,y+ny*.4,z)
        else: bx(x,y,z,.35,.35,1,an,"quay",STONE)
for sq in squares:
    c=sq.centroid; x,y=c.x+4,c.y-3
    if sq is not stortorget and not allb.contains(Point(x,y)): pump(x,y,hill(x,y)+.05)
sq=squares[1]; 
for _ in range(26):   # bar iron waiting to be weighed on Jaerntorget
    x,y=random.uniform(sq.bounds[0],sq.bounds[2]),random.uniform(sq.bounds[1],sq.bounds[3])
    if sq.buffer(-3).contains(Point(x,y)) and not allb.buffer(2).contains(Point(x,y)):
        for k in range(3): bx(x,y,hill(x,y)+.05+k*.16,2.6,.9-.2*k,.15,.5,"wood",hexc("4a4543"))
for y_ in yards:
    if y_.area<45: continue
    i_=y_.buffer(-2.2)
    if i_.is_empty: continue
    c=i_.representative_point(); z=hill(c.x,c.y)+.06; w=random.random()
    if w<.45 and y_.area>70: tree(c.x,c.y,z,random.uniform(.6,.95))
    elif w<.7: woodpile(c.x,c.y,z,random.random()*3); hay(c.x+1.8,c.y+.6,z)
    else: pump(c.x,c.y,z)
def scatter(poly,n,fn):
    x0,y0,x1,y1=poly.bounds; g=0
    while n and g<30000:
        g+=1; x,y=random.uniform(x0,x1),random.uniform(y0,y1)
        if poly.contains(Point(x,y)): fn(x,y,hill(x,y)+.05); n-=1
gr=unary_union([rf.difference(rtorg).difference(rroads.buffer(2)).buffer(-2),yardT.intersection(free),riddH.difference(marks) if False else Polygon()]); scatter(gr,900,tuft)
scatter(gp.buffer(-1),60,tuft); scatter(rf.difference(rtorg).difference(rroads.buffer(4)).difference(UN.buffer(6)).buffer(-5),46,lambda x,y,z:tree(x,y,z,random.uniform(.7,1.15)))
scatter(sod.intersection(sbox(-560,-720,600,-420)).difference(sbuilt.buffer(3)).buffer(-6),170,lambda x,y,z:tree(x,y,z,random.uniform(.8,1.4)))
scatter(norr.intersection(sbox(-700,240,800,620)).difference(nbuilt.buffer(3)).buffer(-10),190,lambda x,y,z:tree(x,y,z,random.uniform(.8,1.4)))
def coil(x,y,z): lathe(x,y,[(.7,z),(.7,z+.35),(.35,z+.35),(.35,z)],9,"cloth",jit(hexc("a58d62"),.1))
def anchor(x,y,z): a=random.random()*3; bx(x,y,z,2.6,.18,.2,a,"wood",IRON); bx(x+math.cos(a)*1.2,y+math.sin(a)*1.2,z,.2,1.7,.2,a,"wood",IRON); bx(x-math.cos(a)*1.2,y-math.sin(a)*1.2,z+.1,.25,2,.22,a,"wood",WOOD)
def planks(x,y,z): a=random.random()*3; [bx(x,y,z+k*.2,5,1.5-.2*k,.18,a,"wood",jit(hexc("a88455"),.12)) for k in range(5)]
qz=east.buffer(17).difference(east.buffer(3)).intersection(isle).intersection(sbox(100,-380,400,150)); scatter(qz,22,coil); scatter(qz,9,anchor); scatter(qz,24,planks); scatter(qz,16,lambda x,y,z:handcart(x,y,z,random.random()*6))
wz=west.buffer(11).difference(west.buffer(3)).intersection(isle); scatter(wz,26,crate); scatter(wz,14,hay); scatter(wz,12,planks); scatter(wz,24,barrel)
for i in range(46):
    p=east.interpolate(.14+i*.0185,normalized=True); q=isle.centroid; L=math.dist((p.x,p.y),(q.x,q.y)); x,y=p.x+(q.x-p.x)/L*.9,p.y+(q.y-p.y)/L*.9; lathe(x,y,[(.24,1.6),(.24,2.9),(.32,3),(.1,3.15),(0,3.15)],7,"wood",WOOD)
print("props",n_p,"yards",len(yards))
