// Shaders & materials for the Kyiv scene (linear HDR output; tone mapping happens in OutputPass).
// One set of uniforms (U) drives night / dusk / day lighting for every material.
import * as THREE from 'three';

export const U = {
  uTime: { value: 0 },
  uFogColor: { value: new THREE.Color(0.036, 0.056, 0.120) },
  uFogDensity: { value: 0.00048 },
  uSunDir: { value: new THREE.Vector3(-0.45, 0.62, -0.64).normalize() },   // dominant light (moon at night, sun by day)
  uSunCol: { value: new THREE.Vector3(0.17, 0.22, 0.36) },
  uAmbTop: { value: new THREE.Vector3(0.040, 0.062, 0.140) },
  uAmbBot: { value: new THREE.Vector3(0.060, 0.040, 0.032) },
  uSkyZen: { value: new THREE.Vector3(0.0015, 0.003, 0.012) },
  uSkyMid: { value: new THREE.Vector3(0.012, 0.026, 0.075) },
  uTrueSun: { value: new THREE.Vector3(0, -1, 0) },
  uMoonDir: { value: new THREE.Vector3(-0.45, 0.62, -0.64).normalize() },
  uNight: { value: 1 },        // 1 = all lights on, 0 = daylight (lamps/windows off)
  uDay: { value: 0 },          // 0 night .. 1 full day
  uStars: { value: 1 },
  uGlow: { value: 1 },         // warm city glow strength
  uSkyline: { value: 1 },      // 1 = hilly horizon silhouette (Kyiv), ~0.3 = flat city
};
export const MASK = {          // land-cover rasters shared by terrain / water / trees
  uLC1: { value: null }, uLC2: { value: null }, uLCBox: { value: new THREE.Vector4(0, 0, 1, 1) },
};
export const REFL = { uRefl: { value: null }, uReflVP: { value: new THREE.Matrix4() }, uHasRefl: { value: 0 } };

const COMMON = /* glsl */`
uniform float uTime, uNight, uDay, uFogDensity, uStars, uGlow, uSkyline; uniform vec3 uFogColor, uSunDir, uSunCol, uAmbTop, uAmbBot, uSkyZen, uSkyMid, uTrueSun, uMoonDir;
float h11(float p){ p=fract(p*.1031); p*=p+33.33; p*=p+p; return fract(p); }
float h21(vec2 p){ vec3 p3=fract(vec3(p.xyx)*.1031); p3+=dot(p3,p3.yzx+33.33); return fract((p3.x+p3.y)*p3.z); }
float vn(vec2 p){ vec2 i=floor(p), f=fract(p); f=f*f*(3.-2.*f);
  return mix(mix(h21(i),h21(i+vec2(1,0)),f.x), mix(h21(i+vec2(0,1)),h21(i+vec2(1,1)),f.x), f.y); }
float fbm(vec2 p){ float a=.5,s=0.; for(int i=0;i<4;i++){ s+=a*vn(p); p=p*2.03+7.1; a*=.5; } return s; }
vec3 ambient(vec3 N){ return mix(uAmbBot,uAmbTop,N.y*.5+.5); }
vec3 applyFog(vec3 c, vec3 wp){
  float d=distance(wp,cameraPosition);
  float hf=exp(-max(wp.y,0.)/(90.+160.*uDay));
  float k=d*uFogDensity*(0.7+0.6*hf);
  float f=1.-exp(-k*k);
  return mix(c,uFogColor,f);
}
float fogAmt(vec3 wp){ float d=distance(wp,cameraPosition); float k=d*uFogDensity; return 1.-exp(-k*k); }
vec3 skyColor(vec3 d){
  float h=d.y;
  vec3 hor=uFogColor;
  vec3 col=mix(hor,uSkyMid,smoothstep(0.,.18,h)); col=mix(col,uSkyZen,smoothstep(.12,.75,h));
  return col;
}
`;

const LC = /* glsl */`
uniform sampler2D uLC1, uLC2; uniform vec4 uLCBox;
vec2 lcUV(vec3 wp){ return (wp.xz-uLCBox.xy)/uLCBox.zw; }
float shadowSun(vec3 wp){
  if(uSunDir.y<.08 || uDay<.2 || distance(wp,cameraPosition)>3000.) return 1.;
  vec2 L=normalize(uSunDir.xz+1e-5); float tanE=uSunDir.y/max(length(uSunDir.xz),1e-3);
  float s=1.;
  for(int i=1;i<=7;i++){ float t=float(i)*float(i)*1.7+2.; vec2 uv=lcUV(vec3(wp.x+L.x*t,0.,wp.z+L.y*t)); float bh=texture2D(uLC2,uv).a*480.; s=min(s,1.-clamp((bh-(t*tanE+0.4))/1.6,0.,1.)); }
  return mix(1.,s,smoothstep(.2,.5,uDay));
}
`;

