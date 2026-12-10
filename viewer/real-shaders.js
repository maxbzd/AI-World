// Shaders & materials for the night-city scene (all output linear HDR; tone mapping happens in OutputPass)
import * as THREE from 'three';

export const U = {
  uTime: { value: 0 },
  uFogColor: { value: new THREE.Color(0.036, 0.056, 0.120) },
  uFogDensity: { value: 0.00048 },
  uMoonDir: { value: new THREE.Vector3(-0.45, 0.62, -0.64).normalize() },
};

const COMMON = /* glsl */`
uniform float uTime; uniform vec3 uFogColor; uniform float uFogDensity; uniform vec3 uMoonDir;
float h11(float p){ p=fract(p*.1031); p*=p+33.33; p*=p+p; return fract(p); }
float h21(vec2 p){ vec3 p3=fract(vec3(p.xyx)*.1031); p3+=dot(p3,p3.yzx+33.33); return fract((p3.x+p3.y)*p3.z); }
float vn(vec2 p){ vec2 i=floor(p), f=fract(p); f=f*f*(3.-2.*f);
  return mix(mix(h21(i),h21(i+vec2(1,0)),f.x), mix(h21(i+vec2(0,1)),h21(i+vec2(1,1)),f.x), f.y); }
float fbm(vec2 p){ float a=.5,s=0.; for(int i=0;i<4;i++){ s+=a*vn(p); p=p*2.03+7.1; a*=.5; } return s; }
vec3 applyFog(vec3 c, vec3 wp){
  float d=distance(wp,cameraPosition);
  float hf=exp(-max(wp.y,0.)/90.);
  float k=d*uFogDensity*(0.7+0.6*hf);
  float f=1.-exp(-k*k);
  return mix(c,uFogColor,f);
}
float fogAmt(vec3 wp){ float d=distance(wp,cameraPosition); float k=d*uFogDensity; return 1.-exp(-k*k); }
`;

