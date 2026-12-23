/** GLSL for the 3D town: surfaces, sky, water, particles, and the final pass (shading and the engraving look). */

export const CAMERA_NEAR = 2
export const CAMERA_FAR = 6000

export const NOISE = `float h2(vec2 p){p=fract(p*vec2(123.34,345.45));p+=dot(p,p+34.345);return fract(p.x*p.y);}
float ns(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h2(i),h2(i+vec2(1,0)),f.x),mix(h2(i+vec2(0,1)),h2(i+vec2(1,1)),f.x),f.y);}`

/** Distance from the camera in metres, from the depth texture `z` (matches CAMERA_NEAR and CAMERA_FAR). */
export const DEPTH = `float D(vec2 u){float d=texture2D(z,u).r*2.-1.;return 2.*2.*6000./(6002.-d*5998.);}`

const SKY = `uniform vec3 zen,hor,sun,sunc;uniform float night;vec3 sky(vec3 d){float y=max(d.y,0.);vec3 c=mix(hor,zen,pow(y,.5));float s=max(dot(d,sun),0.);return c+sunc*(pow(s,900.)*8.+pow(s,24.)*.22+pow(s,5.)*.1);}`

/** Runs before every surface. */
export const SURFACE_HEAD = `vec3 wn=inverseTransformDirection(normal,viewMatrix);float far=smoothstep(420.,90.,length(vViewPosition));`

/** Per material name in city.glb. */
export const SURFACE: Record<string, string> = {
  window: `float r=vColor.r;vec2 q=abs(vColor.gb-.5)*2.;float nr=smoothstep(330.,120.,length(vViewPosition));float fr=step(.74,max(q.x,q.y*.94))*1.;float mu=max(step(q.x,.1),step(abs(fract(vColor.b*3.)-.5),.0)+step(.9,abs(fract(vColor.b*3.+.0)-.5)*2.));float bar=mix(.34,max(fr,mu*.85),nr);vec3 gl=mix(vec3(.03,.045,.055),vec3(.13,.18,.2),r);diffuseColor.rgb=mix(gl,vec3(.60,.55,.44),bar);totalEmissiveRadiance+=vec3(1.,.52,.17)*step(r,u_night*.42)*(.7+r*3.)*1.7*(1.-bar);`,
  roof: `diffuseColor.rgb*=1.-.28*far*step(.72,fract(vW.y*1.9))*step(.3,abs(wn.y));diffuseColor.rgb*=.82+.36*ns(vW.xz*.5+vW.y);diffuseColor.rgb=mix(vec3(dot(diffuseColor.rgb,vec3(.4,.5,.1))),diffuseColor.rgb,.74);`,
  ground: `float dv=length(vViewPosition),nr=smoothstep(190.,35.,dv);vec2 g=vW.xz*1.9;float ed=1.,id=.5;if(nr>.01){vec2 ip=floor(g),fp=fract(g);float d1=9.,d2=9.;for(int y=-1;y<=1;y++)for(int x=-1;x<=1;x++){vec2 o=vec2(x,y),c=o+.5+.36*(vec2(h2(ip+o),h2(ip+o+7.3))*2.-1.)-fp;float d=dot(c,c);if(d<d1){d2=d1;d1=d;id=h2(ip+o+3.1);}else if(d<d2)d2=d;}ed=smoothstep(.02,.2,sqrt(d2)-sqrt(d1));}
  float big=ns(vW.xz*.045),mid=ns(vW.xz*.23+9.),fine=ns(vW.xz*1.1);diffuseColor.rgb*=mix(1.,(.5+.5*ed)*(.8+.4*id),nr);diffuseColor.rgb*=.68+.34*big+.3*mid;diffuseColor.rgb=mix(diffuseColor.rgb,vec3(.17,.135,.085),smoothstep(.55,.85,mid*.6+fine*.4)*.55);diffuseColor.rgb=mix(diffuseColor.rgb,vec3(.42,.34,.16),step(.93,ns(vW.xz*vec2(5.,1.6)))*.45*nr*smoothstep(.4,.7,mid));
  float pud=smoothstep(.83,.87,ns(vW.xz*.31+4.)*.7+mid*.3+u_wet*.24);diffuseColor.rgb=mix(diffuseColor.rgb,vec3(.17,.18,.18)*(1.-u_night*.8),pud*.75);`,
  flag: `float nr=smoothstep(170.,30.,length(vViewPosition));vec2 g=vW.xz*mat2(.86,.51,-.51,.86)*vec2(.95,1.5);g.x+=h2(vec2(floor(g.y),3.))*.9;vec2 f=abs(fract(g)-.5);float jn=smoothstep(.5,.44,max(f.x,f.y));diffuseColor.rgb*=mix(.92,(.55+.45*jn)*(.82+.34*h2(floor(g))),nr);diffuseColor.rgb*=.72+.42*ns(vW.xz*.3)+.12*ns(vW.xz*2.);`,
  dirt: `float a=ns(vW.xz*.35),b=ns(vW.xz*1.7),c=ns(vW.xz*6.);diffuseColor.rgb*=.6+.35*a+.25*b+.12*c;diffuseColor.rgb=mix(diffuseColor.rgb,vec3(.45,.36,.16),step(.86,ns(vW.xz*vec2(7.,2.)))*.5*smoothstep(150.,30.,length(vViewPosition)));`,
  grass: `diffuseColor.rgb=mix(diffuseColor.rgb,vec3(.20,.185,.10),.42);float a=ns(vW.xz*.06),b=ns(vW.xz*.4),c=ns(vW.xz*3.2);diffuseColor.rgb*=.62+.4*a+.3*b+.2*c;diffuseColor.rgb=mix(diffuseColor.rgb,vec3(.27,.22,.12),smoothstep(.58,.82,ns(vW.xz*.13+5.))*.6);`,
  wall: `float str=smoothstep(.5,.0,abs(fract(vW.y*.9)-.5))*0.;diffuseColor.rgb*=1.-.16*far*smoothstep(.45,.8,ns(vec2((vW.x+vW.z)*1.7,vW.y*.35)))-str;diffuseColor.rgb*=.87+.22*ns(vec2(vW.x+vW.z,vW.y*.6)*.45);`,
}