/* ---------------------------------------------------------------- buildings */
export function buildingMaterial() {
  return new THREE.ShaderMaterial({
    uniforms: { ...U },
    side: THREE.DoubleSide,
    extensions: { derivatives: true },
    vertexShader: /* glsl */`
      attribute vec4 aWall; attribute vec3 aColor; attribute vec3 aInfo;
      varying vec3 vW; varying vec4 vWall; varying vec3 vCol; varying vec3 vInfo;
      void main(){ vec4 wp=modelMatrix*vec4(position,1.); vW=wp.xyz; vWall=aWall; vCol=aColor; vInfo=aInfo;
        gl_Position=projectionMatrix*viewMatrix*wp; }`,
    fragmentShader: COMMON + /* glsl */`
      varying vec3 vW; varying vec4 vWall; varying vec3 vCol; varying vec3 vInfo;
      // vWall: x = u (cells), y = v (m above lowest ground), z = seed, w = building height
      // vInfo: x = kind (0 old masonry,1 panel block,2 glass tower,3 industrial,4 house,5 church,6 infrastructure,7 monument), y = floor height, z = lit landmark
      void main(){
        vec3 N=normalize(cross(dFdx(vW),dFdy(vW)));
        vec3 V=normalize(cameraPosition-vW);
        if(dot(N,V)<0.) N=-N;
        float kind=floor(vInfo.x+.5), fh=vInfo.y, lm=vInfo.z;
        float bid=vWall.z, H=vWall.w;
        float roof=step(.45,N.y);
        float ndl=max(dot(N,uSunDir),0.);
        vec3 light=ambient(N)+uSunCol*ndl;
        vec3 alb=vCol, emis=vec3(0.);
        float sky=1.-pow(1.-max(dot(N,V),0.),3.);
        if(roof>.5){
          float n=fbm(vW.xz*.35);
          float lum=dot(vCol,vec3(.33));
          alb=vCol*(.75+.5*n)*(.85+.3*h11(bid*5.1));
          alb*=.88+.24*h21(floor(vW.xz*1.3));
          light+=vec3(.035,.02,.012)*uNight*uGlow;
          if(kind==6.) alb=vec3(.28,.28,.29)*(.8+.4*n);
          if(lm>.5) emis+=alb*vec3(1.,.72,.38)*.35*uNight;
          light*=.62+.38*uDay;
        } else {
          float cw=1.;
          vec2 cell=vec2(vWall.x, vWall.y/fh);
          vec2 id=floor(cell), f=fract(cell);
          float floorsN=floor(H/fh);
          float occ=mix(.2,.85,h11(bid*1.7+3.));
          float cool=step(.80,h11(bid*3.3+9.));
          float slot=floor(uTime*.035+h21(id.yx+bid)*9.);
          float r=h21(id*1.31+bid*7.7+slot*.37);
          float isOn=step(r,occ)*step(id.y+.5,floorsN-.2)*step(-.5,id.y);
          float pane=0., balc=0.;
          vec3 warm=mix(vec3(1.,.58,.24),vec3(1.,.78,.46),h21(id+4.));
          float inten=.6+.8*h21(id*3.7+bid);
          if(kind<.5){                 // old masonry: tall framed windows, cornice
            vec2 lo=smoothstep(vec2(.20,.14),vec2(.25,.19),f), hi=1.-smoothstep(vec2(.76,.78),vec2(.81,.84),f);
            pane=lo.x*lo.y*hi.x*hi.y;
            float arch=step(f.y,.66)+step(.66,f.y)*step(abs(f.x-.5),.30*sqrt(max(1.-pow((f.y-.66)/.18,2.),0.)));
            pane*=arch;
            alb*=1.-.22*smoothstep(.10,.0,abs(f.y-.96));            // cornice shadow line
            alb=mix(alb,alb*1.18,step(.9,f.x)+step(f.x,.1));         // pilasters
          } else if(kind<1.5){         // panel block: window + loggia strips, panel seams
            float bal=step(2.,mod(id.x,3.));
            vec2 lo=smoothstep(vec2(.14,.28),vec2(.18,.32),f), hi=1.-smoothstep(vec2(.80,.82),vec2(.84,.86),f);
            pane=lo.x*lo.y*hi.x*hi.y*(1.-bal);
            float lg=smoothstep(.0,.04,f.x)*(1.-smoothstep(.96,1.,f.x))*smoothstep(.04,.1,f.y)*(1.-smoothstep(.62,.68,f.y));
            balc=bal*lg;
            alb*=1.-.35*bal*step(f.y,.66)*step(.04,f.y);             // recessed loggia
            alb*=1.-.10*step(f.y,.05)-.08*step(fract(vWall.x*.5),.04);   // seams
            alb=mix(alb,alb*vec3(1.1,1.05,.9),h21(id*.7+bid)*.5);
            if(id.y<.5) pane*=.0;
          } else if(kind<2.5){         // glass tower: ribbon glazing
            vec2 lo=smoothstep(vec2(.04,.10),vec2(.06,.14),f), hi=1.-smoothstep(vec2(.94,.88),vec2(.97,.92),f);
            pane=lo.x*lo.y*hi.x*hi.y;
            alb=mix(alb,vec3(.05,.08,.12),.6);
            cool=1.; occ=.35+.4*h11(bid);
            isOn=step(h21(vec2(id.y,bid)*3.1),occ)*step(id.y+.5,floorsN-.2)*step(-.5,id.y)*step(.15,h21(id*1.7+bid));
            inten=.9+.6*h21(vec2(id.y,bid));
          } else if(kind<3.5){         // industrial / sheds: sparse high windows
            vec2 lo=smoothstep(vec2(.1,.55),vec2(.14,.58),f), hi=1.-smoothstep(vec2(.86,.80),vec2(.9,.84),f);
            pane=lo.x*lo.y*hi.x*hi.y*step(mod(id.x,2.),.5)*step(id.y,.5+floorsN*.5);
            occ*=.35; alb*=.85+.3*step(fract(vWall.x*2.),.5)*.4;         // corrugated stripes
          } else if(kind<4.5){         // houses
            vec2 lo=smoothstep(vec2(.30,.30),vec2(.34,.34),f), hi=1.-smoothstep(vec2(.66,.72),vec2(.70,.76),f);
            pane=lo.x*lo.y*hi.x*hi.y; occ*=.8;
          } else if(kind<5.5){         // churches: few narrow windows
            vec2 lo=smoothstep(vec2(.38,.25),vec2(.42,.3),f), hi=1.-smoothstep(vec2(.58,.7),vec2(.62,.78),f);
            pane=lo.x*lo.y*hi.x*hi.y*step(.5,id.y); occ=.3;
          }
          // ground floor: shopfronts, warm and bright
          if(id.y<.5 && id.y>-.5 && kind<2.5 && kind!=1.){
            vec2 lo2=smoothstep(vec2(.06,.10),vec2(.10,.16),f), hi2=1.-smoothstep(vec2(.90,.80),vec2(.94,.88),f);
            pane=lo2.x*lo2.y*hi2.x*hi2.y; isOn=step(h21(id+bid),.72); inten=1.35;
          }
          if(kind==1. && id.y<.5 && id.y>-.5){ // panel block: entrance doors every few cells + dark base
            float door=step(2.,mod(id.x,5.))*step(mod(id.x,5.),2.5)*smoothstep(.2,.3,f.x)*(1.-smoothstep(.7,.8,f.x))*(1.-smoothstep(.7,.8,f.y));
            alb*=.7; emis+=vec3(1.,.8,.5)*door*.9*uNight; alb=mix(alb,vec3(.03),door*.8);
          }
          if(vWall.y>H-.6) pane=0.;
          if(kind>5.5){ pane=0.; balc=0.; }
          float lod=smoothstep(260.,1500.,distance(vW,cameraPosition));       // far away: windows average out instead of aliasing
          pane=mix(pane,.42*step(.5,pane+.5*lod),lod*.8); balc=mix(balc,.3,lod*.6);
          isOn=mix(isOn,occ*.9,lod*.55);
          float flick=.82+.18*sin(uTime*(.6+h21(id)*1.5)+h21(id.yx)*40.);
          float tv=step(.93,h21(id*2.1+bid))*(.6+.4*sin(uTime*7.+h21(id)*30.));
          vec3 cl=vec3(.55,.75,1.);
          vec3 wc=mix(warm,cl,max(cool,tv*.9));
          emis+=wc*(pane+balc*.45)*isOn*inten*flick*uNight*1.22;
          // glass: dark by night, sky/sun reflection by day
          vec3 refl=skyColor(reflect(-V,N))*.9+uSunCol*pow(max(dot(reflect(-V,N),uSunDir),0.),40.)*.7;
          float gl=pane*(1.-isOn*uNight)+balc*.5;
          float fres=.06+.9*pow(1.-max(dot(N,V),0.),3.);
          vec3 glassC=vec3(.025,.04,.065)*(.4+.6*uDay)+refl*fres*(kind==2.?1.6:.55);
          alb=mix(alb,glassC*(kind==2.?1.:.8),gl*.9);
          if(kind==2.) alb=mix(alb,glassC,.5*(1.-pane));
          // ao + warm street bounce
          float yy=max(vWall.y,0.);
          alb*=.62+.38*smoothstep(0.,7.,yy);
          emis+=alb*vec3(1.,.5,.18)*.72*exp(-yy/6.)*uNight*uGlow;
          emis+=vec3(.10,.14,.26)*smoothstep(H-.7,H-.1,vWall.y)*.45*uNight;       // cornice catches moonlight
          // lit landmarks: warm floodlights wash the facade from below
          if(lm>.5) emis+=vCol*vec3(1.,.74,.40)*(.62*exp(-yy/26.)+.12)*uNight;
          light*=1.;
        }
        vec3 col=alb*light+emis;
        col+=pow(1.-max(dot(N,V),0.),4.)*vec3(.03,.045,.09)*(1.-uDay);
        gl_FragColor=vec4(applyFog(col,vW),1.);
      }`,
  });
}

