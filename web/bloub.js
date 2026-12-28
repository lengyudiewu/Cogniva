/*! @meowsora/bloub-core 3.0.0 • https://github.com/meowsora/bloub
MIT License

Copyright (c) 2026 Jérémy Perret
Copyright (c) 2026 MeowSora

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
 */
var ii=Object.defineProperty;var k=(t,e)=>()=>(t&&(e=t(t=0)),e);var Ze=(t,e)=>{for(var o in e)ii(t,o,{get:e[o],enumerable:!0})};var ee,oe,Ot,Y,U,et,Tt,q=k(()=>{ee=[.74,.68],oe=2,Ot=.3,Y=Math.PI*2,U=512,et=80,Tt=1.5});function X(t,e=0,o=1){return Math.min(Math.max(t,e),o)}function S(t,e,o){return t+(e-t)*o}function ne(t,e,o){return 1/(1+(t/e)**o)}function cn(t,e=1){return(t%e+e)%e}function Pt(t,e,o){return X((t-e)/(o-e))}function F(t,e,o){let n=Pt(t,e,o),r=Math.min(n,1-n),s=r**3*(10+r*(6*r-15));return n<=.5?s:1-s}function dt(t,e,o,n,r){return F(t,e,o)*(1-F(t,n,r))}function Z(t){return t*Math.PI/180}var z=k(()=>{});function bn(t,e,o,n){let r=t.createShader(o);if(!r)throw new Error("Unable to allocate a shader");try{if(t.shaderSource(r,n),t.compileShader(r),!t.getShaderParameter(r,t.COMPILE_STATUS))throw new Error(t.getShaderInfoLog(r)??"Shader compilation failed");t.attachShader(e,r)}finally{t.deleteShader(r)}}function Mi(t,e,o){let n=t.createProgram();if(!n)throw new Error("Unable to allocate a shader program");try{if(bn(t,n,t.VERTEX_SHADER,e),bn(t,n,t.FRAGMENT_SHADER,o),t.linkProgram(n),!t.getProgramParameter(n,t.LINK_STATUS))throw new Error(t.getProgramInfoLog(n)??"Shader linking failed")}catch(r){throw t.deleteProgram(n),r}return n}function nt(t,e,o){let n=Mi(t,e,o),r=new Map;function s(f){let i=r.get(f);return i===void 0&&(i=t.getUniformLocation(n,f),r.set(f,i)),i}function a(f,...i){let l=s(f),[u=0,d=0,p=0,E=0]=i;switch(i.length){case 1:t.uniform1f(l,u);break;case 2:t.uniform2f(l,u,d);break;case 3:t.uniform3f(l,u,d,p);break;default:t.uniform4f(l,u,d,p,E)}}function c(f,i,l){let u=s(`${f}[0]`);l===2?t.uniform2fv(u,i):t.uniform4fv(u,i)}return{use:()=>t.useProgram(n),set:a,setInt:(f,i)=>t.uniform1i(s(f),i),setArray:c,dispose:()=>t.deleteProgram(n)}}var Ct=k(()=>{});var rt,_t=k(()=>{rt=`#version 300 es

uniform vec4 model, view;
uniform vec4 bounds;
out vec2 p;

vec4 project(vec2 p) {
  vec2 world = mat2(model.xy, model.zw) * p + view.xy;

  return vec4(world * view.zw, 0.0, 1.0);
}

void main() {
  vec2 corner = vec2(gl_VertexID & 1, gl_VertexID >> 1) * 2.0 - 1.0;
  p = bounds.xy + corner * bounds.zw;
  gl_Position = project(p);
}
`});var ro,de,st,pe,It,Ft,Ee,xt,Gt,he,vt=k(()=>{ro=[2,4,4],de=ro.reduce((t,e)=>t+e,0),st=52,pe=1.34,It=1.6,Ft=.23,Ee=1.36,xt=255,Gt=128,he=xt-Gt});function co({stiffness:t,damping:e},o){let n=e/2,r=Math.sqrt(t-n*n),s=Math.exp(-n*o),a=s*Math.cos(r*o),c=s*Math.sin(r*o)/r;return{xx:a+n*c,xv:c,vx:-t*c,vv:a-n*c}}function so(t){return X(Math.round(t*he)+Gt,0,xt)}function rc({state:t,field:e},o,n,r,s,a,c){let f=co(Hi,o),i=co(ki,o),l=s*s+a*a,u=Math.sqrt(l),d=Math.min(1,u/(Mn+o*Vi)),p=$i*d/Math.sqrt(Mn**2+l),E=Xi*o/(1+Yi*u);for(let m=0;m<io;m++){let A=(m%st+.5)*Hn-It-n,T=(Math.floor(m/st)+.5)*Hn-It-r,h=m*kn,C=t[h+3],I=t[h+4],v=t[h+5];if(l>0){let _=X(-(A*s+T*a)/l),x=A+_*s,M=T+_*a,G=x*x+M*M;if(G<Ki){let N=Math.exp(-G*Zi)*E;C+=(s*p+x*d*Fn)*N,I+=(a*p+M*d*Fn)*N,v+=Qi*N*d}}let b=c>0?c*Math.exp(-(A*A+T*T)*ji):0,g=Gn*A*b,y=Gn*T*b,L=t[h]-g,R=t[h+1]-y,w=t[h+2]-b,P=X(g+L*f.xx+C*f.xv,-me,me),D=X(y+R*f.xx+I*f.xv,-me,me),B=b+w*i.xx+v*i.xv;t[h]=P,t[h+1]=D,t[h+2]=B,t[h+3]=X(L*f.vx+C*f.vv,-Ae,Ae),t[h+4]=X(R*f.vx+I*f.vv,-Ae,Ae),t[h+5]=w*i.vx+v*i.vv;let V=m*4;e[V]=so(P/Ft),e[V+1]=so(D/Ft),e[V+2]=so(B/Ee),e[V+3]=Math.round(xt*X(Math.sqrt(P*P+D*D)*Ji))}}function sc(){let t,e=null,o,n=-1/0,r=-1/0,s=0,a=0,c=0,f=0,i=yt;function l(d,p){let E=d.x+d.roll*tc,m=d.y,A=i.drift[0]+(s-E),T=i.drift[1]+(a-m);if(s=E,a=m,!p||!(A||T||c||f))return yt.drift;let h=co(Dn,p),C=X(A*h.xx+c*h.xv,-Te,Te),I=X(T*h.xx+f*h.xv,-Te,Te);return c=A*h.vx+c*h.vv,f=T*h.vx+f*h.vv,Math.abs(C)+Math.abs(I)+(Math.abs(c)+Math.abs(f))/Dn.damping<ec?(c=0,f=0,yt.drift):[C,I]}function u(d,p){if(d.still)return e=null,i;if(d.clock===o)return i;let E=o===void 0?oc:Math.min(d.clock-o,nc),m=l(p,o===void 0?0:E);o=d.clock;let A=d.contact,T=A?.x??0,h=A?.y??0,C=A&&e?T-e.x:0,I=A&&e?h-e.y:0,v=C*C+I*I,b=v>Ui&&v<zi;A?.pressed&&(r=o),e=A;let g=A?Math.max(0,1-(o-r)*qi):0;return o-n>=Bi&&(t=void 0),(g||b)&&(n=o,t??={state:new Float32Array(io*kn),field:new Uint8Array(io*4)}),t&&rc(t,b?Math.min(E,Wi):E,T,h,b?C:0,b?I:0,g),i=t||m!==yt.drift?{field:t?.field??null,drift:m}:yt,i}return u}function Un(){let t=new WeakMap;return(e,o)=>{let{owner:n,settings:r}=e;if(r.type!=="plush")throw new Error("Expected plush settings");if(!r.brush)return t.delete(n),yt;let s=t.get(n);return s||(s=sc(),t.set(n,s)),s(e,o)}}var Hi,ki,Dn,me,Ae,Ui,zi,Bi,Wi,qi,Mn,Vi,Xi,Yi,Ki,Zi,ji,$i,Qi,Fn,Ji,Gn,tc,Te,ec,oc,nc,kn,Hn,io,yt,zn=k(()=>{z();vt();Hi={stiffness:156,damping:17.5},ki={stiffness:545,damping:26},Dn={stiffness:205,damping:14},me=.21,Ae=2.9,Ui=1e-7,zi=1.15,Bi=1.2,Wi=.055,qi=7,Mn=.001,Vi=4.4,Xi=49,Yi=1.88,Ki=.27,Zi=23,ji=10.8,$i=1.25,Qi=.9,Fn=6.4,Ji=5.6,Gn=.63,tc=.8,Te=.38,ec=1e-4,oc=1/60,nc=2,kn=6,Hn=2*It/st,io=st*st,yt={field:null,drift:[0,0]}});function uc(t){return()=>(t=Math.imul(t,1664525)+1013904223>>>0,t/4294967296)}function Ce(t,e){let o=ic[e],n=e==="guard",r=uc(o.seed),s=new Float32Array(t*de),{sin:a,cos:c,sqrt:f}=Math,i=0;for(let l=0;l<t;l++){let u=n?(l+.5)*fc%1:(l+r())/t,d=u*(n?.235+.765*u:.46+.54*u),p=f(d),E=f(1-d),m=1-r(),A=m*Y,T=c(A)*E,h=a(A)*E,C=T+.063*a(3*T-4*h)+.019*c(15*h+6*T),I=-h+.054*c(5*T+h)+.018*a(11*T-12*h),v=.52*a(9*C-6*I)+.33*c(14*I+5*C)+.18*a(22*C+17*I),b=.62*c(32*C-15*I+3*v)+.38*a(51*I+23*C+2*v),g=a(83*C+17*I+4*b)*c(61*I-39*C)+.43*c(133*C+94*I),y=.74*b+.26*g,L=qn.flow*v+qn.tuft*y,R=Vn.flow*v+Vn.tuft*y,w=T*(.46+.54*E)+(.24+.48*v)*p,P=h*E*E+(1.22+.18*c(3*T))*p,D=n&&r()<Bn.chance,B=D?Bn:o,V=D?Wn.stray:Wn.regular,_=Math.atan2(P,w)-L-(r()-.5)*V,x=ao.tuft*y+ao.flow*v+(r()-.5)*ao.variation,G=(.068+.088*r()+.047*r())*(.766+.294*E*E)*(1+R)*B.length,N=(.00119+.00248*r())*B.width,O=Ht.flow*v+Ht.locks*b+Ht.wisps*g+Ht.loft*R+Ht.variation*(r()-.5),W=r(),K=r();s[i++]=T,s[i++]=h,s[i++]=G*c(_),s[i++]=G*a(_),s[i++]=x,s[i++]=W,s[i++]=cc+ac*O+lc*K**7,s[i++]=N,s[i++]=K,s[i++]=m}return s}var ic,Bn,cc,ac,lc,Wn,qn,Vn,ao,Ht,fc,Xn=k(()=>{q();vt();ic={underfur:{seed:562,length:.455,width:1.38},pile:{seed:8955,length:.93,width:1},guard:{seed:17348,length:1.11,width:.76}},Bn={chance:.035,length:1.34,width:.47},cc=.427,ac=.49,lc=.096,Wn={regular:.55,stray:1.28},qn={flow:.245,tuft:.14},Vn={flow:.05,tuft:.11},ao={tuft:.058,flow:.049,variation:.16},Ht={flow:.05,locks:.055,wisps:.024,loft:.38,variation:.333},fc=(Math.sqrt(5)-1)/2});function _e(t){let e=[];function o(){t.useProgram(null);for(let i of e.splice(0))i()}function n(i,l){if(!i)throw new Error("WebGL could not allocate a plush resource");return e.push(()=>l(i)),i}function r(i,l){return n(nt(t,i,l),u=>u.dispose())}function s(i,l,u,d=!1){let p=n(t.createTexture(),m=>t.deleteTexture(m));t.activeTexture(t.TEXTURE0),t.bindTexture(t.TEXTURE_2D,p);let E=u===t.RGBA32F?t.NEAREST:t.LINEAR;return t.texStorage2D(t.TEXTURE_2D,d?1+Math.floor(Math.log2(i)):1,u,i,l),t.texParameteri(t.TEXTURE_2D,t.TEXTURE_MIN_FILTER,d?t.LINEAR_MIPMAP_LINEAR:E),t.texParameteri(t.TEXTURE_2D,t.TEXTURE_MAG_FILTER,E),t.texParameteri(t.TEXTURE_2D,t.TEXTURE_WRAP_S,t.CLAMP_TO_EDGE),t.texParameteri(t.TEXTURE_2D,t.TEXTURE_WRAP_T,t.CLAMP_TO_EDGE),p}function a(){return n(t.createBuffer(),i=>t.deleteBuffer(i))}function c(){return n(t.createVertexArray(),i=>t.deleteVertexArray(i))}function f(){return n(t.createFramebuffer(),i=>t.deleteFramebuffer(i))}return{program:r,texture:s,buffer:a,array:c,target:f,dispose:o}}var lo=k(()=>{Ct()});var fo,$,Ie,Yn,ut=k(()=>{q();vt();fo=`
const vec2 LIGHT = vec2(-.55919, -.82904);
`,$=`#version 300 es
precision highp float;
precision highp int;
precision highp sampler2D;
const float TAU = ${Y};
const float BORDER = ${pe};
${fo}
float sat(float x) { return clamp(x, 0., 1.); }
`,Ie=`
const float MIN_RADIUS = 1e-5;
const float FIELD_EXTENT = ${It};
const float COMB_RANGE = ${Ft};
const float DENT_RANGE = ${Ee};
const float BYTE_MAX = ${xt}.;
const float FIELD_ZERO = ${Gt}.;
const float FIELD_SPAN = ${he}.;
uniform vec2 uScreen;
uniform vec4 uScene;
uniform vec2 uTurn;
uniform float uPixel;
uniform sampler2D uProfile;
uniform sampler2D uField;
uniform bool uContact;

mat2 rotation() {
  return mat2(uTurn.x, uTurn.y, -uTurn.y, uTurn.x);
}

vec2 world(vec2 p) {
  return uScene.xy + rotation() * (p * uScene.zw);
}

vec4 deformation(vec2 p) {
  if (!uContact) return vec4(0.);
  vec4 stamp = textureLod(uField, p / (2. * FIELD_EXTENT) + .5, 0.);
  return vec4((stamp.xyz * BYTE_MAX - FIELD_ZERO) * vec3(COMB_RANGE, COMB_RANGE, DENT_RANGE) / FIELD_SPAN, stamp.w);
}

vec4 profileAt(float turn) {
  int n = textureSize(uProfile, 0).x;
  float index = fract(turn) * float(n);
  int i = int(index);
  vec4 a = texelFetch(uProfile, ivec2(i & (n - 1), 0), 0);
  vec4 b = texelFetch(uProfile, ivec2((i + 1) & (n - 1), 0), 0);
  vec4 profile = mix(a, b, fract(index));
  profile.xz = max(vec2(MIN_RADIUS), profile.xz);
  return profile;
}
`,Yn=`
const float NAP_COVERAGE = .25;
const float NAP_BIAS = -1.03;
const vec2 PIXEL_RANGE = vec2(.045, .22);
const float PILE_RADIUS = 1.055;
const float EDGE_AA = .81;
const float MIN_ALPHA = .001;
uniform sampler2D uCoat;

vec4 coatAt(vec2 disk, float pixel, float compact) {
  vec4 texel = texture(uCoat, .5 + disk / (2. * BORDER), NAP_BIAS * compact);
  float r = length(disk);
  float aa = max(pixel, length(vec2(dFdx(r), dFdy(r)))) * EDGE_AA;
  float coverage = 1. - smoothstep(-aa, aa, r - PILE_RADIUS);
  float alpha = r < BORDER ? texel.a : 0.;
  float blend = mix(compact * NAP_COVERAGE, 1., smoothstep(PIXEL_RANGE.x, PIXEL_RANGE.y, pixel));
  return vec4(texel.rgb / max(texel.a, MIN_ALPHA), mix(alpha, coverage, blend));
}
`});var Kn,Zn=k(()=>{ut();Kn=$+`
const float BACKING_HEIGHT = .485;
const float EDGE_INSET = .07;
const float EDGE_OUTSET = .012;
in vec2 vPoint;
out vec4 frag;
void main() {
  float alpha = 1.-smoothstep(-EDGE_INSET, EDGE_OUTSET, length(vPoint*BORDER)-1.);
  frag = vec4(.5,.5,BACKING_HEIGHT,1.)*alpha;
}
`});var jn,$n=k(()=>{ut();jn=$+`
in vec4 vColor;
in float vEdge;
out vec4 frag;
void main() {
  float a = vColor.a * (1. - smoothstep(.48, 1.04, abs(vEdge)));
  frag = vec4(vColor.rgb * a, a);
}
`});var xe,uo=k(()=>{xe=`
layout(location = 0) in vec2 aRoot;
layout(location = 1) in vec4 aGuide;
layout(location = 2) in vec4 aTraits;
const float WAVE_FREQUENCY = 8.5;
const vec2 WAVE_AMPLITUDE = vec2(.024, .013);
const float TIP_FREQUENCY = 1.69;
const float BEND_LIMIT = .365;
const float TIP_TAPER = .84;
const float LOFT_GAIN = .165;
const float LOFT_WAVE = .025;
const float LOFT_FREQUENCY = 11.;
const float MIN_LENGTH = 1e-7;
uniform vec3 uGroom;
out float vEdge;
out vec4 vColor;

float section() {
  vEdge = (gl_VertexID & 1) == 0 ? -1. : 1.;
  return float(gl_VertexID >> 1) * uGroom.y;
}

float strand(float t, vec2 dir, float curvature, out vec2 path, out vec2 tangent) {
  vec2 across = vec2(dir.y, -dir.x) * curvature;
  float phase = aGuide.w * TAU;
  float phi = t * WAVE_FREQUENCY + phase;
  float arch = .5 * TAU * t;
  float tip = phi * TIP_FREQUENCY;
  float bend = aGuide.z * sin(arch) + WAVE_AMPLITUDE.x * (sin(phi) - sin(phase))
               + WAVE_AMPLITUDE.y * t * sin(tip);
  float turn = aGuide.z * .5 * TAU * cos(arch) + WAVE_AMPLITUDE.x * WAVE_FREQUENCY * cos(phi)
               + WAVE_AMPLITUDE.y * (sin(tip) + t * WAVE_FREQUENCY * TIP_FREQUENCY * cos(tip));
  float limit = 1. / (1. + abs(bend) / BEND_LIMIT);
  tangent = dir + across * turn * limit * limit;
  path = dir * t + across * bend * limit;
  return aTraits.x + LOFT_GAIN * t + LOFT_WAVE * sin(phase + t * LOFT_FREQUENCY);
}

float extrude(inout vec2 p, inout vec2 tangent, float t, float pixel) {
  tangent /= max(MIN_LENGTH, length(tangent));
  float width = aTraits.y * uGroom.x * (1. - TIP_TAPER * t * t);
  float span = max(width, pixel);
  p += vec2(-tangent.y, tangent.x) * span * vEdge;
  return width / span;
}

vec2 axis(vec2 n) {
  return vec2(n.x * n.x - n.y * n.y, 2. * n.x * n.y);
}
`});var Qn,Jn=k(()=>{ut();uo();Qn=$+xe+`
const vec2 OPACITY = vec2(.92, .29);
uniform float uTexel;
void main() {
  float t = section();
  vec2 p, tangent;
  float loft = strand(t, aGuide.xy, 1., p, tangent);
  float coverage = extrude(p, tangent, t, uTexel);
  vColor = vec4(axis(tangent) * .5 + .5, sat(loft), (OPACITY.x - OPACITY.y * t * t) * coverage);
  gl_Position = vec4((aRoot + p) / BORDER, 0., 1.);
}
`});var ve,po=k(()=>{ut();ve=$+`
out vec2 vPoint;
void main() {
  vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
  vPoint = p * 2. - 1.;
  gl_Position = vec4(vPoint, 0., 1.);
}
`});function sr(t,e,o){let n=o.texture(kt,kt,t.RGBA8,!0),r=o.array(),s=o.buffer();function a(u,d,p,E){t.bindVertexArray(r),u.set("uGroom",E,1/p,d),t.drawArraysInstanced(t.TRIANGLE_STRIP,0,2*(p+1),Math.ceil(d))}t.bindVertexArray(r),t.bindBuffer(t.ARRAY_BUFFER,s);let c=Float32Array.BYTES_PER_ELEMENT,f=0;for(let[u,d]of ro.entries())t.enableVertexAttribArray(u),t.vertexAttribPointer(u,d,t.FLOAT,!1,de*c,f),f+=d*c,t.vertexAttribDivisor(u,1);let i=_e(t);try{let u=i.program(ve,Kn),d=i.program(Qn,jn);if(e.bind(),t.bindFramebuffer(t.FRAMEBUFFER,i.target()),t.framebufferTexture2D(t.FRAMEBUFFER,t.COLOR_ATTACHMENT0,t.TEXTURE_2D,n,0),t.checkFramebufferStatus(t.FRAMEBUFFER)!==t.FRAMEBUFFER_COMPLETE)throw new Error("Incomplete plush framebuffer");t.viewport(0,0,kt,kt),t.clear(t.COLOR_BUFFER_BIT),u.use(),t.drawArrays(t.TRIANGLES,0,3),d.use(),d.set("uTexel",2*pe/kt),t.bufferData(t.ARRAY_BUFFER,Ce(tr,"underfur"),t.STATIC_DRAW),a(d,tr,nr,rr),t.bufferData(t.ARRAY_BUFFER,Ce(er,"pile"),t.STATIC_DRAW),a(d,er,nr,rr),t.bindFramebuffer(t.FRAMEBUFFER,null),t.generateMipmap(t.TEXTURE_2D),t.bufferData(t.ARRAY_BUFFER,Ce(or,"guard"),t.STATIC_DRAW)}finally{t.bindFramebuffer(t.FRAMEBUFFER,null),t.viewport(0,0,t.drawingBufferWidth,t.drawingBufferHeight),t.bindBuffer(t.ARRAY_BUFFER,null),e.bind(),i.dispose()}function l(u,d,p){if(d<=ho)return;let m=X(d/Ec)**S(hc,1,p),A=or*m*F(d,ho,2*ho),T=mc*3.05/(Ac*d),h=(pc**Eo+T**Eo)**(1/Eo);a(u,A,dc,h)}return{texture:n,drawGuards:l}}var kt,tr,er,or,nr,dc,rr,pc,Ec,hc,mc,Eo,Ac,ho,ir=k(()=>{z();vt();Xn();lo();Zn();$n();Jn();po();kt=832,tr=9664,er=20536,or=10800,nr=5,dc=8,rr=1.59,pc=1.1,Ec=880,hc=1.36,mc=.45,Eo=4,Ac=.00185,ho=18});function Bt(t){return(t+U)%U}function mo(t,e){let o=0;for(let n=-Ut;n<=Ut;n++)o+=t[Bt(n)];for(let n=0;n<U;n++)e[n]=o/Tc,o+=t[Bt(n+Ut+1)]-t[Bt(n-Ut)]}function xc(t,e,o){for(let n=0;n<U;n++){let r=e[n],s=e[Bt(n-1)],a=e[Bt(n+1)],c=(a-s)/(2*zt),f=(a+s-2*r)/(zt*zt),i=r*r+c*c,l=Math.max(0,r*f-i-c*c);o[4*n]=t[n],o[4*n+1]=c,o[4*n+2]=r,o[4*n+3]=l>0?l/(l+Cc*i*Math.sqrt(i)):0}}function cr(t){let e=new Float32Array(U*4),o=new Float64Array(U),n=new Float64Array(U),r;return function(a,c){r!==a&&(mo(a,o),mo(o,n),mo(n,o),xc(a,o,e),t.texSubImage2D(t.TEXTURE_2D,0,0,0,U,1,t.RGBA,t.FLOAT,e),r=a);let f=Math.sin(c.roll)*c.scaleX,i=Math.cos(c.roll)*c.scaleY,l=0;for(let u=0;u<U;u++)l=Math.max(l,a[u]*(_c[u]*f+Ic[u]*i));return l}}var zt,Ut,Tc,Cc,_c,Ic,ar=k(()=>{q();zt=Y/U,Ut=10,Tc=2*Ut+1,Cc=4,_c=Float32Array.from({length:U},(t,e)=>Math.cos(e*zt)),Ic=Float32Array.from({length:U},(t,e)=>Math.sin(e*zt))});var ye,Ao=k(()=>{ye=`
const vec3 KEY = normalize(vec3(LIGHT, 1.12));
const float WRAP = .48;
const float MID_LIGHT = .639;
const float MID_HEIGHT = .525;
const vec2 BODY_CONTRAST = vec2(1.185, .896);
const vec2 SHEEN = vec2(.073, .039);

const vec3 LUMA = vec3(.2126, .7152, .0722);
const vec2 DARK_RANGE = vec2(-.06, .42);
const float LIGHT_GAIN = .37;
const float MIN_LIGHT_GAIN = .24;
const float HIGHLIGHT_RANGE = .46;
const float TONE_RESERVE = .06;
const float SHOULDER = .12;
const float SPREAD_START = .6;
const float CONTRAST_GAIN = .30;
const float SHADOW_START = .87;
const vec2 SHADOW_CHROMA = vec2(1.7, .8);
const float RECOVERY_BASE = .4;
const float RECOVERY_GAIN = 3.;
const float RECOVERY_LIMIT = .95;
const float CUBIC_WEIGHT = .7;
const float EPSILON = 1e-6;
uniform vec3 uColor;
uniform float uTime;
uniform vec2 uDrift;
uniform float uCompact;
const vec3 HALF_VECTOR = normalize(KEY + vec3(0., 0., 1.));
const vec3 FILL = normalize(vec3(-LIGHT, -.16));
const float GLOSS_POWER = 12.;
const float RIM_POWER = 2.4;
const float RIM_BASE = .44;
const vec2 FIBER_CONTRAST = vec2(1.78, 1.6);
const vec2 RIM_LIGHT = vec2(.44, .32);
const float COMB_SHADE = .025;
const float DENT_SHADE = .09;
const float DENT_SCATTER = .24;
const float RIM_SOFTNESS = .09;
const float CROWN_HEIGHT = 1.26;
const vec2 OCCLUSION = vec2(.209, .125);
const float DRIFT_GAIN = .095;
const vec2 WIND = vec2(.004, .003);
const vec3 WIND_RATE = vec3(2.3, 1.7, 2.1);
const vec3 WIND_PHASE = vec3(-4., -8., 9.);

float wrappedLight(vec3 normal) {
  return sat((dot(normal, KEY) + WRAP) / (1. + WRAP));
}

float rollOff(float delta, float span) {
  return delta * span * inversesqrt(max(EPSILON, span * span + delta * delta));
}

float fiberTone(float luma, float white, float light, float detail) {
  float center = max(TONE_RESERVE, luma - TONE_RESERVE * white * white * white * white);
  float gain = max(MIN_LIGHT_GAIN, LIGHT_GAIN * smoothstep(DARK_RANGE.x, DARK_RANGE.y, luma));
  float span = light > 0. ? HIGHLIGHT_RANGE * (1. - center) : center;
  float tone = center + rollOff(gain * light, span) + gain * detail;
  float mid = clamp(tone, SHOULDER, 1. - SHOULDER);
  return mid + rollOff(tone - mid, SHOULDER);
}

vec3 dyeFiber(vec3 color, float light, float detail) {
  float luma = dot(color, LUMA);
  float low = min(min(color.r, color.g), color.b);
  float high = max(max(color.r, color.g), color.b);
  float weight = smoothstep(SPREAD_START, 1., high - low);
  float contrast = 1. + CONTRAST_GAIN * weight;
  float tone = fiberTone(luma, low, light * contrast, detail * contrast);

  float shadow = max(0., luma - tone) * smoothstep(SHADOW_START, 1., high);
  float chroma = 1. + mix(SHADOW_CHROMA.x, SHADOW_CHROMA.y, weight) * shadow;
  float limit = min(tone / max(luma - low, EPSILON), (1. - tone) / max(high - luma, EPSILON));
  vec3 rgb = tone + (color - luma) * min(chroma, limit);

  float room = dot(LUMA, color * (1. - color));
  float recovery = weight * min(RECOVERY_LIMIT, RECOVERY_BASE + RECOVERY_GAIN * room);
  vec3 axis = clamp(2. * color - luma - .5 * (high + low), -1., 1.);
  vec3 bend = mix(axis, axis * axis * axis, CUBIC_WEIGHT);
  return rgb + recovery * bend * rgb * (1. - rgb);
}

vec2 shift(vec2 p) {
  vec3 phase = uTime * WIND_RATE + p.yyx * WIND_PHASE;
  float r = min(1., dot(p, p));
  vec2 wind = vec2(WIND.x * sin(phase.x) + WIND.y * sin(phase.y),
                   -WIND.x * cos(phase.z));
  return (wind + uDrift * DRIFT_GAIN) * r;
}

float optical(vec2 weights) {
  return mix(weights.x, weights.y, uCompact);
}

vec4 volume(vec2 p, vec4 profile) {
  float radius = profile.z;
  float r2 = dot(p, p);
  float q = sat(r2 / (radius * radius));
  float d = mix(1., radius * radius, q);
  vec2 slope = p + vec2(p.y, -p.x) * (q * profile.y / radius);
  float z = sqrt((1. - q) * d * d * d + RIM_SOFTNESS * r2);
  return vec4(normalize(vec3(CROWN_HEIGHT * slope, z)), profile.w * q * (2. - q));
}

vec3 lit(vec4 surface, vec2 tangent, float height, float thin, vec2 touch) {
  mat2 turn = rotation();
  vec2 slope = surface.xy * (sqrt(uScene.z * uScene.w) / uScene.zw);
  vec3 normal = normalize(vec3(turn * slope, surface.z));
  float broad = wrappedLight(normal) - MID_LIGHT;
  float rim = pow(sat(1. - normal.z), RIM_POWER);
  float back = sat(dot(normal, FILL));
  float nh = dot(HALF_VECTOR, normal);
  vec2 h = transpose(turn) * (HALF_VECTOR.xy - normal.xy * ((nh + HALF_VECTOR.z) / (1. + normal.z)));
  vec2 angle = vec2(h.x * h.x - h.y * h.y, 2. * h.x * h.y);
  float parallel2 = .5 * (dot(h, h) + dot(tangent, angle));
  float glint = pow(sat(1. - parallel2), GLOSS_POWER) * sat(nh) * sat(nh);

  float relief = (height - MID_HEIGHT) * (1. - DENT_SCATTER * touch.x);
  float shade = optical(OCCLUSION) * surface.w + DENT_SHADE * touch.x + COMB_SHADE * touch.y;
  float scatter = mix(RIM_BASE, 1., back) * (rim + thin * (1. - uCompact));
  float light = broad * optical(BODY_CONTRAST) - shade;
  light += glint * optical(SHEEN) + scatter * optical(RIM_LIGHT);
  return dyeFiber(uColor, light, relief * optical(FIBER_CONTRAST));
}
`});var lr,fr=k(()=>{ut();Ao();lr=$+Ie+Yn+ye+`
const float PRESS_LIGHT = .115;
const float DARK_PRESS_LIMIT = .26;
const float PRESS_SHEEN = .21;
const vec2 PRESS_SLOPE = vec2(.035, .4);
const vec2 PRESS_LOFT = vec2(.4, .61);
const float DENT_STEP = .065;
const float DENT_SLOPE = 1.11;
const float DENT_PRESS = .049;
const float COMB_TILT = .23;
const float COMB_GAIN = .48;
const float MIN_LOFT_RADIUS = .0284;
const float TUFT_GAIN = .18;
const float TUFT_SLOPE = .50;
const float LIGHT_REACH = .044;
const float CAVITY_SHADE = .34;
const vec3 SHADOW_TINT = vec3(.135, .081, .065);
const vec3 CONTACT = vec3(5.4, 140., .188);
const vec3 AMBIENT = vec3(2.15, 45., .119);
uniform vec4 uShadow;
in vec2 vPoint;
out vec4 frag;

vec4 ground(vec2 screen) {
  if (uShadow.w <= 0.) return vec4(0.);
  vec2 q = (screen - uShadow.xy) / uShadow.z;
  float contact = CONTACT.z * exp(-dot(q * q, CONTACT.xy));
  float ambient = AMBIENT.z * exp(-dot(q * q, AMBIENT.xy));
  return vec4(SHADOW_TINT, 1.) * ((ambient + contact) * uShadow.w);
}

vec2 relief(vec2 disk, float height) {
  vec2 uv = .5 + disk / (2. * BORDER);
  float texels = float(textureSize(uCoat, 0).x) / (2. * BORDER);
  float lod = log2(max(uPixel, MIN_LOFT_RADIUS) * texels);
  vec2 offset = transpose(rotation()) * LIGHT * (LIGHT_REACH / (2. * BORDER));
  vec4 local = textureLod(uCoat, uv, lod);
  vec4 ahead = textureLod(uCoat, uv + offset, lod);
  float loft = local.b / max(MIN_ALPHA, local.a);
  float slope = loft * ahead.a - ahead.b;
  float cavity = max(0., loft - height);
  float raised = height + TUFT_GAIN * (height - loft) - cavity * CAVITY_SHADE + slope * TUFT_SLOPE;
  return vec2(raised, 1. - local.a);
}

void main() {
  vec2 screen = vPoint * uScreen;
  mat2 inverseTurn = transpose(rotation());
  vec2 p = inverseTurn * (screen - uScene.xy) / uScene.zw;
  vec4 stamp = deformation(screen);
  vec2 bend = inverseTurn * stamp.xy;
  vec2 material = p - shift(p) - COMB_GAIN * bend + p * stamp.z * DENT_PRESS;
  vec4 profile = profileAt(atan(material.y, material.x + 1e-8) / TAU);
  vec2 disk = material / mix(1., profile.x, sat(length(material) / profile.x));
  vec4 silk = coatAt(disk, uPixel / profile.x, uCompact);
  vec4 coat = vec4(0.);
  if (silk.a > MIN_ALPHA) {
    vec2 tuft = relief(disk, silk.b);
    vec4 surface = volume(material, profile);
    float sheen = 0.;
    if (uContact) {
      vec2 h = vec2(DENT_STEP, 0.);
      vec2 dent = vec2(deformation(screen + h).z - deformation(screen - h).z,
                       deformation(screen + h.yx).z - deformation(screen - h.yx).z) * DENT_SLOPE;
      surface.xy += inverseTurn * dent - COMB_TILT * bend;
      float facing = max(0., dot(dent, LIGHT));
      float peak = max(uColor.r, max(uColor.g, uColor.b));
      float dark = 1. - smoothstep(0., DARK_PRESS_LIMIT, peak);
      float ridge = smoothstep(PRESS_SLOPE.x, PRESS_SLOPE.y, facing);
      sheen = PRESS_SHEEN * dark * ridge * smoothstep(PRESS_LOFT.x, PRESS_LOFT.y, tuft.x);
      tuft.x += PRESS_LIGHT * facing;
    }
    vec3 rgb = lit(surface, silk.rg * 2. - 1., tuft.x, tuft.y, stamp.zw);
    coat = vec4(mix(rgb, vec3(1.), sheen) * silk.a, silk.a);
  }
  frag = coat + ground(screen) * (1. - coat.a);
}
`});var Wt,ur,Se=k(()=>{q();Wt=`#version 300 es
precision highp float;

const int MAX_PATH_POINTS = ${et};
const float ANTIALIAS_HALF_WIDTH = 0.69;
const float MIN_PIXEL_WIDTH = 1e-6;
const float MIN_NORMAL_LENGTH = 1e-6;
const float MIN_EDGE_SQUARED = 1e-12;
const float MAX_DISTANCE_SQUARED = 1e8;

in vec2 p;
uniform vec2 points[MAX_PATH_POINTS];
uniform float count;
uniform vec3 tint;
out vec4 result;

float distanceToPath(vec2 position, out vec2 normal) {
  bool inside = false;
  int n = int(count);
  vec2 a = points[n - 1];
  float nearest = MAX_DISTANCE_SQUARED;
  vec2 delta = vec2(0.0);

  for (int i = 0; i < n; i++) {
    vec2 b = points[i];
    vec2 edge = b - a;
    vec2 q = position - a;
    float along = clamp(dot(q, edge) / max(dot(edge, edge), MIN_EDGE_SQUARED), 0.0, 1.0);
    vec2 offset = q - edge * along;
    float squared = dot(offset, offset);
    if (squared < nearest) {
      nearest = squared;
      delta = offset;
    }

    if ((a.y > position.y) != (b.y > position.y) && q.x < edge.x * q.y / edge.y) {
      inside = !inside;
    }
    a = b;
  }

  float dist = sqrt(nearest);
  float signedDistance = inside ? -dist : dist;
  normal = dist > MIN_NORMAL_LENGTH ? delta / dist : vec2(1.0, 0.0);
  return signedDistance;
}

float distanceToPath(out vec2 normal) {
  return distanceToPath(p, normal);
}
`,ur=Wt+`
void main() {
  vec2 normal;
  float signedDistance = distanceToPath(normal);
  float pixel = length(vec2(dot(normal, dFdx(p)), dot(normal, dFdy(p))));
  float w = ANTIALIAS_HALF_WIDTH * max(pixel, MIN_PIXEL_WIDTH);
  result = vec4(tint, 1.) * (1.0 - smoothstep(-w, w, signedDistance));
}
`});var dr,pr=k(()=>{Se();ut();dr=Wt+fo+`
const vec3 HASH_SCALE = vec3(.1031, .1030, .0973);
const float HASH_OFFSET = 33.33;
const float TUFT_SCALE = .28;
const vec2 GRAIN_STRETCH = vec2(1., .62);
const vec2 CROSS_STRETCH = vec2(.94, .59);
const vec2 TUFT_SHIFT = vec2(1.7, 1.3);
const float CROSS_GAIN = .63;
const vec2 CONTACT_WIDTH = vec2(.025, .072);
const vec2 CONTACT_DEPTH = vec2(.10, .225);
const float MIN_CONTACT_PX = 1.5;
const float NAP_CONTACT = .12;
const vec2 BEVEL_LIGHT = vec2(.051, .044);
const float FELT_BEVEL = .042;
const float EDGE_SOFTNESS = 1.12;
const float ICON_SOFTNESS = .652;
const vec2 THIN_EYE = vec2(.008, .044);
const float GRAIN_INSET = 1.65;
const float GRAIN_SCALE = 177.;
const float GRAIN_GAIN = .075;
const vec2 FELT_SIZE = vec2(.28, .32);
const vec2 LEFT_SEED = vec2(13.71, 37.83);
const vec2 RIGHT_SEED = vec2(79.17, 11.59);
const vec2 GRAIN_FOOTPRINT = vec2(.77, 1.78);
const vec2 STITCH_WIDTH = vec2(1., 2.4);
const float STITCH_WEIGHT = .18;
uniform vec4 uFeltPose;
uniform vec4 uFeltBasis;
uniform vec4 uFeltArc;
uniform int uEyeIndex;
uniform float uCompact;

float hash(vec2 p) {
  vec3 h = fract(p.xyx * HASH_SCALE);
  h += dot(h, h.yzx + HASH_OFFSET);
  return fract((h.x + h.y) * h.z);
}

float noise(vec2 p) {
  vec2 i = floor(p), f = fract(p);
  f = f * f * (3. - 2. * f);
  return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x),
             mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y);
}

vec2 feltUV() {
  vec4 arc = uFeltArc;
  vec2 q = mat2(uFeltBasis.xy, uFeltBasis.zw) * (p - uFeltPose.xy);
  if (arc.w != 0.) {
    q.y += arc.x;
    float angle = atan(q.x * arc.z, 1. - q.y * arc.z);
    float t = clamp(angle / arc.w, -1., 1.);
    vec2 tangent = vec2(cos(t * arc.w), sin(t * arc.w));
    vec2 center = vec2(1., tangent.y / (1. + tangent.x)) * (tangent.y / arc.z);
    vec2 delta = q - center;
    q = vec2(t * arc.y + dot(delta, tangent), dot(delta, vec2(-tangent.y, tangent.x)));
  }
  vec2 seed = uEyeIndex == 0 ? LEFT_SEED : RIGHT_SEED;
  return q / uFeltPose.zw * FELT_SIZE * GRAIN_SCALE + seed;
}

void main() {
  vec2 direction;
  float edge = distanceToPath(direction);
  vec2 outward = edge < 0. ? -direction : direction;
  vec2 gradient = vec2(dot(outward, dFdx(p)), dot(outward, dFdy(p)));
  float pixel = max(length(gradient), MIN_PIXEL_WIDTH);
  float aa = mix(EDGE_SOFTNESS, ICON_SOFTNESS, smoothstep(THIN_EYE.x, THIN_EYE.y, pixel)) * pixel;
  float widthPx = min(uFeltPose.z, uFeltPose.w) / pixel;
  float resolved = smoothstep(STITCH_WIDTH.x, STITCH_WIDTH.y, widthPx);
  float stitch = STITCH_WEIGHT * (1. - resolved);
  float coverage = 1. - smoothstep(-aa, aa, edge - stitch * pixel);

  float facing = dot(gradient / pixel, vec2(LIGHT.x, -LIGHT.y));
  float away = .5 - .5 * facing;
  float width = mix(CONTACT_WIDTH.x, CONTACT_WIDTH.y, away);
  float depth = mix(CONTACT_DEPTH.x, CONTACT_DEPTH.y, away) * (1. + uCompact * NAP_CONTACT);
  float spread = max(width, MIN_CONTACT_PX * pixel);
  float shadow = depth * (1. - smoothstep(0., spread, edge));

  vec2 uv = feltUV();
  float footprint = max(length(dFdx(uv)), length(dFdy(uv)));
  float detail = 1. - smoothstep(GRAIN_FOOTPRINT.x, GRAIN_FOOTPRINT.y, footprint);
  float grain = 0.;
  if (detail > 0. && edge < 0.) {
    float tuft = noise(uv * TUFT_SCALE);
    grain = noise(uv * GRAIN_STRETCH + tuft * TUFT_SHIFT.x) - .5;
    grain += CROSS_GAIN * (noise(uv.yx * CROSS_STRETCH - tuft * TUFT_SHIFT.y) - .5);
    grain *= smoothstep(0., GRAIN_INSET * aa, -edge);
  }
  float bevel = smoothstep(-FELT_BEVEL, 0., edge);
  float relief = (BEVEL_LIGHT.x * facing - BEVEL_LIGHT.y) * bevel;
  vec3 thread = tint + resolved * relief + detail * GRAIN_GAIN * grain;
  float alpha = coverage + shadow * (1. - coverage);
  result = vec4(clamp(thread, 0., 1.) * coverage, alpha);
}
`});var Er,hr=k(()=>{ut();Er=$+`
const vec2 EDGE_FADE = vec2(.32, 1.04);
in vec4 vColor;
in float vEdge;
out vec4 frag;
void main(){
  float alpha = vColor.a * (1.-smoothstep(EDGE_FADE.x, EDGE_FADE.y, abs(vEdge)));
  frag = vec4(vColor.rgb * alpha, alpha);
}
`});var mr,Ar=k(()=>{ut();uo();Ao();mr=$+Ie+ye+xe+`
const vec2 NAP_GUIDE = vec2(.72, 1.28);
const vec2 CURVATURE = vec2(1.12, .74);
const float SURFACE_TURN = .84;
const float PIXEL_PAD = .9;
const vec2 FLEX = vec2(.52, .73);
const float FLUTTER = .0055;
const vec2 FLUTTER_RATE = vec2(1.24, 1.17);
const vec2 FLUTTER_PHASE = vec2(3., 4.);
const vec2 PUFF_PHASE = vec2(2.45, .73);
const float PUFF = .007;
const vec2 DRAG = vec2(.29, .17);
const float ROOT_COMB = .23;
const vec2 TIP_FLEX = vec2(.25, 1.35);
const vec2 TIP_COMB = vec2(.85, .31);
const float PRESS_RETRACTION = .29;
const float PRESS_INSET = .036;
const float TIP_LOFT = .047;
const float TIP_SCATTER = .37;
const float TIP_ALPHA = .29;
const vec2 OPACITY = vec2(.35, .48);
const float DENSITY_FADE = .12;

void main() {
  float t = section();
  vec4 profile = profileAt(aTraits.w);
  vec2 base = aRoot * (profile.x / mix(profile.x, 1., length(aRoot)));
  vec4 surface = volume(base, profile);
  vec2 dir = aGuide.xy + (surface.xy - aRoot) * (length(aGuide.xy) * SURFACE_TURN);
  vec2 across = vec2(dir.y, -dir.x);
  dir = mix(dir, dir * NAP_GUIDE.x + across * (aGuide.w - .5) * NAP_GUIDE.y, uCompact);
  vec2 p, tangent;
  float loft = strand(t, dir, optical(CURVATURE), p, tangent);

  vec4 touch = deformation(world(base + shift(base)));
  vec2 comb = transpose(rotation()) * touch.xy;
  float flex = FLEX.x + FLEX.y * aTraits.z;
  float beat = uTime * (FLUTTER_RATE.x + aTraits.z) + aGuide.w * TAU;
  vec2 flutter = vec2(sin(beat - base.y * FLUTTER_PHASE.x),
                      -cos(beat * FLUTTER_RATE.y + base.x * FLUTTER_PHASE.y)) * FLUTTER;
  vec2 puff = surface.xy * (PUFF * sin(uTime * PUFF_PHASE.x - PUFF_PHASE.y * t));
  vec2 loose = (uDrift * (DRAG.x + DRAG.y * t) + flutter + puff) * flex;
  vec2 tip = comb * (TIP_COMB.x + TIP_COMB.y * aGuide.w) - dir * (PRESS_RETRACTION * touch.z);
  tip *= min(TIP_FLEX.y, flex + TIP_FLEX.x);
  p += base + shift(base + p) + ROOT_COMB * comb + tip * t + loose * t * t - surface.xy * PRESS_INSET * touch.z;
  tangent += tip + loose * 2. * t;
  float coverage = extrude(p, tangent, t, uPixel * PIXEL_PAD);

  vec3 rgb = lit(surface, axis(tangent), loft + TIP_LOFT * t, t * TIP_SCATTER, touch.zw);
  float opacity = (OPACITY.x + OPACITY.y * aTraits.z) * (1. - TIP_ALPHA * t * t);
  float visible = smoothstep(0., max(1., DENSITY_FADE * uGroom.z), uGroom.z - float(gl_InstanceID));
  vColor = vec4(rgb, opacity * coverage * visible);
  gl_Position = vec4(world(p) / uScreen, 0., 1.);
}
`});var Ir={};Ze(Ir,{createPlush:()=>bc});function Nc(t,e,o){let{x:n,y:r,width:s,height:a,matrix:c,points:f}=e,[i,l,u,d]=c,p=i*d-l*u,E=Math.abs(p)>Number.EPSILON?1/p:0;t.set("uFeltBasis",d*E,-l*E,-u*E,i*E),t.set("uFeltPose",n,r,s,a),t.setInt("uEyeIndex",o);let m=f[0],A=f[Math.floor(f.length/2)],T=((m.x+A.x-2*n)*l-(m.y+A.y-2*r)*i)*E,h=(s-a)/2,C=h>0&&Math.abs(T)>Rc,I=C?2*Math.atan(T/h):0,v=C?2*T/(h*h+T*T):0;t.set("uFeltArc",T/2,h,v,I)}function bc(t,e){let o=_e(t);try{return wc(t,e,o)}catch(n){throw o.dispose(),n}}function wc(t,e,o){let n=o.program(rt,dr),r=o.program(ve,lr),s=o.program(mr,Er),a=o.texture(U,1,t.RGBA32F),c=o.texture(st,st,t.RGBA8),f=sr(t,e,o),i=cr(t),l=Un();function u(E,m){t.activeTexture(t.TEXTURE0+E),t.bindTexture(t.TEXTURE_2D,m)}function d(E,m,A,T){let{transform:h,eyes:C}=E;if(!C.length)return;let I=Math.max(vc,2*A/Math.min(h.scaleX,h.scaleY));e.place(n,h,A),n.set("uCompact",T);for(let[v,b]of C.entries())e.uploadPath(n,b.points,I),Nc(n,b,v),n.set("tint",...m.eyes),t.drawArrays(t.TRIANGLE_STRIP,0,4)}function p(E,m,A,T){let{clock:h}=T,{transform:C}=E,I=Math.sqrt(C.scaleX*C.scaleY),v=3.05*I/A,b=C.scaleX*To,g=C.scaleY*To,y=A/Math.min(b,g),L=l(T,C),R=ne(T.size*I,gc,Lc);u(0,f.texture),u(1,a);let w=i(E.body.radii,C);u(2,c),L.field&&t.texSubImage2D(t.TEXTURE_2D,0,0,0,st,st,t.RGBA,t.UNSIGNED_BYTE,L.field);function P(D){D.use(),D.setInt("uProfile",1),D.setInt("uField",2),D.setInt("uContact",L.field?1:0),D.set("uScreen",t.drawingBufferWidth*A/2,-t.drawingBufferHeight*A/2),D.set("uScene",C.x,C.y,b,g),D.set("uTurn",Math.cos(C.roll),Math.sin(C.roll)),D.set("uTime",h),D.set("uDrift",...L.drift),D.set("uPixel",y),D.set("uCompact",R),D.set("uColor",...m.body)}P(r),r.setInt("uCoat",0),r.set("uShadow",C.x,C.y+w*To+yc*g,b,Sc*(1-R)*X(g)),t.drawArrays(t.TRIANGLES,0,3),P(s),f.drawGuards(s,v,R),t.activeTexture(t.TEXTURE0),e.bind(),d(E,m,A,R)}return{drawBody:p,dispose:o.dispose}}var vc,To,yc,Sc,Rc,Cr,_r,Tr,gc,Lc,xr=k(()=>{q();z();_t();zn();ir();vt();ar();lo();fr();pr();hr();Ar();po();vc=.08,To=.905,yc=.165,Sc=.43,Rc=1e-6,Cr=220,_r=560,Tr=.9,gc=Math.sqrt(Cr*_r),Lc=2*Math.log(Tr/(1-Tr))/Math.log(_r/Cr)});function Re(t,e,o,n,r,s){let{transform:a,body:c}=o,f={...a,scaleX:a.scaleX*s,scaleY:a.scaleY*s},i=r/Math.min(f.scaleX,f.scaleY),l=Math.max(...c.radii)+Oc+Tt*i;return t.place(e,f,r),e.set("bounds",0,0,l,l),e.setArray("radii",c.radii,4),e.set("uColor",...n),e.set("uPixel",i),{pose:f,localPixel:i}}var Oc,Co=k(()=>{q();Oc=.28});var ge,_o=k(()=>{q();ge=`#version 300 es
precision highp float;
precision highp int;

const int SAMPLE_COUNT = ${U};
const float TAU = ${Y};
const float STEP = TAU / float(SAMPLE_COUNT);
const vec2 TURN = vec2(cos(STEP), sin(STEP));
const float ANGLE_EPSILON = 1e-8;
const float MIN_EDGE_SQUARED = 1e-12;
const float BAND = .51;
const int SPAN = 13;
const float AA_WIDTH = .69;

in vec2 p;
uniform vec4 radii[SAMPLE_COUNT / 4];
uniform vec3 uColor;
uniform float uPixel;
out vec4 result;

float coverage(float distance) {
  float w = AA_WIDTH * uPixel;
  return 1. - smoothstep(-w, w, distance);
}

float sampleAt(int i) {
  int wrapped = i & (SAMPLE_COUNT - 1);
  return radii[wrapped >> 2][wrapped & 3];
}

float edgeDistance(vec2 q) {
  float index = atan(q.y, q.x + ANGLE_EPSILON) / STEP;
  int mid = int(floor(index));
  float r = length(q);
  float delta = r - mix(sampleAt(mid), sampleAt(mid + 1), fract(index));
  if (abs(delta) > BAND) return delta;

  int start = mid - SPAN;
  float phase = (float(start) - index) * STEP;
  vec2 axis = vec2(cos(phase), sin(phase));
  vec2 a = axis * sampleAt(start) - vec2(r, 0.);
  float nearest = delta * delta;
  for (int k = 1; k <= 2 * SPAN + 1; ++k) {
    axis = mat2(TURN, vec2(-TURN.y, TURN.x)) * axis;
    vec2 b = axis * sampleAt(start + k) - vec2(r, 0.);
    vec2 stepVector = b - a;
    float t = clamp(-dot(a, stepVector) / max(dot(stepVector, stepVector), MIN_EDGE_SQUARED), 0., 1.);
    vec2 offset = a + stepVector * t;
    nearest = min(nearest, dot(offset, offset));
    a = b;
  }
  return sign(delta) * sqrt(nearest);
}
`});var vr,yr=k(()=>{q();_o();vr=ge+`
const vec3 PINK = vec3(1., .53, .77);
const vec3 LILAC = vec3(.78, .68, 1.);
const vec3 SKY = vec3(.53, .84, 1.);
const vec3 MINT = vec3(.51, 1., .87);
const vec3 HONEY = vec3(1., .90, .63);
const vec3 ROSE = vec3(1., .62, .75);
const vec2 LILAC_RANGE = vec2(.015, .32);
const vec2 SKY_RANGE = vec2(.23, .51);
const vec2 MINT_RANGE = vec2(.43, .69);
const vec2 HONEY_RANGE = vec2(.615, .86);
const vec2 ROSE_RANGE = vec2(.78, 1.);
const vec3 PAPER = vec3(1., .997, 1.);
const vec3 PAPER_EDGE = vec3(.785, .765, .863);
const vec3 SHADOW = vec3(.11, .063, .235);
const vec3 PEARL = vec3(.81, .78, 1.);
const vec2 SPECTRUM = vec2(.39, .29);
const vec2 SHINE = vec2(.92, .39);
const float DRIFT = .095;
const float TILT = .43;
const float GLINT_SPEED = 1.08;
const float GLINT_RANGE = .54;
const float GLINT_CENTER = -.42;
const float GLINT_TILT = 1.35;
const float GLOSS = .49;
const vec3 MAIN_GLINT = vec3(0., .037, .81);
const vec3 MAIN_GLOW = vec3(-.147, .101, .64);
const vec3 SECOND_GLINT = vec3(.54, .019, .38);
const vec3 SECOND_GLOW = vec3(.66, .17, .47);
const vec3 HUE_AXIS = vec3(.57735027);
const float HUE_SWEEP = 1.12;
const vec2 DYE_RANGE = vec2(.595, .812);
const vec3 SILVER = vec3(.69, .72, .79);
const float SILVER_TINT = .32;
const vec2 SILVER_MIDTONES = vec2(.46, .59);
const float SILVER_CHROMA = .035;
const float SILVER_CONTRAST = .54;
const float SILVER_LIFT_LIMIT = .05;
const float SHADOW_FADE = .12;
const float OPAL_MIX = .074;
const float PEARL_LIGHT = .062;
const float FULL_CHROMA = .16;
const float INK_FADE = .32;
const float INK_HIGHLIGHT = .14;
const float INK_WEIGHT = .027;
const float MIN_INK_PX = .64;
const float EDGE_WIDTH = .018;
const float EDGE_SHINE = .5;
const float DOT_PITCH = .05;
const float DOT_SIZE = .28;
const float DOT_INK = .19;
const vec2 DOT_SLOPE = vec2(.31, .95);
const vec2 PRINT_RANGE = vec2(.09, .79);
const vec2 DOT_FADE = vec2(.19, .5);
const int STAR_COUNT = 3;
const int MAX_PATH_POINTS = ${et};
const float STAR_GAP = .015;
const float MIN_GAP_PX = .75;
const float STAR_STROKE = .011;
const float STAR_STRETCH = 1.18;
const float STAR_CURVE = 1.35;
const float STAR_PULSE = .075;
const float STAR_SPEED = 2.15;
const vec2 STAR_FADE = vec2(1.5, 4.);
const vec2 CAST_OFFSET = vec2(.008, .045);
const float CAST_SPREAD = .095;
const float CAST_DEPTH = .23;
const float CONTACT_DEPTH = .28;
const float CONTACT_SPREAD = .034;
const float PAPER_LIP = .014;
const float PAPER_BEVEL = .012;
const float FOLD_SHADOW = .46;
const float FOLD_SPREAD = .106;
const float FOLD_SOFTNESS = .06;
const float FOLD_TINT = .19;
const float FOLD_RANGE = .36;
const float FOLD_BRIGHT = .089;
const float FOLD_DARK = .032;
const float FOLD_RIM = .009;
const float BACK_LIGHT = .32;
const float CREASE_SHADE = .28;
const float EDGE_TINT = .66;
const float EDGE_GLINT = .68;
uniform vec3 uInk;
uniform vec4 uStars[STAR_COUNT];
uniform vec4 uPaths[MAX_PATH_POINTS];
uniform vec3 uEyes[2];
uniform vec2 uCounts;
uniform vec4 uFold;
uniform vec2 uLight;

float bell(float x, float width) {
  float t = x / width;
  return exp(-t * t);
}

vec3 iridescence(float t) {
  vec3 color = mix(PINK, LILAC, smoothstep(LILAC_RANGE.x, LILAC_RANGE.y, t));
  color = mix(color, SKY, smoothstep(SKY_RANGE.x, SKY_RANGE.y, t));
  color = mix(color, MINT, smoothstep(MINT_RANGE.x, MINT_RANGE.y, t));
  color = mix(color, HONEY, smoothstep(HONEY_RANGE.x, HONEY_RANGE.y, t));
  color = mix(color, ROSE, smoothstep(ROSE_RANGE.x, ROSE_RANGE.y, t));
  float high = max(uColor.r, max(uColor.g, uColor.b));
  float low = min(uColor.r, min(uColor.g, uColor.b));
  float spread = high - low;
  float value = (high + low) * .5;
  float silver = smoothstep(0., INK_FADE, min(value, 1. - value));
  vec3 ink = mix(color, PAPER, value * INK_HIGHLIGHT);
  float middle = (SILVER_MIDTONES.x + SILVER_MIDTONES.y) * .5;
  float anchor = clamp(value, SILVER_MIDTONES.x, SILVER_MIDTONES.y);
  float pivot = mix(anchor, middle, smoothstep(0., SILVER_CHROMA, spread));
  float tone = min((value - pivot) * SILVER_CONTRAST, SILVER_LIFT_LIMIT);
  float weight = tone < 0. ? smoothstep(0., SHADOW_FADE, value) : silver;
  vec3 metal = mix(ink, mix(SILVER, color, SILVER_TINT), silver) + tone * weight;
  float phase = (t - .5) * HUE_SWEEP;
  vec3 neutral = HUE_AXIS * dot(HUE_AXIS, uColor);
  vec3 pigment = neutral + (uColor - neutral) * cos(phase) + cross(HUE_AXIS, uColor) * sin(phase);
  float intensity = mix(DYE_RANGE.x, DYE_RANGE.y, spread);
  vec3 dye = mix(PAPER, clamp(pigment, 0., 1.), intensity + PEARL_LIGHT * cos(TAU * t));
  return mix(metal, mix(dye, color, OPAL_MIX), smoothstep(0., FULL_CHROMA, spread));
}

float halftone() {
  float footprint = uPixel / DOT_PITCH;
  float amount = smoothstep(PRINT_RANGE.x, PRINT_RANGE.y, dot(DOT_SLOPE, p));
  vec2 uv = p / DOT_PITCH;
  uv.x += .5 * mod(floor(uv.y), 2.);
  float d = length(fract(uv) - .5);
  float width = footprint * AA_WIDTH;
  float dots = 1. - smoothstep(-width, width, d - DOT_SIZE * amount);
  return dots * amount * (1. - smoothstep(DOT_FADE.x, DOT_FADE.y, footprint));
}

float band(float phase, vec3 profile) {
  return profile.z * bell(phase - profile.x, profile.y);
}

vec3 foil(float edge) {
  float shift = sin(uLight.x * GLINT_SPEED);
  float hue = dot(p, SPECTRUM) + .5 - DRIFT * shift - TILT * uLight.y;
  vec3 color = iridescence(hue);
  color = mix(color, uInk, DOT_INK * halftone());
  float shine = dot(p, SHINE) - GLINT_CENTER - GLINT_RANGE * shift - GLINT_TILT * uLight.y;
  float ribbon = band(shine, MAIN_GLINT) + band(shine, MAIN_GLOW);
  ribbon += band(shine, SECOND_GLINT) + band(shine, SECOND_GLOW);
  float sheen = GLOSS * ribbon + EDGE_SHINE * bell(edge + EDGE_WIDTH, EDGE_WIDTH);
  return mix(color, PAPER, sheen);
}

vec2 eyePoint(int side, int index) {
  vec4 pair = uPaths[index];
  return side == 0 ? pair.xy : pair.zw;
}

float printMask() {
  float gap = max(STAR_GAP, MIN_GAP_PX * uPixel);
  float reach = gap + AA_WIDTH * uPixel;
  float nearest = reach * reach;
  for (int side = 0; side < 2; ++side) {
    int n = int(uCounts[side]);
    vec3 eye = uEyes[side];
    if (n == 0 || length(p - eye.xy) > eye.z + reach) continue;
    vec2 a = eyePoint(side, n - 1);
    for (int i = 0; i < n; ++i) {
      vec2 b = eyePoint(side, i);
      vec2 edge = b - a;
      float t = clamp(dot(p - a, edge) / max(dot(edge, edge), MIN_EDGE_SQUARED), 0., 1.);
      vec2 offset = p - a - edge * t;
      nearest = min(nearest, dot(offset, offset));
      a = b;
    }
  }
  return 1. - coverage(sqrt(nearest) - gap);
}

vec3 printStars(vec3 color) {
  for (int i = 0; i < STAR_COUNT; ++i) {
    vec4 star = uStars[i];
    float pulse = 1. + STAR_PULSE * sin(STAR_SPEED * uLight.x + star.w);
    float r = star.z * pulse;
    vec2 q = abs(p - star.xy) / vec2(1., STAR_STRETCH);
    float c = r * STAR_CURVE;
    vec2 tip = vec2(max(q.x, q.y) - r, min(q.x, q.y));
    float d = tip.x * c > tip.y * (c - r)
      ? length(tip)
      : length(vec2(c - r, c)) - length(q - c);
    float stroke = coverage(d - STAR_STROKE);
    float fade = smoothstep(STAR_FADE.x, STAR_FADE.y, r / uPixel);
    if (stroke > 0. && fade > 0.) {
      vec3 print = mix(mix(color, uInk, stroke), PAPER, coverage(d));
      color = mix(color, print, fade * printMask());
    }
  }
  return color;
}

vec3 corner(vec3 color, float crease, float paper) {
  if (crease < -FOLD_RANGE || crease > uPixel) return color;
  vec2 reflected = p - 2. * crease * uFold.xy;
  float edge = edgeDistance(reflected) - paper;
  float shadow = 1. - smoothstep(-FOLD_SOFTNESS, FOLD_SPREAD, edge);
  color = mix(color, SHADOW, FOLD_SHADOW * shadow);
  vec3 back = mix(PEARL, clamp(uColor + BACK_LIGHT, 0., 1.), FOLD_TINT);
  float light = smoothstep(0., FOLD_BRIGHT, -crease);
  back = mix(back, PAPER, light);
  back = mix(back, SHADOW, CREASE_SHADE * bell(crease, FOLD_DARK));
  back = mix(back, PEARL, EDGE_TINT * bell(edge + FOLD_DARK, FOLD_DARK));
  back = mix(back, PAPER, EDGE_GLINT * bell(edge, FOLD_RIM));
  return mix(color, back, coverage(edge));
}

void main() {
  float edge = edgeDistance(p);
  float paper = uFold.w;
  float crease = dot(p, uFold.xy) - uFold.z;
  float cut = max(edge - paper, crease);
  float shadow = 0.;
  if (cut > -uPixel && cut < CAST_SPREAD + length(CAST_OFFSET)) {
    float castEdge = max(edgeDistance(p - CAST_OFFSET) - paper, crease - dot(CAST_OFFSET, uFold.xy));
    shadow = CAST_DEPTH * (1. - smoothstep(-CAST_SPREAD, CAST_SPREAD, castEdge));
    shadow += CONTACT_DEPTH * (1. - smoothstep(0., CONTACT_SPREAD, cut));
  }
  float ink = max(INK_WEIGHT, min(paper * .5, uPixel * MIN_INK_PX));
  vec3 stock = mix(PAPER_EDGE, PAPER, smoothstep(0., PAPER_BEVEL, paper - edge));
  vec3 printColor = mix(uInk, printStars(foil(edge)), coverage(edge));
  vec3 color = mix(stock, printColor, coverage(edge - ink));
  color = corner(color, crease, paper);
  float lip = cut - PAPER_LIP * smoothstep(0., 1., p.y);
  float alpha = coverage(lip);
  color = mix(PAPER_EDGE, color, coverage(cut));
  float shade = (1. - alpha) * shadow;
  result = vec4(color * alpha + SHADOW * shade, alpha + shade);
}
`});var br={};Ze(br,{createSticker:()=>Uc});function kc(t,e){let{radii:o}=t.body,n=0,r=0;for(let f=0;f<U;f++)n=Math.max(n,o[f]*Fc[f]);for(let f of t.eyes)for(let i of f.points)r=Math.max(r,i.x*gr+i.y*Lr);let s=n+Rr,a=Dc+Gc*Math.sin(e*Hc+t.transform.roll),c=Math.max(s-a,(s+r+Mc)/2);return[gr,Lr,c,Rr]}function Uc(t,e){let o=nt(t,rt,vr),n=new Float32Array(Nr.length*4),r=new Float32Array(et*4);function s(c){if(o.set("uCounts",c[0]?.points.length??0,c[1]?.points.length??0),!!c.length){for(let[f,i]of c.entries()){let l=0;for(let u=0;u<i.points.length;u++){let{x:d,y:p}=i.points[u],E=4*u+2*f;r[E]=d,r[E+1]=p,l=Math.max(l,(d-i.x)**2+(p-i.y)**2)}o.set(`uEyes[${f}]`,i.x,i.y,Math.sqrt(l))}o.setArray("uPaths",r,4)}}function a(c,f,i,l){let{pose:u,localPixel:d}=Re(e,o,c,f.body,i,Pc),{clock:p}=l;o.set("uInk",...Sr),o.set("uFold",...kc(c,p)),o.set("uLight",p,u.roll),s(c.eyes);for(let[E,[m,A,T,h]]of Nr.entries()){let C=Z(m),I=A*c.body.radii[Math.round(C/Y*U)],v=Math.cos(C)*I,b=Math.sin(C)*I;n.set([v,b,T,h],E*4)}if(o.setArray("uStars",n,4),t.drawArrays(t.TRIANGLE_STRIP,0,4),c.eyes.length){e.place(e.path,u,i);for(let E of c.eyes)e.drawPath(E.points,Sr,Tt*d)}}return{drawBody:a,dispose:o.dispose}}var Pc,Sr,Rr,Dc,Mc,Io,gr,Lr,Fc,Gc,Hc,Nr,wr=k(()=>{q();z();Ct();_t();Co();yr();Pc=.923,Sr=[.102,.073,.195],Rr=.103,Dc=.185,Mc=.09,Io=Z(35),gr=Math.cos(Io),Lr=Math.sin(Io),Fc=Float32Array.from({length:U},(t,e)=>Math.cos(e*Y/U-Io)),Gc=.012,Hc=1.6,Nr=[[219,.713,.093,0],[235,.759,.041,1],[111,.7,.072,2]]});var Le,xo=k(()=>{Le=`
const float DIODE_RADIUS = .342;
const float DIODE_AA = .68;
const float LENS_TILT = .12;
const float LENS_GAIN = .23;
const float LENS_POWER = 15.;
uniform vec3 uGrid;

vec2 withinCell() {
  return fract(p / uGrid.x + .5) - .5;
}

float disk(float r, float radius) {
  float w = DIODE_AA * uGrid.y;
  return 1. - smoothstep(radius - w, radius + w, r);
}

float lens(vec2 uv) {
  vec2 highlight = uv + LENS_TILT;
  return 1. + LENS_GAIN * exp(-LENS_POWER * dot(highlight, highlight));
}
`});var Or,Pr=k(()=>{_o();xo();Or=ge+Le+`
const float RIM = .034;
const float TRIM = .009;
const float THICKNESS = .027;
const float SHADOW_WIDTH = .065;
const float SHADOW_DEPTH = .27;
const float GLASS_INSET = .03;
const float EDGE_FALLOFF = .10;
const vec3 GRAPHITE = vec3(.034, .037, .066);
const vec3 METAL = vec3(.43, .44, .52);
const vec2 LIGHT = vec2(-.52, -.85);
const vec2 REFLECTION = vec2(-.32, -.95);
const float REFLECTION_BIAS = .38;
const float REFLECTION_SHARPNESS = 10.;
const float REFLECTION_STRENGTH = .29;
const float GLASS_TINT = .064;
const float GLASS_REFLECTION = .088;
const float PANEL_GLOW = .039;
const float LAMP_TINT = .044;
const float LAMP_BASE = .031;
const float LAMP_FALLOFF = .22;
const float LAMP_COVERAGE = .38;
const float BEZEL_TINT = .15;
const float BEZEL_SHADE = .25;
const float EDGE_LIGHT = .42;
const float GRAZE = .19;
const float GLINT = .21;
const float GLINT_POWER = 16.;
const float RECESS = .52;
const float SHELL = .31;
const float SIDE = .048;
uniform float uRoll;

vec3 glass(float edge) {
  vec2 uv = withinCell();
  float r = length(uv);
  vec2 center = p - uv * uGrid.x;
  float sweep = dot(REFLECTION, p) - REFLECTION_BIAS - uRoll;
  float light = smoothstep(0., 1., sweep) + REFLECTION_STRENGTH * exp(-REFLECTION_SHARPNESS * sweep * sweep);
  vec3 panel = GRAPHITE + uColor * GLASS_TINT;
  panel += GLASS_REFLECTION * light;
  panel += PANEL_GLOW * smoothstep(0., 1., dot(p, -REFLECTION));
  vec3 sites = LAMP_BASE + uColor * LAMP_TINT;
  float visible = smoothstep(GLASS_INSET, EDGE_FALLOFF, -edge);
  float lamp = disk(r, DIODE_RADIUS) * lens(uv);
  float contrast = 1. + LAMP_FALLOFF * dot(REFLECTION, center);
  panel += sites * contrast * visible * mix(LAMP_COVERAGE, lamp, uGrid.z);
  return panel * mix(RECESS, 1., smoothstep(0., EDGE_FALLOFF, -edge));
}

void main() {
  float edge = edgeDistance(p);
  vec2 normal = vec2(dFdx(edge), -dFdy(edge));
  normal /= max(length(normal), ANGLE_EPSILON);
  float facing = dot(normal, LIGHT);
  float light = BEZEL_SHADE + EDGE_LIGHT * (.5 + .5 * facing);
  light += GLINT * pow(abs(facing), GLINT_POWER);
  vec3 metal = METAL + BEZEL_TINT * uColor;
  vec3 finish = metal * (light + GRAZE * abs(facing));
  float outer = edge - RIM;
  float trim = coverage(outer + TRIM) - coverage(edge - TRIM);
  finish = min(finish + trim * light * metal, vec3(1.));
  vec3 color = mix(finish, glass(edge), coverage(edge));
  float side = outer;
  if (outer > -uPixel && outer < THICKNESS + SHADOW_WIDTH) {
    side = min(side, edgeDistance(p - vec2(0., THICKNESS)) - RIM);
  }
  vec3 casing = mix(GRAPHITE + SIDE * uColor, finish * SHELL, 1. - max(0., normal.y));
  color = mix(casing, color, coverage(outer));
  float mask = coverage(side);
  float shadow = SHADOW_DEPTH * (1. - smoothstep(-SHADOW_WIDTH, SHADOW_WIDTH, side));
  result = vec4(color * mask, mask + (1. - mask) * shadow);
}
`});var Dr,Mr=k(()=>{Se();xo();Dr=Wt+Le+`
const float CELL_FILTER = .76;
const float LIT_RADIUS = .389;
const float BLOOM_RADIUS = .12;
const float BLOOM_GAIN = .21;
const float NEAR_GAIN = .092;
const float NEAR_RADIUS = .044;
const float EMITTER_GAIN = .99;
const float CORE_GAIN = .61;
const float CORE_FALLOFF = 9.;
const float EDGE_GAIN = .235;
const float ICON_HIGHLIGHT = .64;
const float MIN_STROKE_PX = .13;

void main() {
  vec2 uv = withinCell();
  float pitch = uGrid.x;
  float pixel = pitch * uGrid.y;
  float detail = uGrid.z;
  vec2 offset = uv * pitch * detail;
  vec2 normal;
  float edge = distanceToPath(p - offset, normal);
  float shell = max(0., edge + sign(edge) * dot(normal, offset));
  float w = mix(ANTIALIAS_HALF_WIDTH * pixel, CELL_FILTER * pitch, detail);
  float power = 1. - smoothstep(-w, w, edge - (1. - detail) * MIN_STROKE_PX * pixel);
  float r = length(uv);
  float near = 1. - smoothstep(0., NEAR_RADIUS, shell);
  float bloom = 1. - smoothstep(0., BLOOM_RADIUS, shell);
  float glow = BLOOM_GAIN * bloom * bloom + NEAR_GAIN * near;
  float led = power * mix(1., disk(r, LIT_RADIUS), detail);
  float hot = CORE_GAIN * power * mix(1., exp(-CORE_FALLOFF * r * r), detail);
  vec3 peak = vec3(max(tint.r, max(tint.g, tint.b)));
  vec3 light = mix(tint * EMITTER_GAIN * lens(uv), peak, hot + EDGE_GAIN * power);
  light = mix(mix(tint, peak, ICON_HIGHLIGHT), light, detail);
  vec3 rgb = mix(glow * tint, light, led);
  result = vec4(rgb, glow + led * (1. - glow));
}
`});var Hr={};Ze(Hr,{createMatrix:()=>sa});function na(t){let e=Math.max(...t),o=Math.min(...t),n=(e+o)/2,r=e-o,s=1-F(r,0,Qc),a=s*(1-F(n,0,Fr)),c=s*F(n,1-Fr,1),f=(1-a-c)*S(jc,$c,n),i=F(r,0,Jc),l=e===0?0:S(ea,1,e)/e,u=o*(1-F(r,0,ta));function d(p){let E=Kc[p]*a+Zc[p]*c+f,m=t[p]*l-(e-t[p])*u;return S(E,m,i)}return[d(0),d(1),d(2)]}function ra(t){return Math.hypot(2/zc,Bc*3.05/(t*Gr))}function sa(t,e){let o=nt(t,rt,Or),n;try{n=nt(t,rt,Dr)}catch(a){throw o.dispose(),a}function r(a,c,f,i){let l=na(c.body),u=S(oa,1,Math.max(...c.body)),d=[l[0]*u,l[1]*u,l[2]*u],{pose:p,localPixel:E}=Re(e,o,a,d,f,Gr),m=ra(i.size),A=F(m/E,Vc,Xc),T=F(1/m,Wc,qc)*A;if(o.set("uGrid",m,E/m,A),o.set("uRoll",p.roll),t.drawArrays(t.TRIANGLE_STRIP,0,4),a.eyes.length){e.place(n,p,f),n.set("uGrid",m,E/m,T);for(let h of a.eyes)e.uploadPath(n,h.points,Yc+E),n.set("tint",...l),t.drawArrays(t.TRIANGLE_STRIP,0,4)}}function s(){n.dispose(),o.dispose()}return{drawBody:r,dispose:s}}var Gr,zc,Bc,Wc,qc,Vc,Xc,Yc,Kc,Zc,Fr,jc,$c,Qc,Jc,ta,ea,oa,kr=k(()=>{z();Ct();_t();Co();Pr();Mr();Gr=.972,zc=56,Bc=2.3,Wc=6,qc=16,Vc=1.4,Xc=3.1,Yc=.12,Kc=[.69,.84,1],Zc=[.32,.73,1],Fr=.34,jc=.66,$c=.92,Qc=.045,Jc=.08,ta=.16,ea=.68,oa=.4});function ci(t,e){if(!t||typeof t!="object"||Array.isArray(t))throw new TypeError(`Expected an object for ${e}`)}function it(t,e,o){ci(t,o);for(let n of Object.keys(t))if(!e.includes(n))throw new TypeError(`Unknown ${o} field "${n}"`)}function ct(t,e,o=-1/0,n=1/0){if(!Number.isFinite(t)||t<o||t>n)throw new RangeError(`Invalid ${e}: ${t}`);return t}function lt(t){let e=new Map(t.map(n=>[n.id,n]));function o(n){return e.get(n)}return o}var $e="#000000",te="#ffffff",ai=[{id:"ink",light:$e,dark:te},{id:"brown",light:"#a16c39",dark:"#a36e3a"},{id:"red",light:"#fb2c3f",dark:"#fe3342"},{id:"orange",light:"#fe6a10",dark:"#fd690d"},{id:"amber",light:"#f69312",dark:"#f79411"},{id:"green",light:"#13c16f",dark:"#13c16f"},{id:"turquoise",light:"#15b8a3",dark:"#15baa6"},{id:"blue",light:"#1e86fc",dark:"#1f87fc"},{id:"purple",light:"#905afa",dark:"#935efd"},{id:"pink",light:"#f93498",dark:"#fd369b"},{id:"gray",light:"#959595",dark:"#777777"}],li=ai,Qe="ink",fi=Symbol("color"),ui=["body","eyes"],di=lt(li.map(({id:t,light:e,dark:o})=>({id:t,light:rn(e),dark:rn(o)})));function wt(t){let e=Number.parseInt(t.slice(1),16);return[(e>>16)/255,(e>>8&255)/255,(e&255)/255]}function rn(t){return{body:wt(t),eyes:wt(t===te?$e:te)}}function je(t){return typeof t=="string"&&/^#[\da-f]{6}$/i.test(t)}function pi(t){let e=n=>n<=.04045?n/12.92:((n+.055)/1.055)**2.4,o=.2126*e(t[0])+.7152*e(t[1])+.0722*e(t[2]);return wt((o+.05)**2>.05*1.05?$e:te)}function Ei({body:t,eyes:e}){if(!je(t)||e!==void 0&&!je(e))throw new TypeError("Expected a six-digit hex color");let o=wt(t);return{body:o,eyes:e===void 0?pi(o):wt(e)}}function Je(t,e){return typeof t=="string"?je(t)?Ei({body:t}):di(t)?.[e]:t?.[fi]?.[e]}function sn(t,e){return t===e||ui.every(o=>t[o].every((n,r)=>n===e[o][r]))}q();q();z();var hi=80,mi=2.2,Ai=.185,Ti=.4,Ci=.24,_i=.24,Ii=.5,xi=.25,vi=.04,yi=.38,Si=.6;function Q(t,e,o=0,n=0,r=0,s=0){return{width:t,height:e,tilt:o,bend:n,dy:r,oval:s,open:1}}function ot(t,e,o=0,n=0,r=0,s=0){return[Q(t,e,o,n,r,s),Q(t,e,-o,n,r,s)]}function at([t,e,o],n,r){return{gaze:{yaw:t,pitch:e,roll:o},gap:n,eyes:r}}function re(t,e,o){return{width:S(t.width,e.width,o),height:S(t.height,e.height,o),tilt:S(t.tilt,e.tilt,o),open:S(t.open,e.open,o),bend:S(t.bend??0,e.bend??0,o),oval:S(t.oval??0,e.oval??0,o),dy:S(t.dy??0,e.dy??0,o)}}function to(t,e,o){return{yaw:S(t.yaw,e.yaw,o),pitch:S(t.pitch,e.pitch,o),roll:S(t.roll,e.roll,o)}}function an(t,e,o){return{gaze:to(t.gaze,e.gaze,o),gap:S(t.gap,e.gap,o),eyes:[re(t.eyes[0],e.eyes[0],o),re(t.eyes[1],e.eyes[1],o)]}}function eo(t,e){let o=ne(e,hi,mi),n=o*Ci;function r(f){let{width:i,height:l,bend:u=0}=f,d=Math.min(i,l),p=d*o*_i*(1-F(d,Ai,Ti)),E=1-F(i-l,0,Ii),m=1+n*E,A=i*m+p*E,T=F(i-l,0,xi)*F(Math.abs(u),0,vi),h=l*(1+n)+p*(1-yi*T),C=Math.max(0,i-l),I=S(A,h+C,T);return{...f,width:I,height:h,bend:u*S(m,1,T)}}let s=r(t.eyes[0]),a=r(t.eyes[1]),c=s.width+a.width-t.eyes[0].width-t.eyes[1].width;return{...t,gaze:t.gaze,eyes:[s,a],gap:Math.min(oe,t.gap+Si*c/2)}}var Ri=["width","height","tilt","open","bend","dy","oval"],gi=[{id:"natural",...at([12,8,-4],.535,ot(.216,.453))},{id:"focus",...at([0,-5,0],.45,ot(.245,.218,0,0,.005,.84))},{id:"curious",...at([11,11,-7],.605,[Q(.366,.51,0,0,0,.66),Q(.195,.245,0,0,-.055,.78)])},{id:"unsure",...at([-5,0,3],.584,[Q(.397,.142,-18,0,-.109),Q(.244,.382,0,0,.058,.25)])},{id:"smile",...at([0,3,0],.674,ot(.478,.134,0,.108,-.072))},{id:"surprise",...at([0,3,0],.762,ot(.422,.422,0,0,.04,1))},{id:"concern",...at([0,-12,0],.588,ot(.42,.15,-34,-.022,.06))},{id:"firm",...at([0,1,0],.732,ot(.422,.16,33,0,.03))},{id:"drowsy",...at([-5,-10,5],.644,ot(.42,.144,0,-.05,.115))}],ln={center:{yaw:0,pitch:0,roll:0},up:{yaw:28.49,pitch:28.62,roll:-13},side:{yaw:-30,pitch:3,roll:4}},Li=gi,oo="natural",dn=lt(Li),fn=Symbol("expression");function se(t){return fn in t?t[fn]:void 0}function ie(t){return("id"in t&&typeof t.id=="string"?dn(t.id):void 0)?.id??oo}function ae(t,e){return t===e||t.yaw===e.yaw&&t.pitch===e.pitch&&t.roll===e.roll}function un(t,e){return t===e||Ri.every(o=>t[o]===e[o])}function le(t,e){if(t===e)return!0;let o=se(t),n=se(e);return t.gap===e.gap&&un(t.eyes[0],e.eyes[0])&&un(t.eyes[1],e.eyes[1])&&(o?.preset??ie(t))===(n?.preset??ie(e))&&o?.blink===n?.blink&&o?.amplitude===n?.amplitude&&o?.durationScale===n?.durationScale}function ce(t){return!!t&&Number.isFinite(t.width)&&t.width>0&&Number.isFinite(t.height)&&t.height>0&&Number.isFinite(t.open)&&t.open>=0&&t.open<=1&&Number.isFinite(t.tilt)&&(t.bend===void 0||Number.isFinite(t.bend))&&(t.dy===void 0||Number.isFinite(t.dy))&&(t.oval===void 0||Number.isFinite(t.oval)&&t.oval>=0&&t.oval<=1)}function pn(t){return!!t&&Number.isFinite(t.yaw)&&Number.isFinite(t.pitch)&&Number.isFinite(t.roll)}function Ni(t,e){it(e,["yaw","pitch","roll"],"gaze");let o={...t,...e};if(!pn(o))throw new RangeError("Expected finite gaze angles");return o}function En(t){return typeof t=="string"?dn(t):t&&Number.isFinite(t.gap)&&t.gap>0&&t.gap<=oe&&pn(t.gaze)&&Array.isArray(t.eyes)&&t.eyes.length===2&&ce(t.eyes[0])&&ce(t.eyes[1])?t:void 0}function hn(t,e){if(e==="auto")return t;if(typeof e=="string"&&!Object.hasOwn(ln,e))throw new TypeError("Invalid view");let o=typeof e=="string"?ln[e]:Ni(t.gaze,e);return{...t,gaze:o,gap:t.gap,eyes:t.eyes}}q();function fe(t,e){let o=[];for(let n=0;n<t.length-1;n+=3){let r=t[n],s=t[n+1],a=t[n+2],c=t[n+3];for(let f=0;f<e;f++){let i=f/e,l=1-i,u=l**3,d=3*i*l**2,p=3*i**2*l,E=i**3;o.push({x:u*r.x+d*s.x+p*a.x+E*c.x,y:u*r.y+d*s.y+p*a.y+E*c.y})}}return o}function mn(t){let e=t.replace(/([MCLZ])/g," $1 ").trim().split(/[\s,]+/);if(e[0]!=="M"||e.at(-1)!=="Z")throw new Error("Expected a closed SVG path");let o=1;function n(){let f=Number(e[o++]),i=Number(e[o++]);if(!Number.isFinite(f)||!Number.isFinite(i))throw new Error("Expected an SVG coordinate pair");return{x:f,y:i}}let r=n(),s=[r];function a(f){s.push(s.at(-1),f,f)}for(;o<e.length-1;){let f=e[o++];if(f==="C")s.push(n(),n(),n());else if(f==="L")a(n());else throw new Error(`Unsupported SVG path command: ${f}`)}let c=s.at(-1);return(c.x!==r.x||c.y!==r.y)&&a(r),s}function ue(t){let e=Number(t.toFixed(12));return e===0?0:e}q();z();var ft=Array.from({length:U},(t,e)=>e/U*Y);function Dt(t,e){let o=cn(e/Y)*t.length,n=Math.floor(o),r=t[n%t.length],s=t[(n+1)%t.length];return S(r,s,o-n)}function no(t,e,o){return t===e||o===0?t:o===1?e:e.map((n,r)=>S(t[r],n,o))}var bi=740,wi=10,Cn=20.2,Oi=ue(Cn/100);function _n(t,e,o){return t<=0||Math.abs(e)>=o?1/0:t-Math.sqrt(o**2-e**2)}function In(t,e){let o=mn(t),n=(o.length-1)/3,r=Math.max(wi,Math.ceil(bi/n)),s=fe(o,r),a=[],c=[];for(let f of ft){let i=Math.cos(f),l=Math.sin(f),u=0,d=1/0;for(let p=0;p<s.length;p++){let{x:E,y:m}=s[p],A=s[(p+1)%s.length],T=E*i+m*l,h=E*l-m*i,C=A.x*l-A.y*i;if(h*C<=0&&h!==C){let I=h/(h-C);u=Math.max(u,T+I*((A.x-E)*i+(A.y-m)*l))}d=Math.min(d,_n(T,h,Cn))}a.push(e?1:ue(u/100)),c.push(ue(d/100))}return{radii:a,safeRadii:c}}function Tn(t){return t.length===ft.length?t:ft.map(e=>Dt(t,e))}function xn(t,e){let o=Tn(t);if(!o.some(s=>s>0))throw new RangeError("Shape must have a positive radius after resampling");if(e!==void 0)return{radii:o,safeRadii:Tn(e)};let n=o.map((s,a)=>({x:s*Math.cos(ft[a]),y:s*Math.sin(ft[a])})),r=ft.map((s,a)=>{let c=Math.cos(s),f=Math.sin(s),i=o[a];for(let l of n){let u=l.x*c+l.y*f,d=l.x*f-l.y*c;i=Math.min(i,_n(u,d,Oi))}return Math.max(0,i)});return{radii:o,safeRadii:r}}q();z();var vn=new WeakMap;function yn(t,e){if(!Array.isArray(e))throw new TypeError("Expected an array for "+t);if(e.length===0)throw new RangeError(`${t} must contain at least one radius`);for(let o of e)if(!Number.isFinite(o)||o<0)throw new RangeError(`${t} must contain finite, nonnegative radii`)}function Sn(t){let e=vn.get(t);if(e)return e;let{radii:o,safeRadii:n,zoom:r,shiftY:s,faceY:a=0,travel:c=ee}=t;if(yn("radii",o),n!==void 0&&yn("safeRadii",n),!Array.isArray(c)||c.length!==2)throw new TypeError("Expected a travel pair");if(![r,s,a,c[0],c[1]].every(Number.isFinite))throw new RangeError("Shape zoom, shiftY, faceY and travel must be finite");if(r<=0)throw new RangeError("Shape must have positive zoom");let f={...xn(o,n),zoom:r,shiftY:s,faceY:a,travel:c};return vn.set(t,f),f}function Rn(t,e,o){return t===e||o===0?t:o===1?e:{radii:no(t.radii,e.radii,o),safeRadii:no(t.safeRadii,e.safeRadii,o),faceY:S(t.faceY,e.faceY,o),travel:[S(t.travel[0],e.travel[0],o),S(t.travel[1],e.travel[1],o)],zoom:S(t.zoom,e.zoom,o),shiftY:S(t.shiftY,e.shiftY,o)}}var gn={circle:`M 100 0
    C 100 4.363 99.714 8.727 99.145 13.053
    C 98.575 17.379 97.722 21.667 96.593 25.882
    C 95.463 30.097 94.058 34.237 92.388 38.268
    C 90.718 42.3 88.784 46.221 86.603 50
    C 84.421 53.779 81.992 57.415 79.335 60.876
    C 76.679 64.338 73.796 67.625 70.711 70.711
    C 67.625 73.796 64.338 76.679 60.876 79.335
    C 57.415 81.992 53.779 84.421 50 86.603
    C 46.221 88.784 42.3 90.718 38.268 92.388
    C 34.237 94.058 30.097 95.463 25.882 96.593
    C 21.667 97.722 17.379 98.575 13.053 99.145
    C 8.727 99.714 4.363 100 0 100
    C -4.363 100 -8.727 99.714 -13.053 99.145
    C -17.379 98.575 -21.667 97.722 -25.882 96.593
    C -30.097 95.463 -34.237 94.058 -38.268 92.388
    C -42.3 90.718 -46.221 88.784 -50 86.603
    C -53.779 84.421 -57.415 81.992 -60.876 79.335
    C -64.338 76.679 -67.625 73.796 -70.711 70.711
    C -73.796 67.625 -76.679 64.338 -79.335 60.876
    C -81.992 57.415 -84.421 53.779 -86.603 50
    C -88.784 46.221 -90.718 42.3 -92.388 38.268
    C -94.058 34.237 -95.463 30.097 -96.593 25.882
    C -97.722 21.667 -98.575 17.379 -99.145 13.053
    C -99.714 8.727 -100 4.363 -100 0
    C -100 -4.363 -99.714 -8.727 -99.145 -13.053
    C -98.575 -17.379 -97.722 -21.667 -96.593 -25.882
    C -95.463 -30.097 -94.058 -34.237 -92.388 -38.268
    C -90.718 -42.3 -88.784 -46.221 -86.603 -50
    C -84.421 -53.779 -81.992 -57.415 -79.335 -60.876
    C -76.679 -64.338 -73.796 -67.625 -70.711 -70.711
    C -67.625 -73.796 -64.338 -76.679 -60.876 -79.335
    C -57.415 -81.992 -53.779 -84.421 -50 -86.603
    C -46.221 -88.784 -42.3 -90.718 -38.268 -92.388
    C -34.237 -94.058 -30.097 -95.463 -25.882 -96.593
    C -21.667 -97.722 -17.379 -98.575 -13.053 -99.145
    C -8.727 -99.714 -4.363 -100 0 -100
    C 4.363 -100 8.727 -99.714 13.053 -99.145
    C 17.379 -98.575 21.667 -97.722 25.882 -96.593
    C 30.097 -95.463 34.237 -94.058 38.268 -92.388
    C 42.3 -90.718 46.221 -88.784 50 -86.603
    C 53.779 -84.421 57.415 -81.992 60.876 -79.335
    C 64.338 -76.679 67.625 -73.796 70.711 -70.711
    C 73.796 -67.625 76.679 -64.338 79.335 -60.876
    C 81.992 -57.415 84.421 -53.779 86.603 -50
    C 88.784 -46.221 90.718 -42.3 92.388 -38.268
    C 94.058 -34.237 95.463 -30.097 96.593 -25.882
    C 97.722 -21.667 98.575 -17.379 99.145 -13.053
    C 99.714 -8.727 100 -4.363 100 0
    Z`,triangle:`M -23.242 -100.086
    C -7.438 -113.562 7.438 -113.562 23.242 -100.086
    C 39.046 -86.61 55.778 -59.657 71.632 -32.197
    C 87.486 -4.737 102.462 23.23 106.231 43.655
    C 109.999 64.08 102.562 76.962 82.989 83.911
    C 63.416 90.859 31.708 91.873 0 91.873
    C -31.708 91.873 -63.416 90.859 -82.989 83.911
    C -102.562 76.962 -109.999 64.08 -106.231 43.655
    C -102.462 23.23 -87.486 -4.737 -71.632 -32.197
    C -55.778 -59.657 -39.046 -86.61 -23.242 -100.086
    Z`,diamond:`M -17.723 -104.748
    C -4.661 -112.82 4.661 -112.82 17.723 -104.748
    C 30.784 -96.676 47.587 -80.533 64.06 -64.06
    C 80.533 -47.587 96.676 -30.784 104.748 -17.723
    C 112.82 -4.661 112.82 4.661 104.748 17.723
    C 96.676 30.784 80.533 47.587 64.06 64.06
    C 47.587 80.533 30.784 96.676 17.723 104.748
    C 4.661 112.82 -4.661 112.82 -17.723 104.748
    C -30.784 96.676 -47.587 80.533 -64.06 64.06
    C -80.533 47.587 -96.676 30.784 -104.748 17.723
    C -112.82 4.661 -112.82 -4.661 -104.748 -17.723
    C -96.676 -30.784 -80.533 -47.587 -64.06 -64.06
    C -47.587 -80.533 -30.784 -96.676 -17.723 -104.748
    Z`,squircle:`M 91.74 0
    C 91.74 5.348 91.747 10.696 91.713 16.045
    C 91.68 21.393 91.604 26.742 91.347 32.084
    C 91.09 37.426 90.651 42.762 89.793 48.044
    C 88.935 53.327 87.658 58.556 85.566 63.483
    C 83.474 68.41 80.567 73.036 76.801 76.801
    C 73.036 80.567 68.41 83.474 63.483 85.566
    C 58.556 87.658 53.327 88.935 48.044 89.793
    C 42.762 90.651 37.426 91.09 32.084 91.347
    C 26.742 91.604 21.393 91.68 16.045 91.713
    C 10.696 91.747 5.348 91.74 0 91.74
    C -5.348 91.74 -10.696 91.747 -16.045 91.713
    C -21.393 91.68 -26.742 91.604 -32.084 91.347
    C -37.426 91.09 -42.762 90.651 -48.044 89.793
    C -53.327 88.935 -58.556 87.658 -63.483 85.566
    C -68.41 83.474 -73.036 80.567 -76.801 76.801
    C -80.567 73.036 -83.474 68.41 -85.566 63.483
    C -87.658 58.556 -88.935 53.327 -89.793 48.044
    C -90.651 42.762 -91.09 37.426 -91.347 32.084
    C -91.604 26.742 -91.68 21.393 -91.713 16.045
    C -91.747 10.696 -91.74 5.348 -91.74 0
    C -91.74 -5.348 -91.747 -10.696 -91.713 -16.045
    C -91.68 -21.393 -91.604 -26.742 -91.347 -32.084
    C -91.09 -37.426 -90.651 -42.762 -89.793 -48.044
    C -88.935 -53.327 -87.658 -58.556 -85.566 -63.483
    C -83.474 -68.41 -80.567 -73.036 -76.801 -76.801
    C -73.036 -80.567 -68.41 -83.474 -63.483 -85.566
    C -58.556 -87.658 -53.327 -88.935 -48.044 -89.793
    C -42.762 -90.651 -37.426 -91.09 -32.084 -91.347
    C -26.742 -91.604 -21.393 -91.68 -16.045 -91.713
    C -10.696 -91.747 -5.348 -91.74 0 -91.74
    C 5.348 -91.74 10.696 -91.747 16.045 -91.713
    C 21.393 -91.68 26.742 -91.604 32.084 -91.347
    C 37.426 -91.09 42.762 -90.651 48.044 -89.793
    C 53.327 -88.935 58.556 -87.658 63.483 -85.566
    C 68.41 -83.474 73.036 -80.567 76.801 -76.801
    C 80.567 -73.036 83.474 -68.41 85.566 -63.483
    C 87.658 -58.556 88.935 -53.327 89.793 -48.044
    C 90.651 -42.762 91.09 -37.426 91.347 -32.084
    C 91.604 -26.742 91.68 -21.393 91.713 -16.045
    C 91.747 -10.696 91.74 -5.348 91.74 0
    Z`,capsule:`M 0 -73.544
    C 8.803 -73.544 17.606 -73.519 26.417 -73.396
    C 35.229 -73.274 44.049 -73.054 52.767 -71.826
    C 61.485 -70.598 70.101 -68.363 78.015 -64.561
    C 85.928 -60.759 93.137 -55.39 98.907 -48.776
    C 104.677 -42.161 109.008 -34.302 111.778 -25.965
    C 114.547 -17.628 115.757 -8.814 115.757 0
    C 115.757 8.814 114.547 17.628 111.778 25.965
    C 109.008 34.302 104.677 42.161 98.907 48.776
    C 93.137 55.39 85.928 60.759 78.015 64.561
    C 70.101 68.363 61.485 70.598 52.767 71.826
    C 44.049 73.054 35.229 73.274 26.417 73.396
    C 17.606 73.519 8.803 73.544 0 73.544
    C -8.803 73.544 -17.606 73.519 -26.417 73.396
    C -35.229 73.274 -44.049 73.054 -52.767 71.826
    C -61.485 70.598 -70.101 68.363 -78.015 64.561
    C -85.928 60.759 -93.137 55.39 -98.907 48.776
    C -104.677 42.161 -109.008 34.302 -111.778 25.965
    C -114.547 17.628 -115.757 8.814 -115.757 0
    C -115.757 -8.814 -114.547 -17.628 -111.778 -25.965
    C -109.008 -34.302 -104.677 -42.161 -98.907 -48.776
    C -93.137 -55.39 -85.928 -60.759 -78.015 -64.561
    C -70.101 -68.363 -61.485 -70.598 -52.767 -71.826
    C -44.049 -73.054 -35.229 -73.274 -26.417 -73.396
    C -17.606 -73.519 -8.803 -73.544 0 -73.544
    Z`,hexagon:`M 39.932 -93.746
    C 49.918 -92.231 54.915 -89.345 61.22 -81.455
    C 67.524 -73.565 75.136 -60.67 82.623 -47.702
    C 90.109 -34.735 97.471 -21.695 101.152 -12.29
    C 104.833 -2.885 104.833 2.885 101.152 12.29
    C 97.471 21.695 90.109 34.735 82.623 47.702
    C 75.136 60.67 67.524 73.565 61.22 81.455
    C 54.915 89.345 49.918 92.231 39.932 93.746
    C 29.947 95.26 14.973 95.405 0 95.405
    C -14.973 95.405 -29.947 95.26 -39.932 93.746
    C -49.918 92.231 -54.915 89.345 -61.22 81.455
    C -67.524 73.565 -75.136 60.67 -82.623 47.702
    C -90.109 34.735 -97.471 21.695 -101.152 12.29
    C -104.833 2.885 -104.833 -2.885 -101.152 -12.29
    C -97.471 -21.695 -90.109 -34.735 -82.623 -47.702
    C -75.136 -60.67 -67.524 -73.565 -61.22 -81.455
    C -54.915 -89.345 -49.918 -92.231 -39.932 -93.746
    C -29.947 -95.26 -14.973 -95.405 0 -95.405
    C 14.973 -95.405 29.947 -95.26 39.932 -93.746
    Z`,pebble:`M 103.663 -0.968
    C 103.145 2.404 102.429 5.724 101.572 8.976
    C 100.716 12.227 99.687 15.408 98.541 18.512
    C 97.394 21.615 96.103 24.637 94.712 27.578
    C 93.321 30.519 91.81 33.373 90.213 36.147
    C 88.615 38.92 86.917 41.608 85.14 44.215
    C 83.363 46.821 81.5 49.345 79.561 51.786
    C 77.622 54.228 75.607 56.589 73.514 58.864
    C 71.422 61.14 69.258 63.335 67.015 65.438
    C 64.772 67.541 62.458 69.561 60.065 71.48
    C 57.672 73.398 55.208 75.227 52.666 76.942
    C 50.124 78.657 47.513 80.272 44.828 81.761
    C 42.143 83.25 39.391 84.625 36.575 85.864
    C 33.759 87.102 30.883 88.214 27.954 89.178
    C 25.025 90.143 22.046 90.968 19.029 91.641
    C 16.012 92.314 12.959 92.837 9.883 93.206
    C 6.808 93.576 3.711 93.789 0.608 93.851
    C -2.495 93.913 -5.604 93.817 -8.704 93.575
    C -11.804 93.334 -14.894 92.937 -17.964 92.402
    C -21.034 91.866 -24.081 91.182 -27.098 90.367
    C -30.115 89.552 -33.098 88.596 -36.044 87.517
    C -38.989 86.438 -41.893 85.226 -44.753 83.896
    C -47.613 82.566 -50.425 81.111 -53.186 79.54
    C -55.947 77.969 -58.656 76.279 -61.304 74.472
    C -63.953 72.665 -66.543 70.742 -69.061 68.7
    C -71.579 66.658 -74.031 64.503 -76.393 62.224
    C -78.755 59.946 -81.04 57.554 -83.213 55.039
    C -85.386 52.523 -87.466 49.896 -89.409 47.147
    C -91.352 44.398 -93.18 41.54 -94.844 38.569
    C -96.508 35.599 -98.032 32.526 -99.365 29.358
    C -100.697 26.189 -101.863 22.933 -102.812 19.603
    C -103.761 16.273 -104.518 12.876 -105.038 9.437
    C -105.558 5.997 -105.863 2.518 -105.921 -0.968
    C -105.978 -4.455 -105.804 -7.947 -105.382 -11.408
    C -104.959 -14.868 -104.296 -18.297 -103.395 -21.656
    C -102.495 -25.015 -101.355 -28.303 -100 -31.488
    C -98.645 -34.672 -97.063 -37.748 -95.296 -40.693
    C -93.529 -43.638 -91.557 -46.443 -89.438 -49.099
    C -87.319 -51.755 -85.026 -54.248 -82.626 -56.584
    C -80.226 -58.92 -77.688 -61.079 -75.082 -63.086
    C -72.476 -65.093 -69.771 -66.92 -67.032 -68.608
    C -64.293 -70.296 -61.49 -71.814 -58.681 -73.213
    C -55.873 -74.612 -53.031 -75.858 -50.201 -77.009
    C -47.37 -78.16 -44.53 -79.184 -41.707 -80.135
    C -38.885 -81.086 -36.065 -81.937 -33.26 -82.734
    C -30.456 -83.532 -27.658 -84.256 -24.864 -84.938
    C -22.07 -85.62 -19.277 -86.25 -16.473 -86.84
    C -13.669 -87.43 -10.853 -87.98 -8.011 -88.482
    C -5.169 -88.984 -2.3 -89.449 0.608 -89.847
    C 3.517 -90.245 6.466 -90.599 9.461 -90.858
    C 12.457 -91.118 15.503 -91.316 18.593 -91.387
    C 21.684 -91.458 24.826 -91.443 28 -91.268
    C 31.174 -91.092 34.392 -90.801 37.618 -90.319
    C 40.845 -89.838 44.097 -89.21 47.325 -88.369
    C 50.553 -87.528 53.777 -86.514 56.939 -85.274
    C 60.102 -84.034 63.223 -82.602 66.241 -80.942
    C 69.259 -79.283 72.194 -77.422 74.985 -75.345
    C 77.776 -73.269 80.44 -70.993 82.925 -68.524
    C 85.41 -66.056 87.727 -63.403 89.838 -60.59
    C 91.948 -57.776 93.855 -54.804 95.539 -51.71
    C 97.223 -48.616 98.677 -45.397 99.903 -42.098
    C 101.128 -38.798 102.109 -35.413 102.866 -31.988
    C 103.623 -28.563 104.132 -25.093 104.432 -21.62
    C 104.731 -18.148 104.791 -14.668 104.662 -11.217
    C 104.532 -7.766 104.18 -4.341 103.663 -0.968
    Z`,cloud:`M 103.788 -7.624
    C 105.246 -4.278 106.38 -0.787 107.157 2.779
    C 107.933 6.346 108.362 9.99 108.427 13.64
    C 108.492 17.289 108.2 20.946 107.551 24.538
    C 106.902 28.13 105.9 31.658 104.562 35.055
    C 103.225 38.451 101.552 41.715 99.576 44.785
    C 97.601 47.854 95.322 50.728 92.785 53.353
    C 90.249 55.978 87.45 58.35 84.45 60.429
    C 81.45 62.508 78.24 64.288 74.892 65.741
    C 71.543 67.194 68.046 68.312 64.478 69.083
    C 60.91 69.854 56.47 69.082 53.61 70.324
    C 50.75 71.566 49.191 74.892 46.731 76.948
    C 44.272 79.004 41.658 80.909 38.903 82.612
    C 36.149 84.314 33.26 85.826 30.266 87.119
    C 27.273 88.412 24.177 89.491 21.012 90.336
    C 17.848 91.182 14.616 91.797 11.355 92.17
    C 8.095 92.543 4.805 92.676 1.527 92.567
    C -1.752 92.458 -5.02 92.105 -8.238 91.519
    C -11.456 90.932 -14.624 90.108 -17.706 89.064
    C -20.788 88.02 -23.782 86.75 -26.656 85.283
    C -29.531 83.815 -32.262 82.085 -34.891 80.295
    C -37.52 78.505 -39.435 75.48 -42.408 74.572
    C -45.381 73.664 -49.7 74.859 -53.346 74.498
    C -56.992 74.137 -60.625 73.449 -64.166 72.422
    C -67.708 71.396 -71.17 70.047 -74.479 68.381
    C -77.788 66.715 -80.953 64.744 -83.909 62.491
    C -86.865 60.238 -89.619 57.71 -92.114 54.944
    C -94.608 52.179 -96.85 49.18 -98.793 45.998
    C -100.736 42.816 -102.384 39.451 -103.706 35.965
    C -105.028 32.478 -106.023 28.867 -106.678 25.199
    C -107.333 21.531 -107.641 17.803 -107.608 14.084
    C -107.575 10.365 -107.19 6.652 -106.474 3.013
    C -105.759 -0.626 -104.699 -4.193 -103.334 -7.624
    C -101.969 -11.056 -100.28 -14.352 -98.322 -17.459
    C -96.365 -20.565 -94.116 -23.479 -91.647 -26.158
    C -89.178 -28.836 -85.736 -31.054 -83.582 -33.442
    C -81.427 -35.829 -79.572 -38.142 -78.655 -40.837
    C -77.739 -43.531 -78.414 -47.012 -77.886 -50.071
    C -77.359 -53.131 -76.568 -56.159 -75.511 -59.099
    C -74.453 -62.039 -73.138 -64.896 -71.576 -67.618
    C -70.015 -70.34 -68.212 -72.931 -66.192 -75.343
    C -64.172 -77.755 -61.938 -79.992 -59.524 -82.014
    C -57.109 -84.036 -54.515 -85.844 -51.784 -87.41
    C -49.054 -88.975 -46.186 -90.296 -43.229 -91.357
    C -40.273 -92.417 -37.226 -93.211 -34.142 -93.735
    C -31.058 -94.26 -27.933 -94.507 -24.823 -94.487
    C -21.713 -94.467 -18.613 -94.168 -15.578 -93.615
    C -12.543 -93.063 -9.568 -92.239 -6.704 -91.186
    C -3.839 -90.133 -1.082 -88.828 1.527 -87.327
    C 4.135 -85.825 6.538 -83.531 8.874 -82.22
    C 11.209 -80.91 13.371 -79.459 15.817 -79.468
    C 18.263 -79.478 21.274 -81.504 24.133 -82.146
    C 26.991 -82.789 29.924 -83.187 32.876 -83.309
    C 35.828 -83.43 38.805 -83.292 41.749 -82.876
    C 44.693 -82.46 47.611 -81.78 50.443 -80.833
    C 53.276 -79.887 56.03 -78.682 58.651 -77.231
    C 61.272 -75.78 63.765 -74.088 66.082 -72.18
    C 68.399 -70.271 70.542 -68.149 72.473 -65.848
    C 74.403 -63.547 76.121 -61.068 77.599 -58.454
    C 79.076 -55.84 80.31 -53.09 81.284 -50.255
    C 82.257 -47.42 82.966 -44.497 83.406 -41.54
    C 83.846 -38.583 82.616 -35.167 83.905 -32.614
    C 85.194 -30.061 88.913 -28.062 91.346 -25.491
    C 93.779 -22.919 96.365 -20.168 98.449 -17.17
    C 100.534 -14.173 102.33 -10.971 103.788 -7.624
    Z`,droplet:`M 0 -118.65
    C 5.408 -118.65 10.817 -115.405 15.405 -111.625
    C 19.993 -107.846 23.762 -103.532 27.473 -99.1
    C 31.185 -94.668 34.84 -90.117 38.478 -85.571
    C 42.116 -81.025 45.736 -76.484 49.335 -71.921
    C 52.934 -67.357 56.511 -62.772 59.99 -58.114
    C 63.469 -53.455 66.85 -48.724 70.059 -43.877
    C 73.269 -39.029 76.307 -34.066 79.049 -28.942
    C 81.791 -23.817 84.237 -18.531 86.225 -13.069
    C 88.213 -7.607 89.743 -1.969 90.625 3.767
    C 91.507 9.503 91.741 15.337 91.461 21.143
    C 91.18 26.948 90.385 32.726 89.067 38.383
    C 87.749 44.041 85.909 49.58 83.548 54.888
    C 81.186 60.196 78.305 65.273 74.948 70.014
    C 71.591 74.755 67.759 79.159 63.527 83.139
    C 59.295 87.118 54.663 90.672 49.729 93.738
    C 44.795 96.804 39.558 99.382 34.125 101.439
    C 28.692 103.497 23.062 105.034 17.342 106.051
    C 11.622 107.067 5.811 107.562 0 107.562
    C -5.811 107.562 -11.622 107.067 -17.342 106.051
    C -23.062 105.034 -28.692 103.497 -34.125 101.439
    C -39.558 99.382 -44.795 96.804 -49.729 93.738
    C -54.663 90.672 -59.295 87.118 -63.527 83.139
    C -67.759 79.159 -71.591 74.755 -74.948 70.014
    C -78.305 65.273 -81.186 60.196 -83.548 54.888
    C -85.909 49.58 -87.749 44.041 -89.067 38.383
    C -90.385 32.726 -91.18 26.948 -91.461 21.143
    C -91.741 15.337 -91.507 9.503 -90.625 3.767
    C -89.743 -1.969 -88.213 -7.607 -86.225 -13.069
    C -84.237 -18.531 -81.791 -23.817 -79.049 -28.942
    C -76.307 -34.066 -73.269 -39.029 -70.059 -43.877
    C -66.85 -48.724 -63.469 -53.455 -59.99 -58.114
    C -56.511 -62.772 -52.934 -67.357 -49.335 -71.921
    C -45.736 -76.484 -42.116 -81.025 -38.478 -85.571
    C -34.84 -90.117 -31.185 -94.668 -27.473 -99.1
    C -23.762 -103.532 -19.993 -107.846 -15.405 -111.625
    C -10.817 -115.405 -5.408 -118.65 0 -118.65
    Z`,ghost:`M 0 -101.99
    C 4.687 -101.99 9.374 -101.656 14.007 -100.959
    C 18.64 -100.262 23.22 -99.203 27.68 -97.766
    C 32.139 -96.329 36.478 -94.516 40.624 -92.336
    C 44.771 -90.156 48.725 -87.611 52.424 -84.736
    C 56.123 -81.862 59.566 -78.658 62.707 -75.183
    C 65.847 -71.707 68.686 -67.959 71.198 -64.003
    C 73.71 -60.048 75.895 -55.886 77.743 -51.581
    C 79.591 -47.276 81.102 -42.828 82.301 -38.295
    C 83.501 -33.763 84.39 -29.146 84.917 -24.492
    C 85.445 -19.839 85.611 -15.15 85.753 -10.461
    C 85.894 -5.772 86.011 -1.084 86.337 3.592
    C 86.662 8.268 87.197 12.932 87.886 17.571
    C 88.576 22.209 89.422 26.823 90.366 31.416
    C 91.311 36.01 92.354 40.584 93.285 45.179
    C 94.215 49.773 95.033 54.389 95.388 59.066
    C 95.743 63.744 95.636 68.482 94.408 72.962
    C 93.181 77.442 90.834 81.663 87.585 84.954
    C 84.336 88.245 80.187 90.605 75.699 91.943
    C 71.211 93.28 66.385 93.595 61.889 92.665
    C 57.392 91.735 53.226 89.56 49.215 86.946
    C 45.204 84.333 41.349 81.279 37.024 80.364
    C 32.698 79.448 27.902 80.671 23.94 83.082
    C 19.977 85.493 16.848 89.093 12.997 91.732
    C 9.146 94.372 4.573 96.051 0 96.051
    C -4.573 96.051 -9.146 94.372 -12.997 91.732
    C -16.848 89.093 -19.977 85.493 -23.94 83.082
    C -27.902 80.671 -32.698 79.448 -37.024 80.364
    C -41.349 81.279 -45.204 84.333 -49.215 86.946
    C -53.226 89.56 -57.392 91.735 -61.889 92.665
    C -66.385 93.595 -71.211 93.28 -75.699 91.943
    C -80.187 90.605 -84.336 88.245 -87.585 84.954
    C -90.834 81.663 -93.181 77.442 -94.408 72.962
    C -95.636 68.482 -95.743 63.744 -95.388 59.066
    C -95.033 54.389 -94.215 49.773 -93.285 45.179
    C -92.354 40.584 -91.311 36.01 -90.366 31.416
    C -89.422 26.823 -88.576 22.209 -87.886 17.571
    C -87.197 12.932 -86.662 8.268 -86.337 3.592
    C -86.011 -1.084 -85.894 -5.772 -85.753 -10.461
    C -85.611 -15.15 -85.445 -19.839 -84.917 -24.492
    C -84.39 -29.146 -83.501 -33.763 -82.301 -38.295
    C -81.102 -42.828 -79.591 -47.276 -77.743 -51.581
    C -75.895 -55.886 -73.71 -60.048 -71.198 -64.003
    C -68.686 -67.959 -65.847 -71.707 -62.707 -75.183
    C -59.566 -78.658 -56.123 -81.862 -52.424 -84.736
    C -48.725 -87.611 -44.771 -90.156 -40.624 -92.336
    C -36.478 -94.516 -32.139 -96.329 -27.68 -97.766
    C -23.22 -99.203 -18.64 -100.262 -14.007 -100.959
    C -9.374 -101.656 -4.687 -101.99 0 -101.99
    Z`,spark:`M 0 -121.5
    C 27.111 -121.5 30.124 -82.339 56.231 -56.231
    C 82.339 -30.124 121.5 -27.111 121.5 0
    C 121.5 27.111 82.339 30.124 56.231 56.231
    C 30.124 82.339 27.111 121.5 0 121.5
    C -27.111 121.5 -30.124 82.339 -56.231 56.231
    C -82.339 30.124 -121.5 27.111 -121.5 0
    C -121.5 -27.111 -82.339 -30.124 -56.231 -56.231
    C -30.124 -82.339 -27.111 -121.5 0 -121.5
    Z`,pentagon:`M 97.493 3.787
    C 96.447 6.977 95.458 10.067 94.47 13.091
    C 93.481 16.116 92.528 19.077 91.574 22.002
    C 90.621 24.928 89.684 27.821 88.746 30.708
    C 87.807 33.595 86.87 36.475 85.928 39.38
    C 84.987 42.284 84.03 45.207 83.067 48.187
    C 82.103 51.167 81.108 54.19 80.102 57.31
    C 79.097 60.429 78.043 63.62 76.969 66.954
    C 75.895 70.288 75.055 74.027 73.573 77.36
    C 72.092 80.694 70.481 84.126 68.152 86.83
    C 65.823 89.534 63.008 91.74 59.849 93.357
    C 56.689 94.974 53.086 95.817 49.478 96.354
    C 45.87 96.891 41.955 96.494 38.406 96.508
    C 34.858 96.523 31.443 96.517 28.127 96.508
    C 24.811 96.5 21.599 96.514 18.443 96.508
    C 15.288 96.503 12.196 96.511 9.132 96.508
    C 6.068 96.506 3.034 96.508 0 96.508
    C -3.034 96.508 -6.068 96.506 -9.132 96.508
    C -12.196 96.511 -15.288 96.503 -18.443 96.508
    C -21.599 96.514 -24.811 96.5 -28.127 96.508
    C -31.443 96.517 -34.858 96.523 -38.406 96.508
    C -41.955 96.494 -45.87 96.891 -49.478 96.354
    C -53.086 95.817 -56.689 94.974 -59.849 93.357
    C -63.008 91.74 -65.823 89.534 -68.152 86.83
    C -70.481 84.126 -72.092 80.694 -73.573 77.36
    C -75.055 74.027 -75.895 70.288 -76.969 66.954
    C -78.043 63.62 -79.097 60.429 -80.102 57.31
    C -81.108 54.19 -82.103 51.167 -83.067 48.187
    C -84.03 45.207 -84.987 42.284 -85.928 39.38
    C -86.87 36.475 -87.807 33.595 -88.746 30.708
    C -89.684 27.821 -90.621 24.928 -91.574 22.002
    C -92.528 19.077 -93.481 16.116 -94.47 13.091
    C -95.458 10.067 -96.447 6.977 -97.493 3.787
    C -98.539 0.597 -99.668 -2.702 -100.716 -6.133
    C -101.764 -9.564 -103.318 -13.235 -103.735 -16.847
    C -104.152 -20.459 -104.073 -24.094 -103.242 -27.531
    C -102.411 -30.969 -100.926 -34.228 -98.842 -37.154
    C -96.757 -40.081 -93.673 -42.458 -90.884 -44.792
    C -88.096 -47.125 -84.972 -49.1 -82.174 -51.12
    C -79.376 -53.14 -76.702 -55.104 -74.075 -57.004
    C -71.447 -58.905 -68.9 -60.769 -66.381 -62.594
    C -63.862 -64.42 -61.388 -66.224 -58.924 -68.012
    C -56.46 -69.801 -54.011 -71.58 -51.553 -73.367
    C -49.095 -75.155 -46.625 -76.944 -44.125 -78.764
    C -41.625 -80.585 -39.085 -82.418 -36.491 -84.311
    C -33.897 -86.203 -31.235 -88.117 -28.488 -90.125
    C -25.741 -92.133 -22.924 -94.335 -19.919 -96.351
    C -16.913 -98.367 -13.809 -100.865 -10.437 -102.186
    C -7.066 -103.506 -3.534 -104.213 0 -104.213
    C 3.534 -104.213 7.066 -103.506 10.437 -102.186
    C 13.809 -100.865 16.913 -98.367 19.919 -96.351
    C 22.924 -94.335 25.741 -92.133 28.488 -90.125
    C 31.235 -88.117 33.897 -86.203 36.491 -84.311
    C 39.085 -82.418 41.625 -80.585 44.125 -78.764
    C 46.625 -76.944 49.095 -75.155 51.553 -73.367
    C 54.011 -71.58 56.46 -69.801 58.924 -68.012
    C 61.388 -66.224 63.862 -64.42 66.381 -62.594
    C 68.9 -60.769 71.447 -58.905 74.075 -57.004
    C 76.702 -55.104 79.376 -53.14 82.174 -51.12
    C 84.972 -49.1 88.096 -47.125 90.884 -44.792
    C 93.673 -42.458 96.757 -40.081 98.842 -37.154
    C 100.926 -34.228 102.411 -30.969 103.242 -27.531
    C 104.073 -24.094 104.152 -20.459 103.735 -16.847
    C 103.318 -13.235 101.764 -9.564 100.716 -6.133
    C 99.668 -2.702 98.539 0.597 97.493 3.787
    Z`,octopus:`M 0 -101.822
    C 3.747 -101.822 7.493 -101.605 11.213 -101.163
    C 14.934 -100.722 18.627 -100.055 22.265 -99.161
    C 25.903 -98.267 29.485 -97.145 32.981 -95.797
    C 36.476 -94.45 39.885 -92.878 43.176 -91.09
    C 46.468 -89.302 49.642 -87.297 52.669 -85.09
    C 55.696 -82.884 58.575 -80.475 61.279 -77.882
    C 63.982 -75.29 66.51 -72.514 68.836 -69.578
    C 71.162 -66.642 73.286 -63.546 75.185 -60.317
    C 77.083 -57.089 78.757 -53.727 80.186 -50.266
    C 81.616 -46.804 82.803 -43.241 83.732 -39.613
    C 84.66 -35.984 85.331 -32.29 85.749 -28.568
    C 86.167 -24.846 86.332 -21.095 86.208 -17.35
    C 86.084 -13.605 85.671 -9.866 85.03 -6.185
    C 84.389 -2.504 83.519 1.118 82.706 4.811
    C 81.894 8.504 81.138 12.268 81.544 15.9
    C 81.95 19.532 83.518 23.032 85.732 26.015
    C 87.946 28.997 90.806 31.463 93.636 33.932
    C 96.466 36.401 99.267 38.874 101.723 41.705
    C 104.179 44.536 106.291 47.725 107.343 51.246
    C 108.394 54.766 108.386 58.619 107.526 62.244
    C 106.667 65.87 104.956 69.268 102.524 72.064
    C 100.093 74.86 96.941 77.054 93.453 78.293
    C 89.966 79.531 86.144 79.814 82.475 79.273
    C 78.806 78.732 75.29 77.367 71.948 75.616
    C 68.607 73.866 65.438 71.73 61.888 70.879
    C 58.337 70.028 54.404 70.461 51.594 72.487
    C 48.784 74.513 47.096 78.131 45.343 81.561
    C 43.59 84.99 41.772 88.23 39.296 90.955
    C 36.819 93.679 33.683 95.888 30.136 96.932
    C 26.589 97.975 22.63 97.853 19.205 96.633
    C 15.78 95.413 12.89 93.095 9.778 90.799
    C 6.666 88.503 3.333 86.229 0 86.229
    C -3.333 86.229 -6.666 88.503 -9.778 90.799
    C -12.89 93.095 -15.78 95.413 -19.205 96.633
    C -22.63 97.853 -26.589 97.975 -30.136 96.932
    C -33.683 95.888 -36.819 93.679 -39.296 90.955
    C -41.772 88.23 -43.59 84.99 -45.343 81.561
    C -47.096 78.131 -48.784 74.513 -51.594 72.487
    C -54.404 70.461 -58.337 70.028 -61.888 70.879
    C -65.438 71.73 -68.607 73.866 -71.948 75.616
    C -75.29 77.367 -78.806 78.732 -82.475 79.273
    C -86.144 79.814 -89.966 79.531 -93.453 78.293
    C -96.941 77.054 -100.093 74.86 -102.524 72.064
    C -104.956 69.268 -106.667 65.87 -107.526 62.244
    C -108.386 58.619 -108.394 54.766 -107.343 51.246
    C -106.291 47.725 -104.179 44.536 -101.723 41.705
    C -99.267 38.874 -96.466 36.401 -93.636 33.932
    C -90.806 31.463 -87.946 28.997 -85.732 26.015
    C -83.518 23.032 -81.95 19.532 -81.544 15.9
    C -81.138 12.268 -81.894 8.504 -82.706 4.811
    C -83.519 1.118 -84.389 -2.504 -85.03 -6.185
    C -85.671 -9.866 -86.084 -13.605 -86.208 -17.35
    C -86.332 -21.095 -86.167 -24.846 -85.749 -28.568
    C -85.331 -32.29 -84.66 -35.984 -83.732 -39.613
    C -82.803 -43.241 -81.616 -46.804 -80.186 -50.266
    C -78.757 -53.727 -77.083 -57.089 -75.185 -60.317
    C -73.286 -63.546 -71.162 -66.642 -68.836 -69.578
    C -66.51 -72.514 -63.982 -75.29 -61.279 -77.882
    C -58.575 -80.475 -55.696 -82.884 -52.669 -85.09
    C -49.642 -87.297 -46.468 -89.302 -43.176 -91.09
    C -39.885 -92.878 -36.476 -94.45 -32.981 -95.797
    C -29.485 -97.145 -25.903 -98.267 -22.265 -99.161
    C -18.627 -100.055 -14.934 -100.722 -11.213 -101.163
    C -7.493 -101.605 -3.747 -101.822 0 -101.822
    Z`,flower:`M 0 -110.293
    C 11.009 -110.293 22.018 -104.288 28.19 -96.282
    C 34.362 -88.275 35.696 -78.267 37.594 -71.441
    C 39.492 -64.616 41.953 -60.973 45.296 -58.544
    C 48.64 -56.115 52.865 -54.9 59.942 -55.204
    C 67.02 -55.508 76.951 -57.332 86.473 -53.937
    C 95.995 -50.541 105.108 -41.926 108.51 -31.456
    C 111.912 -20.986 109.603 -8.66 103.895 -0.316
    C 98.188 8.028 89.082 12.39 83.177 16.304
    C 77.272 20.218 74.568 23.685 73.291 27.615
    C 72.014 31.545 72.164 35.939 74.641 42.576
    C 77.117 49.214 81.92 58.095 81.633 68.2
    C 81.346 78.305 75.969 89.634 67.063 96.105
    C 58.156 102.576 45.72 104.189 36.021 101.339
    C 26.322 98.489 19.359 91.177 13.812 86.77
    C 8.265 82.364 4.132 80.864 0 80.864
    C -4.132 80.864 -8.265 82.364 -13.812 86.77
    C -19.359 91.177 -26.322 98.489 -36.021 101.339
    C -45.72 104.189 -58.156 102.576 -67.063 96.105
    C -75.969 89.634 -81.346 78.305 -81.633 68.2
    C -81.92 58.095 -77.117 49.214 -74.641 42.576
    C -72.164 35.939 -72.014 31.545 -73.291 27.615
    C -74.568 23.685 -77.272 20.218 -83.177 16.304
    C -89.082 12.39 -98.188 8.028 -103.895 -0.316
    C -109.603 -8.66 -111.912 -20.986 -108.51 -31.456
    C -105.108 -41.926 -95.995 -50.541 -86.473 -53.937
    C -76.951 -57.332 -67.02 -55.508 -59.942 -55.204
    C -52.865 -54.9 -48.64 -56.115 -45.296 -58.544
    C -41.953 -60.973 -39.492 -64.616 -37.594 -71.441
    C -35.696 -78.267 -34.362 -88.275 -28.19 -96.282
    C -22.018 -104.288 -11.009 -110.293 0 -110.293
    Z`};var Ln="circle";function j(t,e,o=0,n=ee){let r;function s(){return r??=In(gn[t],t==="circle"),r}return{id:t,color:e,faceY:o,travel:n,zoom:1,shiftY:0,get radii(){return s().radii},get safeRadii(){return s().safeRadii}}}var Pi=[j("circle",Qe),j("triangle","orange",.09,[.51,.51]),j("diamond","green",0,[.64,.57]),j("squircle","purple"),j("capsule","pink",0,[.74,.52]),j("hexagon","turquoise"),j("pebble","brown"),j("cloud","blue",0,[.67,.61]),j("droplet","turquoise",.06,[.57,.53]),j("ghost","purple",-.05,[.67,.64]),j("spark","red",0,[.45,.41]),j("pentagon","pink",.04,[.69,.63]),j("octopus","orange",-.06,[.61,.62]),j("flower","amber",.01,[.4,.35])],Di=lt(Pi);function Nn(t){let e=typeof t=="string"?Di(t):t;if(!e||typeof e!="object")throw new TypeError("Invalid shape");return{shape:Sn(e),color:e.color??Qe}}q();Ct();q();var wn=`#version 300 es
precision highp float;

const int RADIAL_SAMPLES = ${U};
const float TAU = ${Y};
const float ANTIALIAS_HALF_WIDTH = 0.69;
const float MIN_PIXEL_WIDTH = 1e-6;
const float ANGLE_EPSILON = 1e-8;

in vec2 p;
uniform vec4 radii[RADIAL_SAMPLES / 4];
uniform vec3 ink;
out vec4 result;

float coverage(float distanceToEdge) {
  vec2 gradient = vec2(dFdx(distanceToEdge), dFdy(distanceToEdge));
  float w = ANTIALIAS_HALF_WIDTH * max(length(gradient), MIN_PIXEL_WIDTH);
  return 1.0 - smoothstep(-w, w, distanceToEdge);
}

float sampleAt(int index) {
  int wrapped = index & (RADIAL_SAMPLES - 1);
  return radii[wrapped >> 2][wrapped & 3];
}

float radiusAt(vec2 v) {
  float sampleIndex = atan(v.y, v.x + ANGLE_EPSILON) * (float(RADIAL_SAMPLES) / TAU);
  int i = int(floor(sampleIndex));
  float t = fract(sampleIndex);
  float a = sampleAt(i - 1);
  float b = sampleAt(i);
  float c = sampleAt(i + 1);
  float d = sampleAt(i + 2);

  float m0 = 0.5 * (c - a);
  float m1 = 0.5 * (d - b);
  float quadratic = 3.0 * (c - b) - 2.0 * m0 - m1;
  float cubic = 2.0 * (b - c) + m0 + m1;
  return b + t * (m0 + t * (quadratic + t * cubic));
}

void main() {
  float mask = coverage(length(p) - radiusAt(p));
  result = vec4(ink, 1.0) * mask;
}
`;_t();var Fi=1.125;function On(t,e){let o,{place:n,path:r,drawPath:s}=e;function a(c,f,i){let{transform:l,eyes:u,body:{radii:d}}=c,p=Tt*f/Math.min(l.scaleX,l.scaleY);function E(){i&&t.bindVertexArray(null)}return{body(m){i?.(),o??=nt(t,rt,wn);let A=o,T=Math.max(...d)*Fi+p;n(A,l,f),A.set("bounds",0,0,T,T),A.setArray("radii",d,4),A.set("ink",...m),t.drawArrays(t.TRIANGLE_STRIP,0,4),E()},eyes(m){if(u.length){i?.(),n(r,l,f);for(let A of u)s(A.points,m,p);E()}}}}return{prepare:a,dispose:()=>o?.dispose()}}var Gi=Symbol("material");function Mt(t){return t[Gi]}function Pn(t,e){let o=On(t,e);return{drawBody(n,r,s){let a=o.prepare(n,s);a.body(r.body),a.eyes(r.eyes)},dispose:o.dispose}}var yo="flat",Ne={type:yo},vo={flat:Ne,plush:{type:"plush",brush:!1},sticker:{type:"sticker"},matrix:{type:"matrix"}},ia={type:"plush",brush:!0},ca={plush:()=>Promise.resolve().then(()=>(xr(),Ir)).then(t=>t.createPlush),sticker:()=>Promise.resolve().then(()=>(wr(),br)).then(t=>t.createSticker),matrix:()=>Promise.resolve().then(()=>(kr(),Hr)).then(t=>t.createMatrix)},Ur=new Map;function zr(t){if(typeof t=="string")return Object.hasOwn(vo,t)?vo[t]:void 0;if(t?.type==="custom"&&typeof Mt(t)=="function")return t;if(t?.type==="plush"){if(it(t,["type","brush"],"plush"),t.brush!==void 0&&typeof t.brush!="boolean")throw new TypeError("Expected a boolean for plush.brush");return t.brush?ia:vo.plush}}function So(t){return t.type==="custom"?t.contact:t.type==="plush"&&t.brush}function Br(t){if(t.type==="custom")return Mt(t);let{type:e}=t;return e==="flat"?Pn:Ur.get(e)??ca[e]().then(o=>(Ur.set(e,o),o))}function Wr(t,e){if(t===e)return!0;if(t.type!=="custom"||e.type!=="custom"||Mt(t)!==Mt(e))return!1;let o=t.options,n=e.options;return Object.keys(o).every(r=>Object.is(Reflect.get(o,r),Reflect.get(n,r)))}z();var aa=21,la=15,fa=.07,be={yaw:0,pitch:0,mix:0,spin:0,wander:1,blink:1};function qr(t,e,o){return o===0?be:{...be,yaw:t/o*aa,pitch:e/o*-la,mix:o,wander:S(1,fa,o)}}function Vr({yaw:t,pitch:e,roll:o},n){return{yaw:S(t,n.yaw,n.mix)-n.spin,pitch:S(e,n.pitch,n.mix),roll:o}}var ua={natural:{time:1,energy:1,soft:[]},focus:{time:.81,energy:.84,soft:["startle","hop"]},curious:{time:1.08,energy:1.11,soft:["hop"]},unsure:{time:1.09,energy:.88,soft:["work","startle","stretch"]},smile:{time:.96,energy:.96,soft:["think","shake","startle","wink","stretch"]},surprise:{time:.9,energy:.9,soft:["idle","think","speak","nod","shake","laugh"]},concern:{time:1.18,energy:.78,soft:["work","startle","laugh"]},firm:{time:.94,energy:.91,soft:[]},drowsy:{time:1.24,energy:.76,soft:["nod","tilt"]}},da=.68,pa=1.08;function Ro(t,e,o,n=!0){let r=se(t),s=r?.preset??ie(t),a=ua[s],c=a.soft.some(f=>f===e);return{expression:s,blink:r?.blink,gain:n?(o?1:r?.amplitude??a.energy)*(c?da:1):1,time:o||!n?1:(r?.durationScale??a.time)*(c?pa:1)}}q();z();var Lo=.36,Ea=.09,Xr=1-Lo,ha=.23,ma=.64,St={smileBend:.08,smileWidth:.06,round:.14,height:.22,gap:.035},we={minWidth:.283,height:.092,widthScale:.98,tiltScale:.22},go={scale:.94,bend:.89},Yr=Q(.417,.108,0,-.08,.019),Aa=ot(.404,.1,8,.071,.044),Ta=ot(.29,.086,5,.012,.052),Ca={x:0,y:0,turn:0,squash:0,scale:1,ground:0},_a=.582,Ia=ot(.433,.106,0,-.097,.018),xa={reach:Q(.405,.105,0,-.028,.021),grin:Q(.411,.11,0,.083,.007),peek:Q(.336,.096,0,-.026,.04)};function Kr(t,e,o){let{look:n}=t,{expression:r,gain:s}=e,{progress:a,duration:c,elapsed:f,takeover:i}=o,l=(y,L,R,w)=>dt(a,y,L,R,w),u=(y=0,L=1)=>(1-Math.cos(Y*(L*a+y)))/2,d=t.stance??Ca,p=t.stance?l(0,ha,ma,1):1,E=i*p,m=1-E;function A({x:y=0,y:L=0,turn:R=0,squash:w=0,scale:P=1,ground:D=d.ground},B=t.stance?i:1){let V=D==="plant";if(V&&a===0)return;let _=V?t.footOffset?.()??0:d.y*m;g.stance={x:y*s+d.x*m,y:L*s+_,turn:R*s+d.turn*m,squash:w*s+d.squash*m,scale:S(1,P,s)*S(d.scale,1,E),ground:V?1:S(d.ground,D,B*p)}}function T(y,L,R=1,w=g.gaze.roll){let{gaze:P}=g;g.gaze={yaw:S(P.yaw,y,R),pitch:S(P.pitch,L,R),roll:S(P.roll,w,R)}}function h(y){let{eyes:L}=g;g.eyes=[y(L[0],0),y(L[1],1)]}function C(y,L=0){h(R=>{if(r==="smile")return{...R,bend:(R.bend??0)*(1+St.smileBend*y),width:R.width*(1+St.smileWidth*y)};let w=r==="surprise";return{...R,width:R.width*(1+(w?St.round:L)*y),height:R.height*(1+(w?St.round:St.height)*y)}}),g.gap+=St.gap*y}function I(y,L,R){if(R==="wink"){if(r==="smile"||r==="drowsy"||r==="unsure"){let w=Ta[L];return{...w,dy:(y.dy??0)+(w.dy??0)}}return Aa[L]}if(R!=="blink")return xa[R];if(e.blink){let w=e.blink(y,L===0?"left":"right");if(!ce(w))throw new RangeError("Invalid blink target");return w}return r==="smile"?{...y,width:y.width*go.scale,height:y.height*go.scale,bend:(y.bend??0)*go.bend}:r==="drowsy"?{...Yr,dy:(y.dy??0)+(Yr.dy??0)}:Q(Math.max(we.minWidth,y.width*we.widthScale),we.height,y.tilt*we.tiltScale,0,y.dy)}function v(y,L=-1,R="blink"){y>0&&h((w,P)=>L===-1||P===L?re(w,I(w,P,R),y):w)}function b(y,L,R=c){let w=f%R,P=y-Lo*L;return t.suppressBlink?.(P-w)?0:dt(w,P,y,y+Ea*L,y+Xr*L)*n.blink}let g={gaze:t.gaze,eyes:t.eyes,gap:t.gap,stance:d,look:n,expression:r,get direction(){if(t.direction===void 0)throw new TypeError("Only actions have a direction");return t.direction},level:t.level,input:t.input??0,idleOffset:t.idleOffset??0,gain:s,bump:l,wave:u,move:A,aim:T,changeEyes:h,liftEyes:C,shut:v,blink:b,scheduleBlink(y){it(y,["at","duration"],"blink");let L=ct(y.duration,"blink duration",Number.MIN_VALUE,c),R=ct(y.at,"blink peak",L*Lo,c-L*Xr);v(b(R,L))},rest(){g.eyes=Ia,g.gap=_a}};return g}var va=.41;function H(t){let{id:e,duration:o,poster:n,loop:r=!0,follow:s=!1,takeover:a=0,adapt:c=!0}=t;function f(l,u){let d=Math.max(0,l),p=(r?d%o:Math.min(d,o))/o,E=Ro(u.character,e,r,c),m=Kr(u,E,{progress:p,duration:o,elapsed:d,takeover:a});s&&(m.gaze=Vr(m.gaze,u.look)),t.pose(p,m);let{gaze:A,gap:T,eyes:h,stance:C}=m;return{gaze:A,gap:T,eyes:h,stance:C}}function i(l){return o*Ro(l,e,r,c).time}return{id:e,duration:o,durationFor:i,follow:s,pose:f,posterFor:l=>n*(l?i(l):o),morph:t.morph,handoffLimit:t.handoffLimit??va,allowActions:t.allowActions??!0,direction:t.direction,protectBlink:t.protectBlink}}var ya=Symbol("clip");function No(t,e){return t?.kind===e?t[ya]:void 0}var Oe={yaw:29,pitch:6,roll:2,retainPitch:.53},Pe={x:.069,y:-.017,turn:3.5,squash:-.015},Zr=H({id:"glance",duration:.74,morph:.305,poster:.4,loop:!1,takeover:.33,direction:"opposite",pose(t,e){let o=e.direction,n=e.bump(0,.271,.498,.868),r=e.bump(.1,.318,.523,.963)-.073*e.bump(.75,.889,.889,1);e.aim(Oe.yaw*o,e.gaze.pitch*Oe.retainPitch+Oe.pitch,n,Oe.roll*o),e.move({x:Pe.x*r*o,y:Pe.y*r,turn:Pe.turn*r*o,squash:Pe.squash*r,ground:0}),e.expression==="curious"&&e.liftEyes(.66*e.bump(.03,.16,.26,.49))}});z();var Sa=.232,Ra=.468,bo=.08,jr={x:.041,y:-.218},ga=.015,wo={coil:-1.6,flight:4.8,land:-1.9},$r={rise:9,land:-3.5},qt={coil:.119,push:-.039,stretch:-.034,land:.101,rebound:-.019},Qr=H({id:"hop",duration:.86,morph:.21,poster:.47,loop:!1,takeover:.82,pose(t,e){let o=e.bump(0,.141,.146,.305),n=e.bump(.158,.322,.322,.452),r=e.bump(.626,.769,.769,.903),s=e.bump(.811,.909,.909,1),a=X((t-Sa)/Ra),c=Math.min(a,1-a),f=c<bo?c**2*(2-c/bo)/bo:c,i=4*f*(1-f),l=e.bump(.05,.25,.355,.716),u=e.bump(.514,.621,.63,.767);if(e.aim(e.gaze.yaw,e.gaze.pitch+$r.rise*l+$r.land*r),e.move({x:jr.x*i,y:jr.y*i,turn:wo.coil*o+wo.flight*i+wo.land*r,squash:qt.coil*o+qt.push*n+qt.stretch*u+qt.land*r+qt.rebound*s,ground:1-i}),e.expression==="smile"){let d=ga*e.bump(.161,.355,.55,.715);e.changeEyes(p=>({...p,bend:(p.bend??0)+d}))}}});var La=.157,Na=.205,Oo={x:.012,turn:.93,yaw:4.5},Jr={squash:.019,pitch:1.7},ts=H({id:"idle",duration:7.6,morph:.3,poster:0,follow:!0,pose(t,e){let o=.62*e.wave(0,2)+.38*e.wave(0,3),n=e.bump(.12,.19,.337,.43)-e.bump(.635,.68,.81,.93);e.move({x:Oo.x*n,turn:Oo.turn*n,squash:-Jr.squash*o,ground:1}),e.aim(e.gaze.yaw+Oo.yaw*n*e.look.wander,e.gaze.pitch+Jr.pitch*o*e.look.wander),e.shut(e.blink(1.86+e.idleOffset,La)+e.blink(5.93-e.idleOffset,Na))}});z();var Vt={width:.092,height:.017,bend:.048,bounce:.018,gap:.702},es={rest:9,lift:5},os={first:-3.8,second:3},ns={beat:.075,grin:-.032},rs=H({id:"laugh",duration:1.05,morph:.24,poster:.23,loop:!1,takeover:.51,protectBlink:{until:.8},pose(t,e){let o=e.bump(0,.169,.636,.991),n=e.bump(.054,.222,.236,.379),r=.67*e.bump(.339,.501,.523,.713),s=n+r,c=(e.expression==="concern"?.36:e.expression==="firm"?.67:.92)*o;e.shut(c,-1,"grin"),e.changeEyes(f=>({...f,width:f.width+Vt.width*c,height:f.height+Vt.height*c,bend:(f.bend??0)+Vt.bend*c+Vt.bounce*s})),e.gap=S(e.gap,Vt.gap,c),e.aim(0,es.rest+es.lift*s,c,0),e.move({turn:os.first*n+os.second*r,squash:ns.beat*s+ns.grin*o,ground:"plant"})}});z();var ba=.148,Po={x:-.043,turn:-5.1,scale:1.054},Xt={x:-.037,y:.009,turn:-3.6,squash:.024,scale:.032},ss={rest:.42,extra:.31},wa=.013,Yt={yaw:-4.5,lean:-3.5,pitch:1,breath:.95,roll:1.5},is=H({id:"listen",duration:4.8,morph:.26,poster:.55,pose(t,e){let o=.74*e.bump(.04,.142,.22,.38)+e.bump(.43,.48,.65,.78)+.61*e.bump(.79,.836,.86,.98),n=S(o,e.level??0,e.input),r=e.wave(0,2);e.aim(Yt.yaw+Yt.lean*n,Yt.pitch+Yt.breath*r,.96,Yt.roll),e.liftEyes(ss.rest+ss.extra*n),e.move({x:Po.x+Xt.x*n,y:Xt.y*n,turn:Po.turn+Xt.turn*n,squash:Xt.squash*n-wa*r,scale:Po.scale+Xt.scale*n}),e.shut(e.blink(1.94,ba)*(1-n))}});var Do={anticipation:4,dip:-22,settle:3},Oa=2.1,De={dip:.114,focus:.013,anticipation:-.013,settle:-.019},cs=H({id:"nod",duration:.62,morph:.235,handoffLimit:.48,poster:.38,loop:!1,takeover:.12,pose(t,e){let o=e.bump(.083,.351,.412,.79),n=e.bump(.016,.32,.37,.74),r=e.bump(0,.105,.105,.21),s=e.bump(.611,.786,.786,1);e.aim(e.gaze.yaw,e.gaze.pitch+Do.anticipation*r+Do.dip*n+Do.settle*s);let a=e.expression==="focus"?De.focus*e.bump(.11,.33,.4,.58):0,c=e.expression==="smile"?Oa*e.bump(.06,.32,.5,.91):0;e.expression==="drowsy"&&e.shut(.76*e.bump(.08,.36,.45,.73));let f=De.dip*o+a+De.anticipation*r+De.settle*s;e.move({turn:c,squash:f,ground:"plant"})}});var Me={yaw:25,curiousYaw:28,pitch:16,roll:-3},Kt={x:-.065,y:.112,turn:-3,squash:.102,shrink:.05},Fe={x:.179,y:-.053,turn:9.4,squash:-.019},Pa=.49,as=H({id:"peek",duration:1.46,morph:.24,poster:.48,loop:!1,direction:"same",takeover:.66,protectBlink:{until:.55},pose(t,e){let o=e.bump(0,.19,.25,.6),n=e.bump(.235,.501,.659,.98),r=e.bump(.303,.551,.697,1),s=e.bump(.044,.154,.2,.297),a=e.bump(.061,.171,.34,.477),c=e.bump(.169,.335,.692,.916),f=e.direction,i=e.expression==="curious",l=i?0:e.expression==="unsure"?1:+(f>0);e.shut(s,l,"peek"),e.shut(a,1-l,"peek"),e.aim((i?Me.curiousYaw:Me.yaw)*f,Me.pitch,c,Me.roll*f),e.move({x:(Kt.x*o+Fe.x*n)*f,y:Kt.y*o+Fe.y*n,turn:(Kt.turn*o+Fe.turn*r)*f,squash:Kt.squash*o+Fe.squash*n,scale:1-Kt.shrink*o,ground:Pa})}});z();var Da=.023,Ge={yaw:19,pitch:-3,concern:-6,centering:.72},Mo={x:.082,turn:5.25,squash:.024};function ls(t){return dt(t,0,.154,.154,.3)-.87*dt(t,.195,.37,.37,.508)+.51*dt(t,.366,.553,.553,.715)-.26*dt(t,.563,.748,.748,.95)}var fs=H({id:"shake",duration:.96,morph:.27,poster:.155,loop:!1,direction:"same",takeover:.46,pose(t,e){let o=e.direction*ls(t),n=Da*Math.sin(Math.PI*t),r=e.direction*ls(t+n),s=e.bump(0,.14,.77,1);e.aim(e.gaze.yaw*(1-Ge.centering*s)+Ge.yaw*r*e.gain,e.gaze.pitch+Ge.pitch*s+(e.expression==="concern"?Ge.concern*s:0),1,e.gaze.roll*(e.expression==="firm"?1-s:1)),e.move({x:Mo.x*o,turn:Mo.turn*o,squash:Mo.squash*s,ground:"plant"})}});q();z();var us=.415,Fo={yaw:-4,pitch:-13,roll:1},Go={x:-.044,turn:-9.5,squash:.142},Ho={pitch:1.5,turn:1.4,squash:.059},ds=H({id:"sleep",duration:4.4,morph:.46,poster:.2,allowActions:!1,pose(t,e){let o=F(t,0,us)-F(t,us,1),n=Math.sin(Y*t);e.rest(),e.aim(Fo.yaw,Fo.pitch+Ho.pitch*o,1,Fo.roll),e.move({x:Go.x,turn:Go.turn+Ho.turn*n,squash:Go.squash-Ho.squash*o,ground:1})}});z();var Ma=.196,Fa=.18,Ga=6.4,Ha=2,ko={yaw:2.2,pitch:4,lift:.21},Uo={yaw:-1.5,pitch:-2.6,lift:.09},ps={turn:.46,scale:.009},He={x:.032,turn:1.55,squash:-.009,scale:.017},ke={x:.008,turn:.42,squash:-.005,scale:.012},Es=H({id:"speak",duration:5.2,morph:.32,poster:.18,pose(t,e){let o=e.level??0,n=S(e.bump(0,.138,.188,.417),o,e.input),r=(1-e.input)*e.bump(.456,.612,.708,.963);e.aim(ko.yaw*n+Uo.yaw*r,Ha+ko.pitch*n+Uo.pitch*r,.94,0),e.liftEyes(ko.lift*n+Uo.lift*r);let s=e.blink(2.28,Ma),a=(1-o)*e.blink(4.02,Fa,Ga);e.shut(S(s,a,e.input));let c=S(e.bump(0,.13,.81,1),o,e.input),f=S(e.bump(.016,.166,.21,.455),o,e.input),i=(1-e.input)*e.bump(.472,.648,.721,.974);e.move({x:He.x*f+ke.x*i,turn:ps.turn*c+He.turn*f+ke.turn*i,squash:He.squash*f+ke.squash*i,scale:1+ps.scale*c+He.scale*f+ke.scale*i,ground:1})}});z();var zo={yaw:8,pitch:6,roll:1},Ue={narrow:.27,height:.204,widen:.28,gap:.028},hs={y:.014,squash:.02},Zt={x:-.148,y:-.153,turn:-7.8,squash:-.049,shrink:.077},ze={x:.015,y:.027,turn:1.1,squash:.024},ms=H({id:"startle",duration:.7,morph:.29,poster:.29,loop:!1,takeover:.76,protectBlink:{until:.62},pose(t,e){let o=e.bump(0,.077,.077,.163),n=e.bump(.048,.232,.406,.877),r=e.bump(.012,.158,.507,.961),s=e.bump(.64,.81,.81,1);e.aim(zo.yaw,zo.pitch,.63*r,zo.roll),e.expression==="smile"?e.changeEyes(a=>({...a,bend:(a.bend??0)*(1-r),width:a.width*(1-Ue.narrow*r),height:a.height+Ue.height*r,oval:S(a.oval??0,1,r)})):e.liftEyes(.99*r,Ue.widen),e.move({x:Zt.x*n+ze.x*s,y:Zt.y*n+hs.y*o+ze.y*s,turn:Zt.turn*n+ze.turn*s,squash:hs.squash*o+Zt.squash*n+ze.squash*s,scale:1-Zt.shrink*n,ground:0}),e.expression==="surprise"&&(e.gap+=Ue.gap*e.bump(.087,.18,.42,.75))}});var As={lift:11,dip:-7},ka=-.084,Bo={coil:2.3,bend:-8.6,sigh:1.8},Wo={coil:.071,reach:-.124,sigh:.043},Ts=H({id:"stretch",duration:1.96,morph:.28,poster:.53,loop:!1,takeover:.86,protectBlink:{until:.83},pose(t,e){let o=e.bump(0,.135,.135,.311),n=e.bump(.148,.442,.572,.827),r=e.bump(.307,.583,.616,.88),s=e.bump(.677,.814,.82,1),a=e.bump(.037,.213,.627,.825);e.shut(a,-1,"reach"),e.aim(0,As.lift,a,0),e.expression==="drowsy"&&e.aim(e.gaze.yaw,e.gaze.pitch+As.dip*e.bump(.71,.806,.832,1)),e.move({x:ka*r,turn:Bo.coil*o+Bo.bend*r+Bo.sigh*s,squash:Wo.coil*o+Wo.reach*n+Wo.sigh*s,ground:"plant"})}});var Ua=.172,za=.163,mt={yaw:-21,sweep:40,pitch:24,rise:3,dip:6,roll:-3,twist:6},Rt={x:-.05,travel:.094,y:-.036,turn:-6.2,sweep:13.4,squash:-.012},Cs=H({id:"think",duration:5.6,morph:.32,poster:.57,pose(t,e){let o=e.bump(.31,.394,.675,.797),n=e.bump(.325,.459,.691,.867),r=e.bump(.47,.61,.69,.755),s=e.wave(.05,2);e.aim(mt.yaw+mt.sweep*o,mt.pitch+mt.rise*s-mt.dip*r,.94,mt.roll+mt.twist*o),e.move({x:Rt.x+Rt.travel*n,y:Rt.y*s,turn:Rt.turn+Rt.sweep*n,squash:Rt.squash*s}),e.shut(e.blink(1.69,Ua)+e.blink(4.34,za))}});var jt={yaw:-3,pitch:4.8,curiousPitch:9.2,roll:-3.2,lift:.054},$t={x:.104,y:.018,turn:13,squash:.021,ground:.28},_s=H({id:"tilt",duration:1.08,morph:.27,poster:.47,loop:!1,takeover:.2,pose(t,e){let o=e.bump(.1,.338,.638,.965)-.107*e.bump(0,.104,.104,.212)-.05*e.bump(.771,.889,.889,1),n=e.bump(0,.187,.731,1),r=e.expression==="curious"?jt.curiousPitch:jt.pitch;if(e.aim(e.gaze.yaw+jt.yaw*n,e.gaze.pitch+r*n,1,e.gaze.roll+jt.roll*o),e.move({x:$t.x*o,y:$t.y*o,turn:$t.turn*o,squash:$t.squash*o,ground:$t.ground}),e.expression==="unsure"){let s=jt.lift*e.bump(.08,.27,.56,.94);e.changeEyes((a,c)=>c===0?{...a,dy:(a.dy??0)-s}:a)}}});var Qt={x:.018,y:-.017,turn:3.6,rebound:.52,squash:.012},Is=H({id:"wink",duration:.48,morph:.18,poster:.35,loop:!1,takeover:0,protectBlink:{until:1,tail:.12},pose(t,e){let o=e.bump(.063,.263,.45,.76),n=e.bump(.008,.339,.466,.973),r=e.bump(.7,.837,.837,1),s=e.expression==="unsure"?-1:1;e.shut(o,+(s>0),"wink"),e.move({x:s*Qt.x*n,y:Qt.y*n,turn:s*(Qt.turn*n-Qt.rebound*r),squash:Qt.squash*o})}});z();var Ba=.145,Be={yaw:-18,sweep:36,pitch:-13,drop:8},qo={x:-.032,turn:-1.8,squash:.047},We={x:.075,y:.011,turn:3.9,squash:.022},xs=H({id:"work",duration:3.2,morph:.36,poster:.315,pose(t,e){let o=.54*F(t,.085,.165)+.46*F(t,.241,.321)-F(t,.376,.444),n=.63*F(t,.524,.594)+.29*F(t,.684,.747)-.92*F(t,.809,.886),r=e.bump(.38,.457,.783,.864),s=e.bump(.109,.35,.36,.526)+e.bump(.53,.756,.8,.967);e.aim(Be.yaw+Be.sweep*(o+n),Be.pitch-Be.drop*r,.96,0),e.move({x:qo.x+We.x*s,y:We.y*r,turn:qo.turn+We.turn*s,squash:qo.squash+We.squash*r,ground:1}),e.shut(e.blink(2.96,Ba))}});var vs=[ts,is,Cs,xs,Es,ds],ys=[cs,fs,_s,Zr,ms,Qr,rs,Is,as,Ts],Nf=Object.freeze(vs.map(({id:t,duration:e,posterFor:o,follow:n})=>Object.freeze({id:t,duration:e,poster:o(),follow:n}))),bf=Object.freeze(ys.map(({id:t,duration:e,posterFor:o,durationFor:n})=>Object.freeze({id:t,duration:e,posterFor:o,durationFor:n}))),Ss="idle",Wa=lt(ys),qa=lt(vs);function Rs(t){let e=typeof t=="string"?qa(t):No(t,"state");if(!e)throw new TypeError("Expected a behavior or built-in state ID");return e}function gt(t,e){if(e!==void 0&&e!=="left"&&e!=="right")throw new TypeError("Expected left or right");let o=typeof t=="string"?Wa(t):No(t,"action");if(!o)throw new TypeError("Expected a gesture or built-in action ID");return o}var Va=gt("nod"),Xa=1/30;function gs(t,e){it(t,["time","accents","ended"],"speech");let{time:o,accents:n,ended:r=!1}=t;if(ct(o,"speech time",0),typeof r!="boolean")throw new TypeError("Expected a boolean speech end flag");if(!Array.isArray(n))throw new TypeError("Expected an array of accent times");if(n!==e?.accents){let s=0;for(let a of n)s=ct(a,"accent time",s)}return{time:o,accents:n,ended:r}}function Ls(t,e,o){if(!t||t.ended)return;let{accents:n}=t,r=o&&t.time>=o.time-Xa,s=r?Math.max(o.time,t.time):t.time,a=r?o.consumed:-1,c=Va.posterFor(e),f=0,i=n.length;for(;f<i;){let u=Math.floor((f+i)/2),d=n[u];d<s||d<=a?f=u+1:i=u}let l=n[f];if(l!==void 0&&l-c<=s){let u=l-c,d=o&&o.time<=u?u:s;return{time:s,consumed:l,start:d}}return{time:s,consumed:a,start:void 0}}var Ya=Object.keys({state:!0,shape:!0,expression:!0,view:!0,theme:!0,color:!0,material:!0,size:!0,paused:!0,follow:!0,level:!0,speech:!0,onMaterialError:!0,onRenderStatus:!0}),Ka=320;function Za(t,e){let{state:o=Ss,shape:n=Ln,expression:r=oo,material:s=yo,theme:a="light",color:c,size:f=Ka,paused:i=!1,follow:l=!1,view:u="auto"}=t;if(a!=="light"&&a!=="dark")throw new TypeError("Expected a light or dark theme");if(typeof i!="boolean"||typeof l!="boolean")throw new TypeError("Expected boolean paused and follow options");ct(f,"size",Number.MIN_VALUE);let d=Nn(n),p=En(r),E=zr(s);if(!p)throw new TypeError("Invalid expression");if(!E)throw new TypeError("Invalid material");let m=Je(c===void 0?d.color:c,a);if(!m)throw new TypeError("Invalid color");let A=hn(p,u),T=e&&ae(e.face.gaze,A.gaze)&&le(e.face,A);return{state:Rs(o),shape:d.shape,face:T?e.face:A,material:e&&Wr(e.material,E)?e.material:E,colors:e&&sn(e.colors,m)?e.colors:m,size:f,paused:i,follow:l}}function qe(t,e){it(t,Ya,"avatar");let{level:o,speech:n,onRenderStatus:r,onMaterialError:s}=t;if(r!==void 0&&typeof r!="function")throw new TypeError("Expected an onRenderStatus function");if(s!==void 0&&typeof s!="function")throw new TypeError("Expected an onMaterialError function");return o!==void 0&&ct(o,"level",0,1),{scene:Za(t,e?.scene),level:o,speech:n===void 0?void 0:gs(n,e?.speech),onRenderStatus:r,onMaterialError:s}}function Ns(t,e){return t.paused&&e.paused&&t.state===e.state&&t.face===e.face&&t.shape===e.shape&&t.colors===e.colors&&t.material===e.material&&t.size===e.size}var ja=import.meta.env?.DEV,bs=new Set;function Vo(t){ja&&!bs.has(t)&&(bs.add(t),console.warn(`[Bloub] ${t}`))}function Ve(t,e,o){return t.width===e&&t.height===o?!1:(t.width=e,t.height=o,!0)}q();q();Ct();Se();_t();function ws(t){let e=t.createVertexArray();if(!e)throw new Error("Unable to allocate a vertex array");let o=new Float32Array(et*2),n;try{n=nt(t,rt,ur)}catch(i){throw t.deleteVertexArray(e),i}function r(){t.useProgram(null),t.deleteVertexArray(e),n.dispose()}function s(){t.bindVertexArray(e),t.enable(t.BLEND),t.blendEquation(t.FUNC_ADD),t.blendFunc(t.ONE,t.ONE_MINUS_SRC_ALPHA)}function a(i,{scaleX:l,scaleY:u,x:d,y:p,roll:E},m){let A=Math.cos(E),T=Math.sin(E);i.use(),i.set("model",A*l,T*l,-T*u,A*u),i.set("view",d,p,2/(m*t.drawingBufferWidth),-2/(m*t.drawingBufferHeight))}function c(i,l,u){let d=1/0,p=-1/0,E=1/0,m=-1/0;for(let T=0;T<l.length;T++){let{x:h,y:C}=l[T];o[T*2]=h,o[T*2+1]=C,d=Math.min(d,h),p=Math.max(p,h),E=Math.min(E,C),m=Math.max(m,C)}i.use(),i.set("bounds",(d+p)/2,(E+m)/2,(p-d)/2+u,(m-E)/2+u);let A=l.length===et?o:o.subarray(0,l.length*2);i.setArray("points",A,2),i.set("count",l.length)}function f(i,l,u){c(n,i,u),n.set("tint",...l),t.drawArrays(t.TRIANGLE_STRIP,0,4)}return{bind:s,dispose:r,place:a,drawPath:f,uploadPath:c,path:n}}var Lt=class extends Error{constructor(e){super("Material initialization failed",{cause:e})}};function $a(t){if(t.body.radii.length!==U)throw new RangeError("Expected "+U+" radii");for(let e of t.eyes)if(e.points.length===0||e.points.length>et)throw new RangeError("Expected 1 to "+et+" eye points")}function Os(t){let e=ws(t),o=new Map;function n(c){let{create:f,owner:i,onCleanupError:l}=c,u=o.get(f);if(!u){try{u={surface:f(t,e),owners:new Map}}catch(d){throw new Lt(d)}o.set(f,u)}return u.owners.set(i,l),u.surface}function r({create:c,owner:f}){let i=o.get(c),l=i?.owners.get(f);if(!i||!l)return;i.owners.delete(f);let u=i.owners.size===0;u&&o.delete(c);try{i.surface.release?.(f)}catch(d){l("release",d)}if(u)try{i.surface.dispose()}catch(d){l("dispose",d)}}function s(){for(let[c,f]of o)for(let i of f.owners.keys())r({create:c,owner:i});e.dispose()}function a(c,f,i){$a(c);let l=n(i),{drawingBufferWidth:u,drawingBufferHeight:d}=t,p=3.05/Math.min(u,d);e.bind(),t.viewport(0,0,u,d),t.clear(t.COLOR_BUFFER_BIT),l.drawBody(c,f,p,i)}return{draw:a,dispose:s,release:r}}var Ps={alpha:!0,premultipliedAlpha:!0,depth:!1,stencil:!1,antialias:!1},Xo=new WeakMap;function Ds(t,e){let o=t.canvas,n=new Map,r,s=!1;function a(m){let A=Array.from(n.keys());for(let T of A)if(n.has(T))try{T[m]()}catch(h){reportError(h)}}function c(){for(let m of n.values())m?.transferFromImageBitmap(null)}function f(){s||(s=!0,queueMicrotask(()=>{s=!1,t.isContextLost()&&c()}))}function i(m){m.preventDefault();let A=r;r=void 0,A?.dispose(),c(),a("onLost")}function l(){a("onRestored")}function u(m){let A=o.transferToImageBitmap();try{m.transferFromImageBitmap(A),f()}catch(T){throw A.close(),T}}function d({width:m,height:A},T,h,C,I){if(t.isContextLost())return!1;try{return Ve(o,m,A),r??=Os(t),r.draw(h,C,I),t.isContextLost()?!1:(T&&u(T),!0)}catch(v){if(t.isContextLost())return!1;throw v}}function p(){n.size>0||(o.removeEventListener("webglcontextlost",i),o.removeEventListener("webglcontextrestored",l),r?.dispose(),e?.())}function E(m,A,T){let h,C=!1,I={onLost(){h=void 0,T.onLost()},onRestored:T.onRestored};n.set(I,A);function v(){let g=h;h=void 0,g&&r?.release(g)}function b(){if(n.delete(I))try{v(),A?.transferFromImageBitmap(null)}finally{p()}}return{renew(){C=!0},draw(g,y,L){if(!n.has(I))return!1;let{create:R}=L;if(!C&&h?.create===R)return d(m,A,g,y,{...L,owner:h.owner});let w={},P=!1;try{return P=d(m,A,g,y,{...L,owner:w}),P}finally{P?(v(),h={create:R,owner:w},C=!1):r?.release({create:R,owner:w})}},release:v,disconnect:b}}return o.addEventListener("webglcontextlost",i),o.addEventListener("webglcontextrestored",l),{connect:E,releaseIfIdle:p}}function Qa(t){let e=t.createElement("canvas").getContext("bitmaprenderer");return window.OffscreenCanvas?.prototype.transferToImageBitmap!==void 0&&e?.transferFromImageBitmap!==void 0}function Ja(t){let e=Xo.get(t);if(e)return e;if(!Qa(t))return;let o=new OffscreenCanvas(1,1).getContext("webgl2",Ps);if(!o)return;let n=Ds(o,()=>{Xo.delete(t),o.getExtension("WEBGL_lose_context")?.loseContext()});return Xo.set(t,n),n}function t0(t,e){let o=Ja(t.ownerDocument);if(o)try{let n=t.getContext("bitmaprenderer");return n?o.connect(t,n,e):void 0}finally{o.releaseIfIdle()}}function e0(t,e){let o=t.getContext("webgl2",{...Ps,preserveDrawingBuffer:!0});return o?Ds(o).connect(t,null,e):void 0}function Ms(t,e){let o;try{o=t0(t,e)}catch{}return o??e0(t,e)}var Fs=1.7;function Gs(t){let e,o=!1,n=null,r=null,s=null;function a(u){let d=u.clientX,p=u.clientY,E=u.pointerType==="touch";if(!E&&(u.type==="pointerenter"||u.type==="pointermove")&&(n={x:d,y:p}),!o||!u.isPrimary)return;let m=(u.buttons&1)!==0;r=E&&!m?null:{x:d,y:p,pressed:m},u.type==="pointerdown"&&(s=r)}function c(u){u.pointerType!=="touch"&&(n=null),u.isPrimary&&(r=null,u.type==="pointercancel"&&(s=null))}function f(u){if(o=u,u||(r=null,s=null),e)return;e=new AbortController;let{signal:d}=e;for(let p of["pointerenter","pointermove","pointerdown","pointerup"])t.addEventListener(p,a,{signal:d});t.addEventListener("pointerleave",c,{signal:d}),t.addEventListener("pointercancel",c,{signal:d})}function i(){e?.abort(),e=void 0,r=null,s=null,n=null}function l(u){let d=u?n:null,p=r?.pressed?r:s??r;if(s=null,!d&&!p)return null;let{left:E,top:m,right:A,bottom:T,width:h,height:C}=t.getBoundingClientRect();function I({x:b,y:g}){return b>=E&&b<A&&g>=m&&g<T}let v=3.05/Math.min(h,C);return{gaze:d&&I(d)?{x:((d.x-E)/h-.5)*Fs,y:((d.y-m)/C-.5)*Fs}:null,contact:p&&I(p)?{x:(p.x-E-h/2)*v,y:(p.y-m-C/2)*v,pressed:p.pressed}:null}}return{start:f,stop:i,read:l}}q();z();var pt=3.05/2-.065,o0=10,Hs=ft.map(t=>[Math.cos(t),Math.sin(t)]);function ks(t,e,o){let{radii:n,zoom:r,shiftY:s}=t,{turn:a,squash:c,scale:f,ground:i}=e;if(c<=-1||f<=0||!Object.values(e).every(Number.isFinite))throw new RangeError("Expected a finite pose with positive body dimensions");let l=e.x+(o?.x??0),u=Z(a)+(o?.roll??0),d=Math.cos(u),p=Math.sin(u),E=f*r,m=e.y+s+(o?.y??0);function A(I){let v=E*I,b=E/I,g=0,y=0,L=0,R=0,w=0;for(let D=0;D<n.length;D++){let B=n[D],V=B*Hs[D][0]*v,_=B*Hs[D][1],x=_*b,M=V*d-x*p,G=V*p+x*d;g=Math.min(g,M),y=Math.max(y,M),L=Math.min(L,G),R=Math.max(R,G),w=Math.max(w,_)}w*=r;let P=m+(w-R)*i;return{left:g,right:y,low:L,high:R,lift:P,scaleX:v,scaleY:b,foot:w}}function T(I){return c<0?Math.max(I.high+I.lift,-I.low-I.lift)>pt:Math.max(I.right+l,-I.left-l)>pt}let h=A(1+c);if(c!==0&&T(h)){let I=1,v=1+c;for(let b=0;b<o0;b++){let g=(I+v)/2;T(A(g))?v=g:I=g}h=A(I)}let C=Math.max(h.right-h.left,h.high-h.low);if(C>2*pt){let I=2*pt/C;h.left*=I,h.right*=I,h.low*=I,h.high*=I,h.scaleX*=I,h.scaleY*=I,h.lift=m+(h.foot-h.high)*i}return{...h,roll:u,x:X(l,-pt-h.left,pt-h.right),y:X(h.lift,-pt-h.low,pt-h.high)}}function Us(t,e,o){let n=ks(t,e,o);return n.y-t.shiftY-(o?.y??0)+(n.high-n.foot)}function zs(t,e,o){let{x:n,y:r,scaleX:s,scaleY:a,roll:c}=ks(t,e,o);return{x:n,y:r,scaleX:s,scaleY:a,roll:c}}z();z();var n0=26,r0=11,s0=.75;function Bs(t,e,o){let n=e?n0:r0,r=o===void 0?void 0:t,s=o,a=t,c=0,f=0,i=0;function l(p){let E=s??0,m=n*Math.max(0,p-a);if(m===0)return[c,f,i];let A=Math.exp(-m);if(A===0)return[E,E,E];let T=c-E,h=f-E;return[E+T*A,E+(h+T*m)*A,E+(i-E+(h+T*m/2)*m)*A]}function u(p,E){p!==s&&(p!==void 0&&(r??=E),[c,f,i]=l(E),p===void 0&&(c=i,f=i),s=p,a=E)}function d(p){if(r===void 0)return{};let E=Math.min(s0,r-t),m=E<=0?1:F(p-r,0,E);return m===0?{}:{level:l(p)[2],input:m}}return{at:d,set:u}}var Ws=1e-9;function Yo(t,e,o,n){let r=e+t.morph,s=Bs(e,t.id==="speak",n),a=[];function c(l,u=l){a=a.filter(p=>p.until+t.duration>=l);let d=a.at(-1);d&&d.until>=l?d.until=u:u>l&&a.push({from:l,until:u})}function f(l,u,d=s.at(l)){return t.pose(l-e,{...u,idleOffset:o,...d,suppressBlink(p){let E=l+p;return a.some(({from:m,until:A})=>E>=m-Ws&&E<=A+Ws)}})}function i(l){c(l);let u=s.at(l);return{pose:(d,p)=>f(d,p,u),protect:c}}return{state:t,startedAt:e,morphEnd:r,voiceAt:s.at,setLevel:s.set,pose:f,protect:c,leave:i}}z();z();var i0=2,Xe=[],c0=1e-5,a0=1e-6,l0=1e-8,f0=.999,u0=.91,d0=2.15,p0=10,E0=4/3*Math.tan(Math.PI/8),qs=4/3*Math.tan(Math.PI/16);function h0(t,e){function o(r,s){return{x:t*(Math.sin(r)+s*qs*Math.cos(r)),y:e*(-Math.cos(r)+s*qs*Math.sin(r))}}let n=[o(0,0)];for(let r=0;r<8;r++){let s=r*Math.PI/4,a=s+Math.PI/4;n.push(o(s,1),o(a,-1),o(a,0))}return n}function m0({width:t,height:e,bend:o=0,oval:n=0}){if(Math.abs(t-e)<c0||n>f0)return h0(t/2,e/2);let r=e>t,s=Math.max(t,e),a=Math.min(t,e)/2,c=Math.max(a0,(s/2-a)*(1-n)),f=s/(2*(c+a)),i=r?0:Math.min(c*u0,c**2/(d0*a)),l=X(o,-i,i),u=2*Math.atan(l/c),d=Math.sin(u),p=Math.cos(u),E=4/3*Math.tan(u/4),m=Math.abs(l)<l0?c/3:E*(c**2+l**2)/(2*l),A=m+E*a,T=m-E*a;function h(b,g){return{x:c+b*p+g*d,y:l/2+b*d-g*p}}let C=a*E0,I=[{x:0,y:-l/2-a},{x:A,y:-l/2-a},h(-A,a),h(0,a),h(C,a),h(a,C),h(a,0),h(a,-C),h(C,-a),h(0,-a),h(-T,-a),{x:T,y:-l/2+a},{x:0,y:-l/2+a}],v=I.slice(0,-1).reverse().map(({x:b,y:g})=>({x:-b,y:g}));return[...I,...v].map(({x:b,y:g})=>r?{x:-g,y:b*f}:{x:b*f,y:g})}function Vs(t){let{width:e,height:o,bend:n=0,oval:r=0}=t;for(let a of Xe)if(a.width===e&&a.height===o&&a.bend===n&&a.oval===r)return a.points;let s=fe(m0(t),p0);return Xe.length===i0&&Xe.shift(),Xe.push({width:e,height:o,bend:n,oval:r,points:s}),s}var Jt=.68,Xs=1-Jt,Ko=.964,Ys=.265,A0=.18,T0=1-1e-10;function C0(t,e){let{yaw:o,pitch:n,roll:r}=t.gaze,s=Math.sin(Z(o)),a=Math.cos(Z(o)),c=Math.sin(Z(n)),f=Math.cos(Z(n)),i=Math.sin(Z(r)),l=Math.cos(Z(r)),u=a*l+s*c*i,d=f*i,p=(s*c*l-a*i)*Jt,E=Jt*f*l+Xs,{gap:m}=t;function A(v,b){let g=Jt*(u*Ko-b*s*f*Ys)+Xs*Ko,y=Jt*(d*Ko+b*c*Ys),L=Math.cos(Z(v.tilt)),R=Math.sin(Z(v.tilt)),w=g*L+p*R,P=y*L+E*R,D=(p*L-g*R)*v.open,B=(E*L-y*R)*v.open,V=-1/0;if(!Number.isFinite(w+P+D+B))throw new RangeError("Eye transform must be finite");let _=Vs(v).map(({x,y:M})=>{let G=w*x+D*M;return V=Math.max(V,-b*G),{x:G,y:P*x+B*M}});return{width:v.width,height:v.height,matrix:[w,P,D,B],points:_,inner:V,y:(v.dy??0)+b*m*d/2}}let T=A(t.eyes[0],-1),h=A(t.eyes[1],1),C=Math.max(u*m,T.inner+h.inner+A0)/2;return{eyes:[{...T,x:-C},{...h,x:C}],dx:s*f*e.travel[0],dy:-c*e.travel[1]}}function Ks(t,e){let{eyes:o,dx:n,dy:r}=C0(t,e),{faceY:s,safeRadii:a}=e,c=1;for(let f of o)for(let i of f.points){let l=n+f.x+i.x,u=s+r+f.y+i.y;if(!Number.isFinite(l)||!Number.isFinite(u))throw new RangeError("Eye coordinates must be finite");let d=Math.atan2(u,l),p=Math.min(Dt(a,d),Dt(e.radii,d));if(p<=0)return[];let E=Math.hypot(l,u);E>0&&(c=Math.min(c,p*T0/E))}return c>0?o.map(f=>{let i=(n+f.x)*c,l=(s+r+f.y)*c,[u,d,p,E]=f.matrix;return{x:i,y:l,width:f.width,height:f.height,matrix:[u*c,d*c,p*c,E*c],points:f.points.map(m=>({x:i+c*m.x,y:l+c*m.y}))}}):[]}z();function Ye(t,e){let{gaze:o}=t;return n=>({...t,gaze:{yaw:o.yaw+(n.yaw-e.yaw),pitch:o.pitch+(n.pitch-e.pitch),roll:o.roll+(n.roll-e.roll)}})}function Ke(t,e,o){if(o===0)return t;if(o===1)return e;let n=t.stance,r=e.stance;return{...an(t,e,o),stance:{x:S(n.x,r.x,o),y:S(n.y,r.y,o),turn:S(n.turn,r.turn,o),squash:S(n.squash,r.squash,o),scale:S(n.scale,r.scale,o),ground:S(n.ground,r.ground,o)}}}function Zs(t,e,o,n){let r=zs(e,t.stance,n);if(!Object.values(r).every(Number.isFinite))throw new RangeError("Body transform must be finite");let s=o===void 0?t:eo(t,o*Math.sqrt(r.scaleX*r.scaleY));return{transform:r,body:{radii:e.radii},eyes:Ks(s,e)}}q();z();function Zo(t,e,o){let n=e+Ot;return o?1-(1-Pt(t,e,n))**3:F(t,e,n)}function jo(t,e){let o=t,n=t,r,s=!1;function a(i){return r!==void 0&&i<r+Ot}function c(i){return r===void 0||!a(i)?n:e(o,n,Zo(i,r,s))}function f(i,l){i!==n&&(o=l===void 0?i:c(l),s=l!==void 0&&a(l),n=i,r=l)}return{at:c,redirect:f}}function $o(t){let{shape:e,face:o,idleOffset:n=0}=t,r=jo(e,Rn),s=jo(o.gaze,to),a=o,c,f=be,i=0,l,u=Yo(t.state,t.now??0,n),d,p;function E(_){return _<u.morphEnd?d:void 0}function m(_){return!!_&&"snapshot"in _&&_.hasGesture}function A(_){return p&&(p.audioTime??_)<p.startedAt+p.duration?p:void 0}function T(_){return c&&_<c.start+Ot?c:void 0}function h(_,x=a){return{character:x,eyes:x.eyes,gap:x.gap,gaze:s.at(_),look:f}}function C(_,x,M,G=u.voiceAt(_)){let N=h(_,x),O=u.pose(_,N,G);if(!M)return O;let W="snapshot"in M?M.snapshot(O.gaze):M.pose(_,N);return Ke(W,O,F(_,u.startedAt,u.morphEnd))}function I(_,x,M=u.voiceAt(_)){let G=C(_,a,x,M),N=T(_);if(!N)return G;let{from:O}=N,W=typeof O=="function",K=W?O(G.gaze):C(_,O,x,M);return Ke(K,G,Zo(_,N.start,W))}function v(_){let x=u.voiceAt(_);return{base:I(_,E(_),x),voice:x,silhouette:r.at(_)}}function b(_,{base:x,voice:M,silhouette:G}=v(_)){let N=A(_);if(!N)return x;let{clip:O,duration:W,interrupted:K,direction:At}=N,J=(N.audioTime??_)-N.startedAt,tt=J/W,bt=O.pose(tt*O.duration,{...x,footOffset:()=>Us(G,x.stance,l),look:f,direction:At,character:N.character,...M});if(K&&J<K.duration){let Et=Pt(J,0,K.duration);return Ke(K.pose(x.gaze),bt,Et*Et*(3-2*Et))}return bt}function g(_,x){if(!_.direction)return 1;if(x)return x==="left"?-1:1;if(u.state.follow&&i!==0)return i<0?-1:1}function y(_,x,M,G){if(!u.state.allowActions)return;let N=A(x);if(u.state.id==="speak"&&_.id==="nod"&&N?.clip===_)return;let O=_.durationFor(a);if(!Number.isFinite(O)||O<=0)throw new RangeError("Invalid action duration");let W=E(x),K=m(W),At=_.morph>0&&(K||!!N),J=g(_,M),tt,bt;if(!J||At){tt=v(x);let on=b(x,tt),nn=on.gaze.yaw<0,ri=_.direction==="opposite"?!nn:nn;if(J??=ri?-1:1,K&&(tt.base=I(x,void 0,tt.voice)),At){let si=K?u.morphEnd-x:0;bt={pose:Ye(on,tt.base.gaze),duration:Math.min(Math.max(_.morph,si),O*_.handoffLimit)}}}K&&(d=void 0);let Et=_.protectBlink,en=Et?x+O*Et.until+(Et.tail??0):x;return u.protect(x,en),W&&"protect"in W&&W.protect(x,en),p={clip:_,duration:O,direction:J,character:a,interrupted:bt,startedAt:G?.start??x,audioTime:G?.time},tt}function L(_,x,M){if(p?.audioTime!==void 0)if(x===void 0){let G=p.audioTime-p.startedAt;p={...p,startedAt:_-G,audioTime:void 0}}else x<p.audioTime?p=void 0:p.audioTime=x;x!==void 0&&M!==void 0&&!A(_)&&y(gt("nod"),_,void 0,{start:M,time:x})}function R(_,x,M){let G=Yo(_,x,n,M),N=E(x),O=A(x);if(O||N||typeof T(x)?.from=="function"){let W=_.morph>0?b(x):void 0;d=W&&{snapshot:Ye(W,G.pose(x,h(x)).gaze),hasGesture:!!O||m(N)},c=void 0}else d=_.morph>0?u.leave(x):void 0;p=void 0,u=G}function w(_,x=_.mix>0?_.yaw:0,M){f=_,i=x,l=M}function P(_,x){_!==a&&(le(a,_)||(c=x===void 0?void 0:{start:x,from:D(_,x)}),ae(a.gaze,_.gaze)||s.redirect(_.gaze,x),a=_)}function D(_,x){if(!T(x))return a;let M=E(x);return Ye(I(x,M),C(x,_,M).gaze)}function B(_,x){u.setLevel(_,x)}function V(_,x,M,G){let N=(M&&y(M,_,G))??v(_);return Zs(b(_,N),N.silhouette,x,l)}return{syncAccent:L,setState:R,play:y,setShape:r.redirect,setFace:P,setLook:w,setLevel:B,sample:V}}z();var js={x:0,y:0,strength:0},_0=11,I0=.001,x0=.021,v0=.016,y0=.079;function S0(t,e,o){if(!e&&t.strength<I0)return js;let n=1-Math.exp(-_0*o);return{x:S(t.x,e?.x??0,n),y:S(t.y,e?.y??0,n),strength:S(t.strength,e?1:0,n)}}function $s(t=0){let e=0,o,n;function r(){o=void 0}function s(c,f,i,l){let{scene:u}=c,{state:d,shape:p,face:E,paused:m,size:A}=u,T=m?0:Math.max(0,f-(o??f))/1e3;o=m?void 0:f,e+=T;let h=n;n=void 0;let C=h?.scene.state!==d,I=h?.scene.shape!==p||h.scene.face!==E;if(m&&C)return $o({state:d,shape:p,face:E}).sample(d.posterFor(),A);let v=h?.engine??$o({state:d,shape:p,face:E,now:e,idleOffset:t}),b=d.id==="speak"?c.speech:void 0,g=b?.ended?0:c.level;if(h&&C&&v.setState(d,e,g),h&&I){let B=m?void 0:e;v.setShape(p,B),v.setFace(E,B)}let y=S0(h?.attention??js,i,T),{x:L,y:R,strength:w}=y;v.setLook(qr(L,R,w),i?.x??0,{x:x0*L,y:v0*R,roll:y0*L});let P=h?.speech;m||(v.setLevel(g,e),P=Ls(b,E,P),(P||h?.speech)&&v.syncAccent(e,P?.time,l?void 0:P?.start));let D=v.sample(e,A,l?.action,l?.direction);return n={engine:v,scene:u,attention:y,speech:P},D}function a(){r(),e=0,n=void 0}return{get clock(){return e},sample:s,rewind:a,suspend:r}}var Nt=new Set,Qo;function Qs(t){Qo=requestAnimationFrame(Qs);for(let e of Array.from(Nt))try{Nt.has(e)&&e(t)}catch(o){reportError(o)}}function Js(t){Nt.size===0&&(Qo=requestAnimationFrame(Qs)),Nt.add(t);function e(){Nt.delete(t)&&Nt.size===0&&cancelAnimationFrame(Qo)}return e}function ti(t,e){let o,n,r;function s(){return r&&"create"in r?r:n}function a(l,u,d){let p=l.type==="custom"||l.type==="plush"?l:l.type;e.report({material:p,phase:u,cause:d})}function c(l,u=!1){if(u)t.renew();else if(o===l&&(n||r))return;o=l,f(l)}function f(l){if(r?.settings===l)return;if(n?.settings===l){r=void 0;return}function u(E){r={create:E,settings:l,onCleanupError:(m,A)=>a(l,m,A)}}let d=Br(l);if(typeof d=="function"){u(d);return}let p={settings:l};r=p,d.then(E=>{r===p&&!e.destroyed&&(u(E),e.refresh())},E=>{r!==p||e.destroyed||(r=void 0,a(l,"load",E),n||(f(Ne),e.refresh()))})}function i(l,u,d,p){for(;!e.destroyed;){let E=s();if(!E)return"loading";let{settings:m}=E;try{return t.draw(l,u.colors,{...E,clock:d,size:u.size,still:u.paused,contact:So(m)?p:null})?(E===r&&(n=E,r=void 0),"ready"):"lost"}catch(A){if(A instanceof Lt?a(m,"create",A.cause):a(m,"draw",A),E===r?r=void 0:(n=void 0,t.release()),!n&&!r&&!e.destroyed){if(m.type==="flat")throw A;f(Ne)}}}}return{get drawable(){return s()!==void 0},get contact(){let l=s();return l!==void 0&&So(l.settings)},select:c,draw:i}}var R0=4096;function Jo(t,e){let o=t.getBoundingClientRect(),n=o.width||e,r=o.height||e,s=t.ownerDocument.defaultView.devicePixelRatio,a=Math.min(s,R0/Math.max(n,r));return Ve(t,Math.max(1,Math.round(n*a)),Math.max(1,Math.round(r*a)))}function ei(t,e){let o=t.ownerDocument,n=o.defaultView,r=new AbortController,{signal:s}=r,a;function c(){let u=n.matchMedia(`(resolution: ${n.devicePixelRatio}dppx)`);function d(){c(),e.onResize()}u.addEventListener("change",d,{signal:s,once:!0})}let f=new n.ResizeObserver(e.onResize),i=new n.IntersectionObserver(u=>{let d=u.at(-1).isIntersecting;d!==a&&(a=d,e.onVisibilityChange())});f.observe(t),i.observe(t),o.addEventListener("visibilitychange",e.onVisibilityChange,{signal:s}),c();function l(){r.abort(),f.disconnect(),i.disconnect()}return{get visible(){return o.hidden?!1:a},disconnect:l}}var g0=1400,L0=537,tn=0;function oi(t,e,o){let n=e;return queueMicrotask(()=>n?.onRenderStatus?.("unavailable",o)),{canvas:t,update(r){n&&(n=qe(r,n))},play(){},replay(){},destroy(){n=void 0}}}function ni(t,e={}){let o=qe(e),n=o,r=!1,s=!1,a,c=!1,f;D();try{f=Ms(t,{onLost:g,onRestored:y})}catch(N){return oi(t,o,N)}if(!f)return oi(t,o);let{disconnect:i}=f,l=$s(tn/1e3);tn=(tn+L0)%g0;let u=Gs(t),d=ti(f,{get destroyed(){return c},refresh:R,report:b}),p,E,m,A=!1;function T(){return c||A||p?.visible===!1}function h(){let{paused:N,state:O}=n.scene;return!N&&O.allowActions}function C(){E?.(),E=void 0,l.suspend(),u.stop()}function I(){a=void 0,C()}function v(N,O){c||N===m||(m=N,O!==void 0&&Vo(String(O)),o.onRenderStatus?.(N,O))}function b(N){let O=o.onMaterialError;O?queueMicrotask(()=>{c||O(N)}):Vo(String(N.cause))}function g(){A=!0,I(),v("lost")}function y(){A=!1,d.select(o.scene.material),R()}function L(){let{paused:N,follow:O}=o.scene;!N&&(O||d.contact)?u.start(d.contact):u.stop()}function R(){if(T())return I();if(!p?.visible||!d.drawable)return C();o.scene.paused&&l.suspend(),L(),E??=Js(w)}function w(N){if(!t.isConnected||!p?.visible)return I();r=!0;try{P(N)}finally{r=!1,c?i():(s||n!==o)&&V()}}function P(N){let{scene:O}=o;O.paused&&C();let W=u.read(O.follow&&O.state.follow),K=d.contact,At=a;a=void 0;let J;try{let tt=l.sample(o,N,W?.gaze??null,At);J=d.draw(tt,O,l.clock,W?.contact??null)}catch(tt){C(),v("error",tt);return}J==="lost"?g():J==="loading"?C():J==="ready"&&!c&&(K!==d.contact&&L(),v("ready"))}function D(){let{size:N}=o.scene;t.style.width=`${N}px`,t.style.height=`${N}px`,Jo(t,N)}function B(N,O=!1){n=N,(O||!h())&&(a=void 0),s||=O,r||V()}function V(){let N=o.scene,O=s;o=n,s=!1;let{scene:W}=o;!O&&m!=="error"&&Ns(N,W)||(O&&l.rewind(),W.size!==N.size&&D(),d.select(W.material,O),R())}function _(N){c||B(qe(N,n))}function x(){c||B(n,!0)}function M(N,O){!T()&&h()&&(a={action:gt(N,O),direction:O})}function G(){c||(c=!0,I(),p?.disconnect(),r||i())}try{p=ei(t,{onResize(){Jo(t,o.scene.size)&&R()},onVisibilityChange:R}),d.select(o.scene.material),R()}catch(N){throw G(),N}return{canvas:t,update:_,replay:x,play:M,destroy:G}}export{ni as mountAvatar};