/* ---------------------------------------------------------------- buildings */
export function buildingMaterial() {
  return new THREE.ShaderMaterial({
    uniforms: U,
    side: THREE.DoubleSide,
    vertexShader: /* glsl */`
      attribute vec4 aWall; attribute vec3 aColor;
      varying vec3 vW; varying vec3 vN; varying vec2 vUy; flat varying vec2 vSH; varying vec3 vCol;
      void main(){ vec4 wp=modelMatrix*vec4(position,1.); vW=wp.xyz; vN=normal; vUy=aWall.xy; vSH=aWall.zw; vCol=aColor;
        gl_Position=projectionMatrix*viewMatrix*wp; }`,
    fragmentShader: COMMON + /* glsl */`
      varying vec3 vW; varying vec3 vN; varying vec2 vUy; flat varying vec2 vSH; varying vec3 vCol;
      void main(){
        vec4 vWall=vec4(vUy,vSH);
        vec3 N=normalize(vN);
        float bid=floor(vWall.z); float roof=step(.5,N.y);
        vec3 V=normalize(cameraPosition-vW);
        vec3 sky=vec3(.040,.062,.140), gnd=vec3(.060,.040,.032);
        vec3 amb=mix(gnd,sky,N.y*.5+.5);
        float ndl=max(dot(N,uMoonDir),0.);
        vec3 light=amb+vec3(.17,.22,.36)*ndl;
        vec3 alb=vCol; vec3 emis=vec3(0.);
        float H=vWall.w;
        if(roof>.5){
          float n=fbm(vW.xz*.35);
          float lum=dot(vCol,vec3(.33));
          alb=mix(vec3(lum),vCol,.3)*(.55+.55*n)*(.75+.6*h11(bid*5.1))*1.9;
          light=vec3(.045,.055,.08)+vec3(.09,.11,.17)*ndl+vec3(.035,.02,.012);               // city glow on rooftops
          // roof rim highlight (parapet) is done by vertex colour; add slight speckle
          alb*=.85+.3*h21(floor(vW.xz*1.2));
        } else {
          vec2 cell=vec2(vWall.x, vWall.y/3.2);
          vec2 id=floor(cell), f=fract(cell);
          float floorsN=floor(H/3.2);
          float occ=mix(.12,.78,h11(bid*1.7+3.));      // some buildings sleep, some party
          float cool=step(.80,h11(bid*3.3+9.));        // office-like cool-white buildings
          float slot=floor(uTime*.035+h21(id.yx+vWall.z)*9.);
          float r=h21(id*1.31+vWall.z*7.7+slot*.37);
          float isOn=step(r,occ)*step(id.y+.5,floorsN-.2);
          vec2 lo=smoothstep(vec2(.16,.20),vec2(.22,.27),f), hi=1.-smoothstep(vec2(.80,.74),vec2(.86,.82),f);
          float pane=lo.x*lo.y*hi.x*hi.y;
          // shopfront ground floor: wider, warmer, brighter, mostly on
          if(id.y<.5){ vec2 lo2=smoothstep(vec2(.06,.10),vec2(.10,.16),f), hi2=1.-smoothstep(vec2(.90,.80),vec2(.94,.88),f);
            pane=lo2.x*lo2.y*hi2.x*hi2.y; isOn=step(h21(id+vWall.z),.72); }
          if(vWall.y>H-.6) pane=0.;
          float flick=.82+.18*sin(uTime*(.6+h21(id)*1.5)+h21(id.yx)*40.);
          float tv=step(.93,h21(id*2.1+vWall.z))*(.6+.4*sin(uTime*7.+h21(id)*30.));   // flickering TV
          vec3 warm=mix(vec3(1.,.58,.24),vec3(1.,.78,.46),h21(id+4.));
          vec3 cl=vec3(.55,.75,1.);
          vec3 wc=mix(warm,cl,max(cool,tv*.9));
          float inten=(id.y<.5?1.35:.6+.8*h21(id*3.7+vWall.z));
          emis=wc*pane*isOn*inten*flick;
          // dark glass reflects sky
          vec3 glass=vec3(.015,.025,.05)+vec3(.05,.08,.15)*pow(1.-max(dot(N,V),0.),3.);
          alb=mix(alb,glass,pane*(1.-isOn)*.85);
          // vertical gradient: sodium bounce at street level, darker mid, lighter near parapet
          float yy=vW.y;
          emis+=alb*vec3(1.,.5,.18)*1.1*exp(-yy/6.);
          alb*=.75+.45*smoothstep(0.,H,yy);
          // floor-slab banding
          alb*=.9+.1*smoothstep(.0,.08,fract(vWall.y/3.2));
          emis+=vec3(.10,.14,.26)*smoothstep(H-.7,H-.1,yy)*.55;       // moonlit cornice line
        }
        vec3 col=alb*light+emis;
        // soft rim light from moon-side
        col+=pow(1.-max(dot(N,V),0.),4.)*vec3(.03,.045,.09);
        gl_FragColor=vec4(applyFog(col,vW),1.);
      }`,
  });
}