/* ---------------------------------------------------------------- roads */
// layer: 0 pavement, 1 asphalt, 2 glow(additive), 3 tram/rail
export function roadMaterial(layer) {
  return new THREE.ShaderMaterial({
    uniforms: { ...U, ...MASK, uLayer: { value: layer } },
    transparent: layer === 2,
    depthWrite: layer !== 2,
    blending: layer === 2 ? THREE.AdditiveBlending : THREE.NormalBlending,
    polygonOffset: true, polygonOffsetFactor: -1 - layer, polygonOffsetUnits: -1 - layer,
    vertexShader: /* glsl */`
      attribute vec4 aRoad; varying vec4 vRoad; varying vec3 vW;
      void main(){ vec4 wp=modelMatrix*vec4(position,1.); vW=wp.xyz; vRoad=aRoad; gl_Position=projectionMatrix*viewMatrix*wp; }`,
    fragmentShader: COMMON + LC + /* glsl */`
      uniform float uLayer; varying vec4 vRoad; varying vec3 vW;
      void main(){
        float s=vRoad.x, t=vRoad.y, frac=vRoad.z, W=vRoad.w;
        float at=abs(t);
        vec3 V=normalize(cameraPosition-vW);
        float graze=pow(1.-clamp(V.y,0.,1.),2.5);
        float spacing=34.;
        float ps=fract(s/spacing);
        float poolAlong=exp(-pow((ps-.5)*spacing/10.5,2.));
        float side=smoothstep(.15,1.,at);
        float pool=poolAlong*(.35+.65*side);
        vec3 sod=vec3(1.,.50,.16);
        vec3 up=ambient(vec3(0.,1.,0.))+uSunCol*max(uSunDir.y,0.)*(uLayer<1.5?shadowSun(vW):1.);
        vec3 col;
        float dist=distance(vW,cameraPosition);
        if(uLayer>1.5 && uLayer<2.5){
          float fall=1.-smoothstep(frac*.6,1.,at);
          float p=poolAlong*fall*fall;
          col=sod*p*.26*(.4+.6*smoothstep(.0,.5,fall));
          col+=sod*.018*fall*fall;
          col*=uNight*(1.-smoothstep(900.,2600.,dist));
          gl_FragColor=vec4(applyFog(col,vW)*(1.-fogAmt(vW)),1.); return;
        }
        if(uLayer>2.5){ // tram / rail bed: ballast, sleepers, two steel rails
          float n=fbm(vW.xz*1.3);
          vec3 alb=vec3(.16,.15,.14)*(.7+.6*n);
          float sl=step(.55,fract(s/.65))*step(abs(t),.9); alb=mix(alb,vec3(.10,.07,.05),sl*.7);
          float rl=step(abs(abs(t)-.55),.07); alb=mix(alb,vec3(.45,.47,.5),rl);
          col=alb*up*.9+sod*pool*.05*uNight+rl*uSunCol*.05*pow(graze,2.)*uDay;
          col+=rl*vec3(.8,.8,.9)*.05*graze*uNight;
          gl_FragColor=vec4(applyFog(col,vW),1.); return;
        }
        if(uLayer<.5){ // pavement / plaza paving
          float n=mix(fbm(vW.xz*.6),.5,smoothstep(120.,400.,dist));
          float tl=1.-smoothstep(150.,400.,dist); float tile=mix(1.,smoothstep(.0,.06,fract(vW.x*.4))*smoothstep(.0,.06,fract(vW.z*.4)),tl);
          vec3 alb=vec3(.22,.215,.205)*(.75+.5*n)*(.82+.18*tile);
          alb=mix(alb,alb*vec3(.9,.85,.8),smoothstep(.85,1.,at)*.5);         // kerb edge
          alb*=1.-.45*texture2D(uLC1,lcUV(vW)).a;
          col=alb*up+sod*pool*.10*uNight;
        } else {       // asphalt
          float n=mix(fbm(vW.xz*.9),.5,smoothstep(100.,350.,dist));
          vec3 alb=vec3(.075,.077,.085)*(.7+.8*n);
          float tt=t/max(frac,.001);
          float centre=step(abs(tt),.028)*step(fract(s/7.),.5)*step(6.,W);
          float edge=step(.90,abs(tt))*step(abs(tt),.94)*step(5.,W);
          alb=mix(alb,vec3(.55,.55,.5),(centre+edge*.8)*.8*smoothstep(500.,90.,dist));
          alb*=1.-.38*texture2D(uLC1,lcUV(vW)).a;
          col=alb*up;
          float ps2=exp(-pow((ps-.5)*spacing/(3.5+16.*graze),2.));
          float refl=ps2*(.4+.6*smoothstep(.1,.9,at))*graze;
          col+=(sod*refl*1.05+vec3(.02,.035,.08)*graze*(.6+.8*n))*uNight*(.4+.6*(1.-uDay));
          col+=sod*pool*.27*uNight;
          col+=skyColor(reflect(-V,vec3(0.,1.,0.)))*graze*.12*uDay*(.5+.5*n);
        }
        gl_FragColor=vec4(applyFog(col,vW),1.);
      }`,
  });
}