/** Rain darkening and snow cover, after every surface. */
export const SURFACE_TAIL = `diffuseColor.rgb*=1.-.35*u_wet*step(.2,wn.y);float sn=smoothstep(.25,.7,abs(wn.y))*u_snow;sn*=smoothstep(.0,.35,ns(vW.xz*.22)+u_snow-.55);diffuseColor.rgb=mix(diffuseColor.rgb,vec3(.86,.9,.95),clamp(sn,0.,.94));`

export const DOME_FRAGMENT = `${NOISE}${SKY}varying vec3 d;uniform vec3 fogc;uniform float time,fogd;void main(){vec3 n=normalize(d);vec3 c=sky(n);vec2 p=n.xz/(max(n.y,.02)+.18);float cl=ns(p*1.6+time*.006)*.55+ns(p*4.+time*.01)*.3+ns(p*9.)*.15;cl=smoothstep(.46,.8,cl)*smoothstep(.0,.2,n.y);c=mix(c,mix(hor*1.08+sunc*.12,zen,.25),cl*.75);
vec2 g=floor(p*150.);c+=step(.9965,h2(g))*night*smoothstep(.05,.3,n.y)*(1.-cl)*.9;c=mix(c,fogc,clamp(fogd*260.,0.,1.)*(1.-.4*max(n.y,0.)));gl_FragColor=vec4(c,1.);}`