/* ---------------------------------------------------------------- roads */
// layer: 0 sidewalk, 1 asphalt, 2 glow(additive)
export function roadMaterial(layer) {
  const m = new THREE.ShaderMaterial({
    uniforms: { ...U, uLayer: { value: layer } },
    transparent: layer === 2,
    depthWrite: layer !== 2,
    blending: layer === 2 ? THREE.AdditiveBlending : THREE.NormalBlending,
    polygonOffset: true, polygonOffsetFactor: -1 - layer, polygonOffsetUnits: -1 - layer,
    vertexShader: /* glsl */`
      attribute vec4 aRoad; varying vec4 vRoad; varying vec3 vW;
      void main(){ vec4 wp=modelMatrix*vec4(position,1.); vW=wp.xyz; vRoad=aRoad; gl_Position=projectionMatrix*viewMatrix*wp; }`,
    fragmentShader: COMMON + /* glsl */`
      uniform float uLayer; varying vec4 vRoad; varying vec3 vW;
      // vRoad: x = s along (m), y = t across [-1,1], z = asphalt fraction, w = width (m)
      void main(){
        float s=vRoad.x, t=vRoad.y, frac=vRoad.z, W=vRoad.w;
        float at=abs(t);
        vec3 V=normalize(cameraPosition-vW);
        float graze=pow(1.-clamp(V.y,0.,1.),2.5);
        float spacing=34.;
        float ps=fract(s/spacing);            // lamp phase (lamps at ps=.5)
        float poolAlong=exp(-pow((ps-.5)*spacing/10.5,2.));
        float side=smoothstep(.15,1.,at);                              // lamps stand on the verge
        float pool=poolAlong*(.35+.65*side);
        vec3 sod=vec3(1.,.50,.16);
        vec3 col; float a=1.;
        if(uLayer>1.5){
          float fall=1.-smoothstep(frac*.6,1.,at);                      // glow across whole ribbon
          float p=poolAlong*fall*fall;
          col=sod*p*.20*(.4+.6*smoothstep(.0,.5,fall)); a=1.;
          col+=sod*.010*fall*fall;                                       // continuous low wash
          gl_FragColor=vec4(applyFog(col,vW)*(1.-fogAmt(vW)),1.); return;
        }
        if(uLayer<.5){ // sidewalk / plaza paving
          float n=mix(fbm(vW.xz*.6),.5,smoothstep(120.,400.,distance(vW,cameraPosition)));
          float tl=1.-smoothstep(150.,400.,distance(vW,cameraPosition)); float tile=mix(1.,smoothstep(.0,.06,fract(vW.x*.4))*smoothstep(.0,.06,fract(vW.z*.4)),tl);
          col=vec3(.028,.032,.05)*(.8+.5*n)*(.82+.18*tile);
          col+=sod*pool*.10;
        } else {       // asphalt
          float n=mix(fbm(vW.xz*.9),.5,smoothstep(100.,350.,distance(vW,cameraPosition)));
          col=vec3(.010,.012,.020)*(.7+.9*n);
          float tt=t/max(frac,.001);                                      // -1..1 over asphalt
          float centre=step(abs(tt),.028)*step(fract(s/7.),.5)*step(6.,W);
          float edge=step(.90,abs(tt))*step(abs(tt),.94)*step(5.,W);
          col+=vec3(.20,.20,.17)*(centre+edge*.8)*.35;
          // crossings: skip
          // wet-asphalt reflection of lamps (streak stretched toward viewer) + sky
          float ps2=exp(-pow((ps-.5)*spacing/(3.5+16.*graze),2.));
          float refl=ps2*(.4+.6*smoothstep(.1,.9,at))*graze;
          col+=sod*refl*1.05+vec3(.02,.035,.08)*graze*(.6+.8*n);
          col+=sod*pool*.22;
        }
        gl_FragColor=vec4(applyFog(col,vW),1.);
      }`,
  });
  return m;
}