/* ---------------------------------------------------------------- terrain (land cover: urban / park / forest / sand / industrial) */
export function terrainMaterial() {
  return new THREE.ShaderMaterial({
    uniforms: { ...U, ...MASK },
    polygonOffset: true, polygonOffsetFactor: 2, polygonOffsetUnits: 2,
    vertexShader: `attribute vec3 normal2; varying vec3 vW; varying vec3 vN; void main(){ vec4 wp=modelMatrix*vec4(position,1.); vW=wp.xyz; vN=normal; gl_Position=projectionMatrix*viewMatrix*wp; }`,
    fragmentShader: COMMON + LC + /* glsl */`
      varying vec3 vW; varying vec3 vN;
      void main(){
        vec2 uv=lcUV(vW); vec3 N=normalize(vN);
        vec4 a=vec4(0.), b=vec4(0.);
        float inside=step(0.,uv.x)*step(uv.x,1.)*step(0.,uv.y)*step(uv.y,1.);
        if(inside>.5){ a=texture2D(uLC1,uv); b=texture2D(uLC2,uv); }
        if(a.r>.5) discard;
        float ao=a.a*inside;
        vec2 p=vW.xz; float dd=distance(vW,cameraPosition);
        float n=fbm(p*.045), n2=mix(fbm(p*.5),.5,smoothstep(80.,300.,dd)), n3=fbm(p*.012+3.);
        float slope=1.-N.y;
        vec3 urban=vec3(.20,.195,.185)*(.7+.6*n)*(.85+.3*n2);
        vec3 grass=mix(vec3(.12,.25,.05),vec3(.20,.31,.08),n)*(.8+.4*n2);
        vec3 forest=vec3(.05,.12,.035)*(.7+.6*n2);
        vec3 sand=vec3(.55,.48,.32)*(.85+.3*n2);
        vec3 ind=vec3(.20,.19,.18)*(.8+.4*n2);
        vec3 yard=mix(urban,grass*.9,.82);
        vec3 wild=mix(grass,forest,smoothstep(.4,.7,n3));            // outside the mapped area: wooded hills / fields
        vec3 alb=mix(urban,yard,b.b);
        alb=mix(alb,ind,b.g); alb=mix(alb,sand,b.r); alb=mix(alb,grass,a.g); alb=mix(alb,forest,a.b);
        alb=mix(wild*1.0,alb,inside);
        alb=mix(alb,vec3(.18,.15,.12)*(.8+.4*n2),smoothstep(.22,.5,slope)*(1.-a.b));   // eroded slopes
        alb*=1.-.5*ao*(1.-a.g*.5-a.b*.5);                      // contact darkening beside walls
        float ndl=max(dot(N,uSunDir),0.);
        vec3 light=ambient(N)+uSunCol*ndl*shadowSun(vW);
        vec3 col=alb*light;
        // beyond the mapped slice: far suburbs as scattered lights
        float outer=1.-inside; if(inside>.5){ vec2 e2=min(uv,1.-uv); outer=1.-smoothstep(0.,.03,min(e2.x,e2.y)); }
        float cl=smoothstep(.45,.65,fbm(p*.0007+11.))*smoothstep(.5,.2,n3*.0+fbm(p*.0021));
        float lamp=step(.9,h21(floor(p/80.)))*cl;
        col+=vec3(1.,.6,.3)*cl*.025*uNight*outer;
        // night: city glow on courtyards, lamp-lit lawns stay dark
        col+=alb*vec3(.9,.45,.15)*.085*uNight*uGlow*(1.-a.g*.7-a.b*.9)*inside*(1.-.6*ao);
        gl_FragColor=vec4(applyFog(col,vW),1.);
      }`,
  });
}

