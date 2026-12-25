"""Lists parts of the built model whose lowest point hangs above everything under it. Run after build_gamla_stan.py."""
import json,struct,sys,os
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
H=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,H); import terrain
b=open(H+'/site/city.glb','rb').read(); n=struct.unpack('<I',b[12:16])[0]; g=json.loads(b[20:20+n]); B=b[28+n:]
def acc(i):
    a=g['accessors'][i]; v=g['bufferViews'][a['bufferView']]; t={5126:'<f4',5125:'<u4',5123:'<u2'}[a['componentType']]; k={'SCALAR':1,'VEC3':3}[a['type']]
    return np.frombuffer(B,t,a['count']*k,v.get('byteOffset',0)+a.get('byteOffset',0)).reshape(-1,k)
V=[];T=[];W=[];G=[];o=0
for nd in g['nodes']:
    if 'mesh' not in nd or nd.get('name','').startswith('ship'): continue
    for p in g['meshes'][nd['mesh']]['primitives']:
        m=g['materials'][p['material']]['name']
        if m in('leaf','window'): continue
        v=acc(p['attributes']['POSITION'])+np.array(nd.get('translation',[0,0,0])); t=(acc(p['indices']).ravel() if 'indices' in p else np.arange(len(v))).reshape(-1,3); V.append(v);T.append(t.astype(int)+o); W.append(np.full(len(t),m=='wall')); G.append(np.full(len(t),m in('ground','flag','grass','dirt')));o+=len(v)
V=np.vstack(V);T=np.vstack(T); _,q=np.unique(np.round(V,2),axis=0,return_inverse=True); q=q.ravel(); T=q[T]; N=q.max()+1; P=np.zeros((N,3)); P[q]=V
_,c=connected_components(coo_matrix((np.ones(len(T)*2),(np.r_[T[:,0],T[:,1]],np.r_[T[:,1],T[:,2]])),(N,N)),False)
k=c.max()+1; lo=np.full((k,3),1e9);hi=-lo.copy(); np.minimum.at(lo,c,P);np.maximum.at(hi,c,P)
size=hi-lo; big=np.where((size[:,[0,2]].max(1)>3)&(size[:,1]>8))[0]
A,Bt,C=P[T[:,0]],P[T[:,1]],P[T[:,2]]; tc=c[T[:,0]]; soil=np.concatenate(G); X=np.stack([A,Bt,C],1)[:,:,[0,2]]; mn,mx=X.min(1),X.max(1); grid={}; huge=[]
for t in range(len(T)):      # triangles by 8 m cell
    if (mx[t]-mn[t]).max()>400: huge.append(t); continue
    for gx in range(int(mn[t,0]//8),int(mx[t,0]//8)+1):
        for gz in range(int(mn[t,1]//8),int(mx[t,1]//8)+1): grid.setdefault((gx,gz),[]).append(t)
grid={k_:np.array(v_+huge) for k_,v_ in grid.items()}; iswall=np.zeros(k,bool); np.logical_or.at(iswall,c[T[:,0]],np.concatenate(W))
def below(x,y,z,own):        # height of the highest surface at or just above this foot, from any other part
    t=grid.get((int(x//8),int(z//8)))
    if t is None: return -9
    t=t[tc[t]!=own]; a,b_,c_=A[t],Bt[t],C[t]; d=(b_[:,2]-c_[:,2])*(a[:,0]-c_[:,0])+(c_[:,0]-b_[:,0])*(a[:,2]-c_[:,2]); ok=abs(d)>1e-6; d=np.where(ok,d,1)
    u=((b_[:,2]-c_[:,2])*(x-c_[:,0])+(c_[:,0]-b_[:,0])*(z-c_[:,2]))/d; v=((c_[:,2]-a[:,2])*(x-c_[:,0])+(a[:,0]-c_[:,0])*(z-c_[:,2]))/d
    k_=ok&(u>=0)&(v>=0)&(u+v<=1); y_=(u*a[:,1]+v*b_[:,1]+(1-u-v)*c_[:,1])[k_]
    if (y_[soil[t][k_]]>=y-.3).any(): return y      # the foot is in the ground
    y_=y_[y_<y+1.2]; return y_.max() if len(y_) else -9
out=[]; members=np.argsort(c,kind='stable'); start=np.searchsorted(c[members],np.arange(k+1))
for i in big[iswall[big]]:
    pts=P[members[start[i]:start[i+1]]]; low=pts[pts[:,1]<lo[i,1]+.3]; m=pts.mean(0); gaps=[]
    for p in low[::max(1,len(low)//8)]:
        d=m-p; d[1]=0; L=np.linalg.norm(d); q_=p+d/L*min(.5,L) if L>0 else p; gaps.append(p[1]-below(q_[0],p[1],q_[2],i))
    if max(gaps)>.8: out.append((round(float(max(gaps)),1),[round(float(m[0])),round(float(-m[2]))],[round(float(a)) for a in size[i]],round(float(lo[i,1]),1)))
print(iswall[big].sum(),'walls checked;',len(out),'with a foot in the air'); [print('gap',*a) for a in sorted(out,reverse=True)[:45]]