/* ---------------------------------------------------------------- ground */
export function groundMaterial(bounds) {
  return new THREE.ShaderMaterial({
    uniforms: { ...U, uBounds: { value: new THREE.Vector4(...bounds) } },
    polygonOffset: true, polygonOffsetFactor: 2, polygonOffsetUnits: 2,
    vertexShader: `varying vec3 vW; void main(){ vec4 wp=modelMatrix*vec4(position,1.); vW=wp.xyz; gl_Position=projectionMatrix*viewMatrix*wp; }`,
    fragmentShader: COMMON + /* glsl */`
      uniform vec4 uBounds; varying vec3 vW;
      float grid(vec2 p,float w){ vec2 g=abs(fract(p-.5)-.5)/fwidth(p); return 1.-min(min(g.x,g.y)/w,1.); }
      void main(){
        vec2 p=vW.xz;
        float dd=distance(p,cameraPosition.xz); float n=fbm(p*.045), n2=mix(fbm(p*.5),.5,smoothstep(80.,300.,dd));
        vec3 col=vec3(.022,.027,.045)*(.65+.8*n)*(.85+.3*n2);
        float inside=smoothstep(0.,120.,min(min(p.x-uBounds.x,uBounds.y-p.x),min(p.y-uBounds.z,uBounds.w-p.y)));
        float g1=grid(p/25.,1.2), g2=grid(p/125.,1.5);
        col+=vec3(.05,.09,.2)*(g1*.07+g2*.22)*mix(.1,1.,inside)*exp(-distance(p,cameraPosition.xz)/260.);
        col+=vec3(.9,.45,.15)*.015*inside;                              // courtyard light bounce
        float d=distance(p,cameraPosition.xz);
        col*=mix(.5,1.,inside);
        gl_FragColor=vec4(applyFog(col,vW),1.);
      }`,
  });
}

/* ---------------------------------------------------------------- sky */
export function skyMaterial() {
  return new THREE.ShaderMaterial({
    uniforms: U, side: THREE.BackSide, depthWrite: false, depthTest: false,
    vertexShader: `varying vec3 vD; void main(){ vD=normalize(position); vec4 p=projectionMatrix*modelViewMatrix*vec4(position,1.); gl_Position=p.xyww; }`,
    fragmentShader: COMMON + /* glsl */`
      varying vec3 vD;
      void main(){
        vec3 d=normalize(vD); float h=d.y;
        vec3 zen=vec3(.0015,.003,.012), mid=vec3(.012,.026,.075), hor=uFogColor;
        vec3 col=mix(hor,mid,smoothstep(0.,.18,h)); col=mix(col,zen,smoothstep(.12,.75,h));
        // warm light-pollution band over the city
        col+=vec3(.20,.085,.03)*.55*exp(-pow(max(h,0.)/.07,2.))*smoothstep(-.1,.05,h+.03);
        col+=vec3(.0,.02,.05)*exp(-pow(h/.22,2.));
        if(h<0.) col=mix(hor,uFogColor,clamp(-h*8.,0.,1.));
        // stars
        vec2 sp=vec2(atan(d.z,d.x)*60.,asin(clamp(h,-1.,1.))*120.);
        vec2 id=floor(sp); float r=h21(id); float st=step(.9965,r)*smoothstep(.12,.45,h);
        vec2 q=fract(sp)-.5; st*=exp(-dot(q,q)*28.)*(.6+.4*sin(uTime*2.+r*100.));
        col+=vec3(.75,.85,1.)*st*1.1;
        // moon
        float md=dot(d,uMoonDir);
        col+=vec3(.55,.68,1.)*smoothstep(.99945,.99975,md)*4.;
        col+=vec3(.10,.15,.30)*pow(max(md,0.),150.)*1.2+vec3(.03,.045,.10)*pow(max(md,0.),12.);
        gl_FragColor=vec4(col,1.);
      }`,
  });
}