/* ---------------------------------------------------------------- sky */
export function skyMaterial() {
  return new THREE.ShaderMaterial({
    uniforms: { ...U },
    side: THREE.BackSide, depthWrite: false, depthTest: false,
    vertexShader: `varying vec3 vD; void main(){ vD=normalize(position); vec4 p=projectionMatrix*modelViewMatrix*vec4(position,1.); gl_Position=p.xyww; }`,
    fragmentShader: COMMON + /* glsl */`
      varying vec3 vD;
      void main(){
        vec3 d=normalize(vD); float h=d.y;
        vec3 col=skyColor(d);
        // warm light-pollution band over the city (night) / sun glow (dusk, day)
        col+=vec3(.20,.085,.03)*.55*exp(-pow(max(h,0.)/.07,2.))*smoothstep(-.1,.05,h+.03)*uNight*(1.-uDay);
        col+=vec3(.0,.02,.05)*exp(-pow(h/.22,2.))*(1.-uDay);
        float sd=max(dot(d,uTrueSun),0.);
        col+=vec3(1.,.62,.30)*pow(sd,6.)*.5*(1.-uDay*.5)*step(-.2,uTrueSun.y)+vec3(1.,.8,.55)*pow(sd,64.)*.8*step(-.2,uTrueSun.y);
        col+=vec3(3.,2.7,2.2)*smoothstep(.99965,.99985,sd)*step(0.,uTrueSun.y+.03);
        if(h<0.) col=mix(uFogColor,uFogColor,clamp(-h*8.,0.,1.));
        // distant city silhouette & lights on the horizon
        float az=atan(d.z,d.x);
        float hh=.009+uSkyline*(.004+.03*vn(vec2(az*40.,1.))*vn(vec2(az*9.,5.))+.02*step(.97,vn(vec2(az*55.,7.))));
        float inCity=step(h,hh)*step(-.01,h);
        vec3 sil=mix(uFogColor*.55,uFogColor*.9,uDay);
        vec2 lp=vec2(az*1100.,h*1100.);
        float lit=step(.985,h21(floor(lp)))*smoothstep(.0,.004,hh-h)*(1.-uDay)*uNight;
        col=mix(col,sil,inCity*.92);
        col+=vec3(1.,.7,.4)*lit*.9;
        // stars + moon
        vec2 sp=vec2(az*60.,asin(clamp(h,-1.,1.))*120.);
        vec2 id=floor(sp); float r=h21(id); float st=step(.9965,r)*smoothstep(.12,.45,h);
        vec2 q=fract(sp)-.5; st*=exp(-dot(q,q)*28.)*(.6+.4*sin(uTime*2.+r*100.));
        col+=vec3(.75,.85,1.)*st*1.1*uStars;
        float md=dot(d,uMoonDir);
        col+=(vec3(.55,.68,1.)*smoothstep(.99945,.99975,md)*4.+vec3(.10,.15,.30)*pow(max(md,0.),150.)*1.2+vec3(.03,.045,.10)*pow(max(md,0.),12.))*uStars;
        // day clouds
        if(h>.02){ vec2 cp=d.xz/(h+.15)*1.6; float c=smoothstep(.52,.78,fbm(cp+uTime*.004)); col=mix(col,vec3(.95,.96,1.)*(.55+.45*uDay)*dot(uSunCol,vec3(.33))*.62,c*.55*uDay*smoothstep(.02,.2,h)); }
        gl_FragColor=vec4(col,1.);
      }`,
  });
}