export const WATER_FRAGMENT = `${NOISE}${SKY}varying vec3 w;uniform vec3 fogc;uniform float time,fogd;float H(vec2 p){return ns(p*.11+time*.22)*1.1+ns(p*.27-vec2(time*.35,time*.1))*.5+ns(p*.8+vec2(-time*.6,time*.5))*.16;}
void main(){vec3 v=cameraPosition-w;float L=length(v);v/=L;float e=.35+L*.002;float a=H(w.xz);vec3 n=normalize(vec3(a-H(w.xz+vec2(e,0.)),e*mix(3.2,9.,smoothstep(150.,1400.,L)),a-H(w.xz+vec2(0.,e))));vec3 r=reflect(-v,n);r.y=abs(r.y);float f=.04+.96*pow(1.-max(dot(n,v),0.),4.);vec3 deep=mix(vec3(.035,.10,.105),vec3(.006,.014,.024),night);vec3 c=mix(deep,sky(r),clamp(f,0.,.85));c=mix(c,fogc,1.-exp(-fogd*fogd*L*L));gl_FragColor=vec4(c,1.);}`

export const SMOKE = {
  vertex: `void main(){float t=fract(q.x+time*.045);vec3 p=position+vec3(t*t*26.+sin(t*9.+q.y*6.)*1.2,t*24.,t*9.);vec4 m=viewMatrix*vec4(p,1.);gl_Position=projectionMatrix*m;gl_PointSize=(2.+t*11.)*px/-m.z;a=smoothstep(0.,.12,t)*(1.-t)*.2*smoothstep(40.,130.,-m.z);}`,
  fragment: `uniform vec3 fogc,hor;void main(){float d=length(gl_PointCoord-.5)*2.;gl_FragColor=vec4(mix(hor,vec3(.55),.35)*.95,a*smoothstep(1.,.1,d));}`,
}

export const LAMP = {
  vertex: `uniform float night;void main(){vec4 m=viewMatrix*vec4(position,1.);gl_Position=projectionMatrix*m;gl_PointSize=max(9.*px/-m.z,2.);a=night*(.75+.25*sin(time*7.+q.x*40.)*sin(time*3.1+q.x*17.));}`,
  fragment: `void main(){float d=length(gl_PointCoord-.5)*2.;gl_FragColor=vec4(vec3(1.,.55,.18)*(pow(max(1.-d,0.),3.)*1.6+smoothstep(.22,.05,d)*2.),a);}`,
}

export const FLAKE = {
  vertex: `uniform float k,rain;uniform vec3 c;varying float rn;void main(){vec3 B=vec3(260.,150.,260.);vec3 p=position*B;p.y-=time*mix(7.+q.x*4.,85.,rain);p.x+=mix(sin(time*.6+q.y*30.)*3.+time*3.,time*9.,rain);p=mod(p-c,B)-B*.5+c;vec4 m=viewMatrix*vec4(p,1.);gl_Position=projectionMatrix*m;gl_PointSize=clamp(mix(.34,1.1,rain)*px/-m.z,1.2,26.);a=step(q.y,k)*mix(.85,.3,rain);rn=rain;}`,
  fragment: `uniform float night;varying float rn;void main(){vec2 p=gl_PointCoord-.5;float d=length(p)*2.;float s=mix(smoothstep(1.,.2,d),step(abs(p.x),.045),rn);gl_FragColor=vec4(vec3(.93,.96,1.)*mix(1.,.35,night),a*s);}`,
}

export const FULLSCREEN_VERTEX = `varying vec2 v;void main(){v=uv;gl_Position=vec4(position.xy,0.,1.);}`