/* ---------------------------------------------------------------- water */
export function waterMaterial() {
  return new THREE.ShaderMaterial({
    uniforms: { ...U },
    polygonOffset: true, polygonOffsetFactor: -4, polygonOffsetUnits: -4,
    vertexShader: `varying vec3 vW; void main(){ vec4 wp=modelMatrix*vec4(position,1.); vW=wp.xyz; gl_Position=projectionMatrix*viewMatrix*wp; }`,
    fragmentShader: COMMON + /* glsl */`
      varying vec3 vW;
      vec2 wave(vec2 p,float t){
        float a=sin(p.x*.9+t*1.1)+sin(p.y*1.3-t*.8)+sin((p.x+p.y)*.55+t*.6)+sin((p.x-p.y)*1.7-t*1.4)*.5;
        float b=cos(p.x*1.2-t*.9)+cos(p.y*.8+t*1.2)+cos((p.x-p.y)*.7+t*.7)+cos((p.x+p.y)*1.9+t*1.3)*.5;
        return vec2(a,b)*.04; }
      void main(){
        vec3 V=normalize(cameraPosition-vW);
        vec2 p=vW.xz;
        vec2 nx=wave(p*.45,uTime)+wave(p*1.3+11.,uTime*1.3)*.6+ (vec2(fbm(p*.08+uTime*.03),fbm(p*.08-uTime*.04+9.))-.5)*.25;
        float far=smoothstep(350.,1100.,distance(vW,cameraPosition)); nx*=1.-far*.85;
        vec3 N=normalize(vec3(nx.x,1.,nx.y));
        float fres=.03+.97*pow(1.-max(dot(N,V),0.),4.);
        vec3 R=reflect(-V,N);
        vec3 skyC=mix(uFogColor*1.3,vec3(.015,.03,.09),smoothstep(0.,.5,R.y))+vec3(.20,.085,.03)*.5*exp(-max(R.y,0.)*14.);
        vec3 col=vec3(.004,.011,.026)*(1.-fres)+skyC*fres*1.2;
        // moon glitter
        float sp=pow(max(dot(R,uMoonDir),0.),400.);
        col+=vec3(.7,.8,1.)*sp*2.5;
        // city-light streaks: stretched along the viewing direction, fed by the (western) shore
        vec2 vh=normalize(V.xz+1e-4); vec2 ph=vec2(-vh.y,vh.x);
        float a=dot(p,vh), b=dot(p,ph);
        float cityK=exp(-max(p.x-1050.,0.)/700.);
        float line=fbm(vec2(b*.11+nx.x*6.,a*.012+uTime*.05));
        float line2=vn(vec2(b*.45+nx.y*9.,a*.02));
        line=mix(line,.55,far); line2=mix(line2,.5,far);
        float streak=smoothstep(.45,.85,line)*(.4+.6*line2);
        float wd=distance(vW,cameraPosition); float sparkle=smoothstep(.72,.95,vn(p*1.7+nx*40.+uTime*.7))*(1.-smoothstep(250.,800.,wd));
        vec3 warm=mix(vec3(1.,.5,.18),vec3(.5,.7,1.),h21(floor(vec2(b*.11,0.))))*1.0;
        col+=warm*streak*(.15+sparkle*.9)*fres*6.0*cityK*(.4+.6*smoothstep(0.,.5,1.-V.y));
        col+=vec3(1.,.55,.2)*sparkle*cityK*.10*fres;
        gl_FragColor=vec4(applyFog(col,vW),1.);
      }`,
  });
}

/* ---------------------------------------------------------------- glow points (lamps, cars, beacons, residents) */
export function glowPointsMaterial(minPx, maxPx = 70) {
  return new THREE.ShaderMaterial({
    uniforms: { ...U, uPx: { value: 1000 }, uMin: { value: minPx }, uMax: { value: maxPx } },
    transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
    vertexShader: COMMON + /* glsl */`
      attribute vec4 aCol; attribute float aSize; uniform float uPx, uMin, uMax; varying vec4 vC;
      void main(){
        vec4 wp=modelMatrix*vec4(position,1.); float d=distance(wp.xyz,cameraPosition);
        float px=aSize*uPx/max(d,1.);
        float bl=1.; if(aCol.w>0.){ bl=.35+.65*step(.0,sin(uTime*aCol.w*6.2831)); }
        float vis=clamp(px/uMin,0.,1.);
        vC=vec4(aCol.rgb*bl*(.25+.75*vis)*(1.-fogAmt(wp.xyz)*.8),1.);
        gl_PointSize=clamp(px,uMin,uMax);
        gl_Position=projectionMatrix*viewMatrix*wp; }`,
    fragmentShader: `varying vec4 vC; void main(){ vec2 q=gl_PointCoord-.5; float d=length(q)*2.; if(d>1.) discard;
      float a=exp(-d*d*5.)*.85+smoothstep(.25,.0,d)*.9; gl_FragColor=vec4(vC.rgb*a,1.); }`,
  });
}