/* ---------------------------------------------------------------- water: planar reflection of the whole city + waves */
export function waterMaterial() {
  return new THREE.ShaderMaterial({
    uniforms: { ...U, ...MASK, ...REFL },
    extensions: { derivatives: true },
    polygonOffset: true, polygonOffsetFactor: -4, polygonOffsetUnits: -4,
    vertexShader: `varying vec3 vW; void main(){ vec4 wp=modelMatrix*vec4(position,1.); vW=wp.xyz; gl_Position=projectionMatrix*viewMatrix*wp; }`,
    fragmentShader: COMMON + LC + /* glsl */`
      uniform sampler2D uRefl; uniform mat4 uReflVP; uniform float uHasRefl; varying vec3 vW;
      vec2 wave(vec2 p,float t){
        float a=sin(p.x*.9+t*1.1)+sin(p.y*1.3-t*.8)+sin((p.x+p.y)*.55+t*.6)+sin((p.x-p.y)*1.7-t*1.4)*.5;
        float b=cos(p.x*1.2-t*.9)+cos(p.y*.8+t*1.2)+cos((p.x-p.y)*.7+t*.7)+cos((p.x+p.y)*1.9+t*1.3)*.5;
        return vec2(a,b)*.04; }
      void main(){
        vec2 uv=lcUV(vW);
        float inside=step(0.,uv.x)*step(uv.x,1.)*step(0.,uv.y)*step(uv.y,1.);
        float wm=texture2D(uLC1,uv).r;
        if(inside<.5 || wm<.5) discard;
        // shore proximity: sample the mask around (cheap soft shore band)
        float e=0.; vec2 st=vec2(14./uLCBox.z,14./uLCBox.w);
        e+=texture2D(uLC1,uv+vec2(st.x,0.)).r+texture2D(uLC1,uv-vec2(st.x,0.)).r+texture2D(uLC1,uv+vec2(0.,st.y)).r+texture2D(uLC1,uv-vec2(0.,st.y)).r;
        float shore=1.-e*.25;
        vec3 V=normalize(cameraPosition-vW);
        vec2 p=vW.xz;
        float wd=distance(vW,cameraPosition);
        float far=smoothstep(500.,2400.,wd);
        float nf=1.-smoothstep(180.,1100.,wd);              // small ripples fade out before they alias into a checker pattern
        vec2 pw=p+vec2(fbm(p*.017),fbm(p*.017+7.3)-.5)*22.;                   // domain warp + rotated second octave: no regular lattice in the glitter
        vec2 pr=mat2(.83,.56,-.56,.83)*pw*1.3+11.;
        vec2 nx=wave(pw*.45,uTime)*(.55+.45*nf)+wave(pr,uTime*1.3)*.6*nf+(vec2(fbm(p*.08+uTime*.03),fbm(p*.08-uTime*.04+9.))-.5)*.25*(.4+.6*nf);
        nx*=1.-far*.6;
        vec3 N=normalize(vec3(nx.x,1.,nx.y));
        float ndv=max(dot(N,V),0.);
        float fres=.04+.96*pow(1.-ndv,3.5);
        vec3 R=reflect(-V,N);
        vec3 skyC=skyColor(R)+uSunCol*pow(max(dot(R,uSunDir),0.),600.)*(8.*uDay+2.5*(1.-uDay));
        vec3 refl=skyC;
        if(uHasRefl>.5){
          vec4 rc=uReflVP*vec4(vW,1.);
          vec2 ruv=rc.xy/rc.w*.5+.5;
          float amp=.011/(1.+wd*.0012);
          vec2 off=vec2(nx.x*.6+nx.y*.2,nx.y*1.0+nx.x*.2)*amp*(1.+4.*smoothstep(0.,.5,1.-ndv));
          vec3 acc=vec3(0.); float wsum=0.;
          for(int i=-3;i<=3;i++){ float k=float(i)/3.; float w=exp(-k*k*1.6);
            vec2 uu=ruv+off+vec2(0.,k*.0075*(1.-far*.6)*(.4+3.*(1.-ndv))+.0)+vec2(k*.0012,0.);
            acc+=texture2D(uRefl,uu).rgb*w; wsum+=w; }
          vec3 rr=acc/wsum;
          float edge=smoothstep(0.,.03,ruv.x)*smoothstep(1.,.97,ruv.x)*smoothstep(0.,.03,ruv.y)*smoothstep(1.,.97,ruv.y);
          refl=mix(skyC,rr,edge);
        }
        vec3 deep=mix(vec3(.004,.012,.024),vec3(.03,.075,.095),uDay)*(1.-fres);
        deep=mix(deep,vec3(.05,.10,.09)*(.3+.7*uDay),shore*.55);     // shallows near the banks
        vec3 col=deep+refl*fres*mix(1.5,1.,uDay);
        // lamp glints on ripples (night)
        float sp=pow(max(dot(R,uMoonDir),0.),mix(80.,500.,nf));
        col+=vec3(.7,.8,1.)*sp*mix(.7,1.7,nf)*(1.-uDay)*uStars;
        float sparkle=pow(max(sin(p.x*2.3+nx.x*40.+uTime*.9)*sin(p.y*2.1+nx.y*40.-uTime*.7),0.),10.)*(1.-smoothstep(90.,380.,wd));
        col+=(vec3(1.,.6,.3)*.10*uNight+uSunCol*.05*uDay)*sparkle*fres;
        col+=vec3(.9,.95,1.)*smoothstep(.5,.0,shore*1.2-.3+fbm(p*.4+uTime*.2)*.3)*.02*shore;  // foam hint
        gl_FragColor=vec4(applyFog(col,vW),1.);
      }`,
  });
}