/** Ambient occlusion from depth, in two radii: corners and lanes. */
export const AO_FRAGMENT = `varying vec2 v;uniform sampler2D z;uniform vec2 s,f;${DEPTH}
vec3 P(vec2 u){float d=D(u);return vec3((u*2.-1.)*f*d,-d);}
float occ(vec3 p,vec3 n,float R,float rot,float mx){float rad=min(R/(f.y*2.*-p.z),mx),o=0.;for(int i=0;i<14;i++){float a=(float(i)+.5)/14.,t=float(i)*2.39996+rot;vec2 u=v+vec2(cos(t)*f.y/f.x,sin(t))*rad*sqrt(a);vec3 w=P(u)-p;float l=dot(w,w);o+=max(dot(w,n)-.012*-p.z*.12-.05,0.)/(l+.02*R*R)*step(l,R*R*2.5);}return o*R/14.;}
void main(){vec3 p=P(v);if(-p.z>2600.){gl_FragColor=vec4(1.);return;}vec2 e=1./s;vec3 r=P(v+vec2(e.x,0.))-p,l=p-P(v-vec2(e.x,0.)),t=P(v+vec2(0.,e.y))-p,b=p-P(v-vec2(0.,e.y));vec3 n=normalize(cross(abs(r.z)<abs(l.z)?r:l,abs(t.z)<abs(b.z)?t:b));
float rot=fract(52.9829*fract(dot(floor(gl_FragCoord.xy),vec2(.06711,.00584))))*6.283;float a=occ(p,n,3.,rot,.12)*.55+occ(p,n,17.,rot+1.7,.22)*.8;gl_FragColor=vec4(vec3(clamp(1.-a,0.,1.)),1.);}`

/** Colour output, or a copperplate engraving when `eng` is 1. */
export const POST_FRAGMENT = `${NOISE}varying vec2 v;uniform sampler2D c,z,ao;uniform vec2 s,as;uniform float nt,fd;uniform float eng,dp;${DEPTH}
float AO(vec2 u,float d){float o=0.,w=0.;for(int y=0;y<4;y++)for(int x=0;x<4;x++){vec2 k=u+(vec2(x,y)-1.5)/as;float g=1./(.03+abs(D(k)-d)/d*8.);o+=texture2D(ao,k).r*g;w+=g;}o/=w;return mix(1.,o,exp(-pow(fd*d*1.2,2.)));}
float L(vec2 u){vec3 q=texture2D(c,u).rgb;q=q/(q+.55);return dot(q,vec3(.3,.59,.11));}
float ln(vec2 p,float a,float w,float g){vec2 r=vec2(cos(a),sin(a));float t=dot(p,vec2(-r.y,r.x))+ns(p*.018)*4.;t=abs(fract(t/g)-.5)*2.;return smoothstep(w-.22,w+.22,t);}
void main(){float dA=D(v),oc=AO(v,dA);vec3 cc=texture2D(c,v).rgb;float lum=max(cc.r,max(cc.g,cc.b));vec3 sh=mix(vec3(.10,.11,.16),vec3(1.),oc);gl_FragColor=vec4(cc*mix(sh,vec3(1.),smoothstep(1.1,2.2,lum)),1.);float q=dot(v-.5,v-.5);gl_FragColor.rgb*=1.-q*.55;
#include <tonemapping_fragment>
#include <colorspace_fragment>
if(eng>.001){vec2 p=v*s/dp,e=1./s*dp;float d=D(v),k=0.;k+=abs(D(v+vec2(e.x,0.))+D(v-vec2(e.x,0.))-2.*d);k+=abs(D(v+vec2(0.,e.y))+D(v-vec2(0.,e.y))-2.*d);float ed=smoothstep(.006,.03,k/d)*step(d,2500.);
float l=L(v)*mix(.45,1.,oc);float gx=L(v+vec2(e.x,0.))-L(v-vec2(e.x,0.)),gy=L(v+vec2(0.,e.y))-L(v-vec2(0.,e.y));ed=max(ed,smoothstep(.10,.28,length(vec2(gx,gy))));
float t=clamp((l-.05)*1.9+.17,0.,1.);float ink=ln(p,.62,.86-t*1.25,3.8);ink*=ln(p,-.75,.62-t*1.7,3.8);ink*=ln(p,0.03,.42-t*2.2,3.2);ink=mix(ink,1.,smoothstep(1500.,3200.,d)*.45);ink=min(ink,1.-ed);
vec3 pap=vec3(.925,.872,.755)*(.95+.07*ns(p*.03)+.05*ns(p*.9))*(1.-q*.32);vec3 o=mix(vec3(.15,.095,.06),pap,ink);gl_FragColor.rgb=mix(gl_FragColor.rgb,o,eng);}}`