/* ---------------------------------------------------------------- light beam for residents */
export function beamMaterial() {
  return new THREE.ShaderMaterial({
    uniforms: { ...U, uColor: { value: new THREE.Color(1, .7, .3) }, uH: { value: 90 }, uPhase: { value: 0 }, uAmt: { value: 1 } },
    transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.DoubleSide,
    vertexShader: `varying vec3 vW; varying float vY; void main(){ vec4 wp=modelMatrix*vec4(position,1.); vW=wp.xyz; vY=position.y; gl_Position=projectionMatrix*viewMatrix*wp; }`,
    fragmentShader: COMMON + /* glsl */`
      uniform vec3 uColor; uniform float uH, uPhase, uAmt; varying vec3 vW; varying float vY;
      void main(){ float k=clamp(vY/uH,0.,1.); float a=pow(1.-k,1.6)*(.8+.2*sin(uTime*1.7+uPhase+vY*.08));
        vec3 V=normalize(cameraPosition-vW);
        gl_FragColor=vec4(uColor*a*.9*uAmt*(1.-fogAmt(vW)*.6),1.); }`,
  });
}

export function discMaterial() {
  return new THREE.ShaderMaterial({
    uniforms: { ...U, uColor: { value: new THREE.Color(1, .7, .3) }, uAmt: { value: 1 } },
    transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
    vertexShader: `varying vec2 vUv; varying vec3 vW; void main(){ vUv=uv; vec4 wp=modelMatrix*vec4(position,1.); vW=wp.xyz; gl_Position=projectionMatrix*viewMatrix*wp; }`,
    fragmentShader: COMMON + /* glsl */`
      uniform vec3 uColor; uniform float uAmt; varying vec2 vUv; varying vec3 vW;
      void main(){ float d=length(vUv-.5)*2.; if(d>1.) discard; float ring=exp(-pow((d-fract(uTime*.35))*6.,2.))*.5*(1.-fract(uTime*.35));
        float a=exp(-d*d*3.5)*.8+ring; gl_FragColor=vec4(uColor*a*uAmt,1.); }`,
  });
}

/* ---------------------------------------------------------------- post: vignette + grain + slight chroma */
export const FinalShader = {
  uniforms: { tDiffuse: { value: null }, uTime: { value: 0 } },
  vertexShader: `varying vec2 vUv; void main(){ vUv=uv; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }`,
  fragmentShader: /* glsl */`
    uniform sampler2D tDiffuse; uniform float uTime; varying vec2 vUv;
    float h21(vec2 p){ vec3 p3=fract(vec3(p.xyx)*.1031); p3+=dot(p3,p3.yzx+33.33); return fract((p3.x+p3.y)*p3.z); }
    void main(){
      vec2 c=vUv-.5; float r=dot(c,c);
      vec2 off=c*r*.004;
      vec3 col=vec3(texture2D(tDiffuse,vUv+off).r,texture2D(tDiffuse,vUv).g,texture2D(tDiffuse,vUv-off).b);
      col*=1.-smoothstep(.12,.62,r)*.62;
      // gentle teal-shadows / warm-highlights grade
      float l=dot(col,vec3(.299,.587,.114));
      col=mix(col*vec3(.94,.99,1.12),col*vec3(1.06,1.0,.93),smoothstep(.15,.7,l));
      col+=(h21(vUv*vec2(1731.,977.)+fract(uTime)*50.)-.5)*.022;
      gl_FragColor=vec4(col,1.);
    }`,
};