/* ---------------------------------------------------------------- instanced trees / domes / cars / people */
export function instMaterial(kind) {
  // kind: 'tree' | 'dome' | 'car' | 'person'
  return new THREE.ShaderMaterial({
    uniforms: { ...U },
    extensions: { derivatives: true },
    side: kind === 'tree' ? THREE.DoubleSide : THREE.FrontSide,
    vertexShader: /* glsl */`
      attribute vec4 aPos;    // xyz position, w = yaw / seed
      attribute vec4 aSc;     // scale xyz, w = seed
      attribute vec3 aPart;   // per-vertex: part id, shade
      attribute vec3 aCol;
      varying vec3 vW; varying vec3 vCol; varying float vPart; varying float vSh; varying float vSeed; varying vec3 vCen; varying float vBase;
      uniform float uTime;
      void main(){
        vec3 p=position*aSc.xyz;
        ${kind === 'tree' ? 'p.xz+=sin(uTime*1.3+aPos.x*.2+aPos.z*.1)*.12*max(position.y-.4,0.)*aSc.y*.15;' : ''}
        float c=cos(aPos.w), s=sin(aPos.w);
        p=vec3(c*p.x+s*p.z,p.y,-s*p.x+c*p.z);
        vec4 wp=vec4(aPos.xyz+p,1.);
        vW=wp.xyz; vCol=aCol; vPart=aPart.x; vSh=aPart.y; vSeed=aSc.w; vCen=aPos.xyz+vec3(0.,.66*aSc.y,0.); vBase=aPos.y;
        gl_Position=projectionMatrix*viewMatrix*wp; }`,
    fragmentShader: COMMON + /* glsl */`
      varying vec3 vW; varying vec3 vCol; varying float vPart; varying float vSh; varying float vSeed; varying vec3 vCen; varying float vBase;
      void main(){
        vec3 N=normalize(cross(dFdx(vW),dFdy(vW))); vec3 V=normalize(cameraPosition-vW); if(dot(N,V)<0.) N=-N;
        vec3 alb=vCol;
        vec3 emis=vec3(0.);
        float ndl=max(dot(N,uSunDir),0.);
        vec3 light=ambient(N)+uSunCol*ndl;
        ${kind === 'tree' ? `
        if(vPart>.5){
          if(vPart<1.5) N=normalize(mix(N,normalize(vW-vCen),.85));
          vec3 b1=mix(vec3(.07,.17,.035),vec3(.20,.30,.07),vSeed), b2=mix(vec3(.035,.09,.055),vec3(.07,.16,.09),vSeed);
          alb=(vPart>1.5?b2:b1)*(.7+.5*vSh)*vCol;
        } else alb=vec3(.10,.075,.05)*(.7+.6*vSeed);
        ndl=max(dot(N,uSunDir),0.);
        light=ambient(N)*(.55+.6*vSh)+uSunCol*ndl*(.5+.5*vSh);
        emis+=alb*vec3(1.,.55,.22)*.55*uNight*exp(-max(vW.y-vBase,0.)/7.);` : ''}
        ${kind === 'dome' ? `
        vec3 R=reflect(-V,N); vec3 gold=vCol;
        alb=gold*(.55+.25*h21(vW.xz));
        emis=gold*(1.4*uNight+.1)*(.5+.5*smoothstep(-.2,1.,N.y));
        light+=vec3(1.,.8,.4)*pow(max(dot(R,uSunDir),0.),24.)*uDay*2.;` : ''}
        ${kind === 'car' ? `
        alb=mix(vCol,vec3(.03,.04,.06),vPart*.85); light+=vec3(.03)*uNight;` : ''}
        ${kind === 'person' ? `alb=mix(vCol,vec3(.55,.40,.30),vPart);` : ''}
        vec3 col=alb*light+emis;
        gl_FragColor=vec4(applyFog(col,vW),1.);
      }`,
  });
}

/* ---------------------------------------------------------------- glow points (lamps, cars, beacons, residents) */
export function glowPointsMaterial(minPx, maxPx = 70, nightOnly = true) {
  return new THREE.ShaderMaterial({
    uniforms: { ...U, uPx: { value: 1000 }, uMin: { value: minPx }, uMax: { value: maxPx }, uNightOnly: { value: nightOnly ? 1 : 0 } },
    transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
    vertexShader: COMMON + /* glsl */`
      attribute vec4 aCol; attribute float aSize; uniform float uPx, uMin, uMax, uNightOnly; varying vec4 vC;
      void main(){
        vec4 wp=modelMatrix*vec4(position,1.); float d=distance(wp.xyz,cameraPosition);
        float px=aSize*uPx/max(d,1.);
        float bl=1.; if(aCol.w>0.){ bl=.35+.65*step(.0,sin(uTime*aCol.w*6.2831)); }
        float vis=clamp(px/uMin,0.,1.);
        float lamp=mix(1.,mix(.03,1.,uNight),uNightOnly);
        vC=vec4(aCol.rgb*bl*(.25+.75*vis)*(1.-fogAmt(wp.xyz)*.8)*lamp,1.);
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
        gl_FragColor=vec4(uColor*a*.9*uAmt*(1.-fogAmt(vW)*.6)*(1.-.4*uDay),1.); }`,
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
  uniforms: { tDiffuse: { value: null }, uTime: { value: 0 }, uDay: { value: 0 } },
  vertexShader: `varying vec2 vUv; void main(){ vUv=uv; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }`,
  fragmentShader: /* glsl */`
    uniform sampler2D tDiffuse; uniform float uTime, uDay; varying vec2 vUv;
    float h21(vec2 p){ vec3 p3=fract(vec3(p.xyx)*.1031); p3+=dot(p3,p3.yzx+33.33); return fract((p3.x+p3.y)*p3.z); }
    void main(){
      vec2 c=vUv-.5; float r=dot(c,c);
      vec2 off=c*r*.004;
      vec3 col=vec3(texture2D(tDiffuse,vUv+off).r,texture2D(tDiffuse,vUv).g,texture2D(tDiffuse,vUv-off).b);
      col*=1.-smoothstep(.12,.62,r)*mix(.62,.28,uDay);
      float l=dot(col,vec3(.299,.587,.114));
      col=mix(col*vec3(.94,.99,1.12),col*vec3(1.06,1.0,.93),smoothstep(.15,.7,l));
      col+=(h21(vUv*vec2(1731.,977.)+fract(uTime)*50.)-.5)*mix(.022,.010,uDay);
      gl_FragColor=vec4(col,1.);
    }`,
};
