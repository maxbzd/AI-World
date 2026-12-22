// Display-referred palette for the aerial map. Each channel of the overview
// atlas has its own meaning: land cover, building height, street class.
// Coarser mip levels double as blurred masks for shadows and scattered light.
export const shared = `
  uniform sampler2D atlas;
  uniform float manhattan, span, night, dusk, season, radius, valleySoil;
  uniform vec3 sunlight;
  varying vec3 world;
  float hash(vec2 p) {
    vec3 a = fract(p.xyx * vec3(.1031,.1030,.0973));
    a += dot(a,a.yzx+33.33);
    return fract((a.x+a.y)*a.z);
  }
  float noise(vec2 p){
    vec2 i=floor(p), f=fract(p);
    f=f*f*(3.-2.*f);
    return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),
               mix(hash(i+vec2(0,1)),hash(i+vec2(1,1)),f.x),f.y);
  }
  uniform vec4 weather;
  uniform float windTime,elapsed;
  vec2 coord(vec2 p){return vec2(.5)+p*vec2(1.,-1.)/span;}
  // A stable shadow projection shared by streets, rooftops and walls.
  uniform mat4 sunProjection;
  uniform sampler2D sunDepth;
  uniform float shadowStrength;
  float sunShade(vec3 n){
    vec3 uvw=(sunProjection*vec4(world+n*1.8,1.)).xyz*.5+.5;
    float edge=max(abs(uvw.x-.5),abs(uvw.y-.5));
    float weight=shadowStrength*(1.-smoothstep(.36,.495,edge));
    if(weight<.01) return 0.;
    vec2 sz=vec2(textureSize(sunDepth,0));
    vec2 st=uvw.xy*sz-.5, f=fract(st);
    vec2 base=(floor(st)+.5)/sz;
    vec4 samples=vec4(texture2D(sunDepth,base).r,
                      texture2D(sunDepth,base+vec2(1.,0.)/sz).r,
                      texture2D(sunDepth,base+vec2(0.,1.)/sz).r,
                      texture2D(sunDepth,base+1./sz).r);
    vec4 shade=smoothstep(.00012,.00038,uvw.z-samples);
    return weight*mix(mix(shade.x,shade.y,f.x),mix(shade.z,shade.w,f.x),f.y);
  }
  float fogAmount(){
    float range = length(cameraPosition-world)/radius;
    return smoothstep(.61,2.9,range) * mix(.86,.19,smoothstep(13000.,39000.,radius));
  }
  // Match the last terrain fragment to the same atmosphere as the background.
  vec3 horizonLight(vec3 ray){
    float h=ray.y;
    vec3 col=mix(vec3(.756,.859,.936),vec3(.085,.153,.288),night);
    float sunset=min(1.,dusk*1.54)*(1.-weather.x);
    col=mix(col,vec3(1.,.763,.56),sunset);
    vec3 high=mix(vec3(.21,.5,.822),vec3(.009,.023,.089),night);
    high=mix(high,vec3(.363,.491,.732),sunset*.9);
    col=mix(col,high,smoothstep(-.115,.19,h));
    vec3 toSun=normalize(vec3(sunlight.x,.044,sunlight.z));
    float d=length(ray-toSun);
    col+=sunset*vec3(1.,.52,.18)*(.41*exp(-4.4*d)+.61*exp(-22.*d));
    col=mix(col,vec3(1.,.97,.746),sunset*(1.-smoothstep(.018,.02,d)));
    float cloud=noise(ray.xz*10.+h*25.+windTime*.01);
    col+=vec3(.146,.108,.12)*smoothstep(.45,.81,cloud)*smoothstep(.01,.16,h)*(1.-night);
    return mix(col,mix(vec3(.676,.757,.822),vec3(.099,.178,.279),night),weather.x*.8);
  }
  vec3 air(vec3 color) {
    float horizon=smoothstep(1.24,3.4,length(cameraPosition-world)/radius);
    vec3 haze=mix(vec3(.62,.768,.89),vec3(.105,.222,.412),night);
    haze=mix(haze,mix(vec3(.382,.472,.655),vec3(1.,.716,.536),horizon),dusk*1.46*(1.-weather.x));
    float opacity=fogAmount()*(1.-manhattan*.137);
    if(weather.x>0.){
      // Two sampling heights for low fog in the river valley and high clouds.
      vec3 eye=cameraPosition-world;
      vec2 wind=windTime*vec2(12.,4.);
      vec2 low=(world.xz-wind*.21)*vec2(.00055,.00135);
      vec2 p=(world.xz+eye.xz*clamp(850./max(eye.y,1.),0.,.65)-wind)*.00068;
      float clouds=.53*noise(p)+.26*noise(p*2.38)+.14*noise(p*4.6)+.07*noise(p*10.3);
      float stripe=noise(low)*.62+noise(low*3.3)*.38;
      float sheet=smoothstep(.77-weather.x*.34,1.-weather.x*.32,clouds);
      float shadow=noise((world.xz+sunlight.xz*900.-wind)*.00068);
      float band=smoothstep(.41,.75,stripe);
      float valley=1.-smoothstep(30.,170.,world.y);
      float mist=weather.w*(.26+.58*band+.19*valley);
      vec3 grey=mix(vec3(.72,.797,.868),vec3(.459,.563,.673),weather.y);
      haze=mix(haze,grey,weather.x);
      color*=1.-(.11*weather.x+shadow*.37*weather.x)*(1.-night);
      color=mix(color,vec3(.734,.804,.898),weather.z*.28*(1.-night));
      color=mix(color,mix(grey,vec3(.135,.221,.352),night),
        min(.87,mist+sheet*.57*min(1.,weather.x*2.)));
      opacity+=weather.w*.12;
    }
    vec3 result=mix(color,haze,min(.94,opacity));
    float farFade=smoothstep(2.1,4.1,length(world-cameraPosition)/max(radius,925.*manhattan))*(1.-smoothstep(9500.,15700.,radius));
    if(farFade>0.) result=mix(result,horizonLight(normalize(world-cameraPosition)),farFade);
    return result;
  }
  vec3 ambientGlow(vec2 p) {
    vec2 local = textureLod(atlas,p,2.).gb;
    vec2 district = textureLod(atlas,p,4.4).gb;
    return vec3(1.,.50,.21)*local.y*.18 + vec3(.32,.51,.86)*local.x*.094 +
           vec3(.39,.193,.108)*district.y+vec3(.117,.154,.23)*district.x;
  }
`;

export const skyVertex = `
 varying vec3 world;
 void main(){
   world=position;
   gl_Position=projectionMatrix*vec4(mat3(viewMatrix)*position,1.);
   gl_Position.z=gl_Position.w;
 }
`;
export const skyFragment =
  shared +
  `
 void main(){ gl_FragColor=vec4(horizonLight(normalize(world)),1.); }
`;

export const terrainVertex = `
  varying vec3 world, slope;
  void main(){
    world = position;
    slope = normal;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.);
  }
`;

export const terrainFragment =
  shared +
  `
  varying vec3 slope;
  uniform sampler2D boundary;

  // Sample up-sun along the terrain, matching length to the solar elevation.
  float shadow(vec2 uv, float reach) {
    vec2 delta=sunlight.xz*vec2(1.,-1.)/max(.31,sunlight.y)/span;
    float occlusion = 0.;
    for(int i=1; i<=4; i++){
      float d = float(i*i)*4.6*reach;
      float h = textureLod(atlas, uv + delta*d, .15).g*85.;
      occlusion=max(occlusion,smoothstep(d*.45,d*1.3+4.,h));
    }
    return occlusion;
  }

  uniform sampler2D avenues, pavement, ripples, tide;
  uniform vec4 vessels[5];
  uniform vec3 pavingBounds,nearBounds,tideBounds;
  uniform sampler2D nearMap;
  uniform vec3 avenueBounds;
  uniform sampler2D mirrored;
  uniform mat4 mirrorProjection;
  uniform float mirrorAmount;
  float keel(vec2 p,vec2 center,float yaw,float size,float variation){
    float c=cos(yaw),s=sin(yaw);
    vec2 aft=(center-p)/size;
    float dist=dot(aft,vec2(c,-s));
    float side=abs(dot(aft,vec2(s,c)));
    float f=clamp(dist/175.,0.,1.);
    float aa=max(1.,fwidth(side));
    float wake=abs(side-dist*.216-2.-variation*4.);
    return smoothstep(1.,19.,dist)*(1.-smoothstep(.15,1.,f))*
      ((1.-smoothstep(0.,2.4+aa+f*9.,wake))*.61+
      (1.-smoothstep(.1,6.+13.*f,side))*.54);
  }
  vec3 river(vec2 p,vec2 uv){
    vec3 ray=normalize(world-cameraPosition);
    vec2 flow=(elapsed+windTime*.64)*vec2(.87,1.72);
    vec2 longWave=texture2D(ripples,(p+flow)/402.).rg-.502;
    vec2 shortWave=texture2D(ripples,(mat2(.8,.6,-.6,.8)*p-flow)/115.).rg-.502;
    vec2 chop=texture2D(ripples,(p+flow*.66)/43.).rg-.502;
    vec2 grad=(longWave*.44+shortWave*.78+chop*.99)*(1.+weather.y*.42);
    vec3 N=normalize(vec3(grad.x*.54,1.,grad.y*.54));
    vec3 R=reflect(ray,N);
    vec2 dir=normalize(ray.xz+.00001);
    float swell=longWave.y;
    float ridge=dot(grad,dir);
    float grazing=pow(1.-clamp(dot(-ray,N),0.,1.),4.);
    float fresnel=.085+.91*grazing;
    float depth=noise(p*.003)*.65+noise(p*.0103)*.35;
    vec3 body=mix(vec3(.037,.195,.216),vec3(.081,.307,.295),depth);
    body=mix(body,vec3(.016,.053,.094),night);
    vec3 sky=mix(vec3(.589,.752,.866),vec3(.143,.247,.398),night);
    sky=mix(sky,vec3(.993,.633,.422),dusk*.93);
    vec3 water=mix(body,sky,clamp(.12+fresnel*.81,0.,1.));
    water+=vec3(.051,.109,.136)*ridge*(1.-night*.74);
    if(mirrorAmount>.001){
      vec4 q=mirrorProjection*vec4(p.x,0.,p.y,1.);
      vec2 st=q.xy/q.w*.5+.5;
      st+=vec2(dot(grad,vec2(dir.y,-dir.x))*.007,ridge*.042);
      float edge=min(min(st.x,st.y),min(1.-st.x,1.-st.y));
      vec4 obj=textureLod(mirrored,st,.06+abs(ridge)*1.1);
      float k=mirrorAmount*smoothstep(0.,.026,edge)*(.478+.49*grazing);
      water=water*(1.-obj.a*k)+obj.rgb*k*vec3(.65,.81,.88);
    }
    float spec=clamp(dot(R,sunlight),0.,1.);
    float shimmer=smoothstep(.14,.47,ridge);
    float sunpath=pow(max(0.,dot(dir,normalize(sunlight.xz))),55.);
    water+=mix(vec3(1.,.973,.902),vec3(1.,.651,.297),dusk)*
      (pow(spec,460.)*.91+pow(spec,30.)*.23+sunpath*dusk*(.06+.5*shimmer))*(1.-night)*(1.-weather.x);
    vec2 shift=dir*vec2(1.,-1.)/span;
    vec2 shore=textureLod(atlas,uv+shift*(55.+swell*23.),2.3).gb;
    vec2 farBank=textureLod(atlas,uv+shift*(134.+ridge*57.),3.1).gb;
    vec2 reflection=shore*.62+farBank*.38;
    water+=night*(.28+.25*ridge+.75*shimmer)*(vec3(1.,.539,.237)*reflection.y+vec3(.31,.54,.81)*reflection.x);
    if(manhattan>.5 && radius<11600.){
      vec2 quay=(p-tideBounds.xy)/tideBounds.z;
      float bank=texture2D(tide,quay+.5).r*(1.-smoothstep(.476,.5,max(abs(quay.x),abs(quay.y))));
      water+=bank*vec3(.018,.121,.094)*(1.-night);
      water*=1.-smoothstep(.58,.98,bank)*.34;
      float foam=smoothstep(.58,1.12,bank+.28*ridge+.24*chop.y);
      water+=foam*vec3(.34,.426,.462)*(1.-night*.76);
      float trail=0.;
      for(int i=0;i<5;i++){
        vec4 ship=vessels[i];
        trail+=keel(p,ship.xy,ship.z,ship.w,ridge);
      }
      water=mix(water,vec3(.87,.972,1.)*(1.-night*.66),clamp(trail*(.85+ridge),0.,.88));
    }
    return water*(1.-sunShade(vec3(0.,1.,0.))*.31*(1.-night));
  }

  void main(){
    vec2 p=world.xz, uv=coord(p);
    float mask=texture2D(boundary,uv).a;
    if (radius>16000. && mask<.4) discard;
    vec3 data=texture2D(atlas,uv).rgb;
    // Physical water coverage comes from the vector surface pass.
    // Retire the blurred atlas coastline so that it cannot leak onto land.
    if(data.r>.51)data.r=mix(.31,.21,manhattan);

    // Neutral land in the atlas is 72/255. Only mapped parks (102)
    // and woodland (123) should grow grass, including at the flood line.
    float trees=smoothstep(.309,.406,data.r);
    vec2 localUV=(p-avenueBounds.xy)/avenueBounds.z+.5;
    float blend=(1.-smoothstep(.428,.498,max(abs(localUV.x-.5),abs(localUV.y-.5))))
                *(1.-smoothstep(10500.,21500.,radius));
    float street=mix(data.b,texture2D(avenues,localUV).r,blend);
    #ifdef WATER_SURFACE
      vec3 waterColor=river(p,uv);
      // Bridges in the road layer carry a reserved value. Streets on the
      // riverbank must not illuminate the water as if they were crossings.
      float deck=smoothstep(.924,.993,street);
      if(manhattan>.5 && p.x>-1980. && p.x< -510. && p.y>-1860. && p.y< -360.)deck=0.;
      if(nearBounds.z>0.){
        vec2 q=p-vec2(-5510.,10033.);
        if(abs(q.x*.391+q.y*.920)<32. && abs(q.x)<1260.)deck=0.;
        q=p-vec2(580.,-1889.);
        if(abs(q.y*.929-q.x*.37)<35. && abs(q.x)<854.)deck=0.;
        q=p-vec2(2310.,-6573.);
        if(abs(q.y*.869-q.x*.494)<35. && abs(q.x)<790.)deck=0.;
      }
      vec3 roadway=mix(vec3(.365,.424,.46),vec3(.51,.706,.86),night);
      vec3 waterView=air(mix(waterColor,roadway,deck));
      if(manhattan>.5 && radius>16000.){
        // The legal city boundary cuts across the open ocean. Blend deep
        // water into the overview background, keeping the surveyed coast.
        vec3 sea=vec3(20.,35.,49.)/255.;
        vec2 shore=textureLod(atlas,uv,5.).gb;
        float activity=smoothstep(.004,.11,shore.x+shore.y);
        float inside=smoothstep(.54,.99,textureLod(boundary,uv,5.).a);
        vec3 coastal=mix(vec3(.063,.245,.31),vec3(.049,.112,.163),night);
        vec3 bay=mix(coastal,waterView,.45);
        waterView=mix(sea,bay,max(deck,inside*activity));
      }
      gl_FragColor=vec4(waterView,1.);
    #else
    float grain=.5+.32*(noise(p*.029)-.5);
    float patches=noise(p*.009)*.56+noise(p*.028)*.44;
    float cloud=noise(p*.00058)*.65+noise(p*.00155)*.35;
    float cover=smoothstep(.19,.72,patches*.64+grain*.36+(trees-.5)*.52);
    float winter=step(2.5,season);
    vec3 leaf=season<.5?vec3(.44,.644,.26):vec3(.251,.453,.227);
    if (season==2.) leaf=mix(vec3(.52,.29,.16),vec3(.84,.58,.184),smoothstep(.32,.71,patches));
    if(season==2. && manhattan>.5)
      leaf=mix(vec3(.336,.431,.176),vec3(.577,.554,.221),smoothstep(.24,.83,patches));
    if (season==3.) leaf=vec3(.47,.581,.62);
    vec3 lawn=mix(vec3(.604,.673,.353),leaf,.43+.49*cover);
    vec3 city=mix(vec3(.481,.494,.506),vec3(.621,.605,.576),smoothstep(.07,.29,data.r));
    vec3 land=mix(city,lawn,trees);
    land=mix(land,vec3(.861,.77,.55),1.-smoothstep(.011,.039,data.r));
    float roads=smoothstep(.013,.394,street);
    float curb=smoothstep(.018,.23,street)*(1.-smoothstep(.18,.47,street));
    land=mix(land,vec3(.233,.255,.275)+street*.091,roads);
    land+=curb*.116;
    vec2 puv=(p-pavingBounds.xy)/pavingBounds.z+.5;
    vec2 material=texture2D(pavement,puv).rg;
    float detail=(1.-smoothstep(.428,.495,max(abs(puv.x-.5),abs(puv.y-.5))))*
      (1.-smoothstep(8400.,14500.,radius));
    vec2 local=(p-nearBounds.xy)/max(1.,nearBounds.z);
    float dist=max(abs(local.x),abs(local.y));
    float weight=step(1.,nearBounds.z)*(1.-smoothstep(.399,.498,dist));
    vec3 survey=texture2D(nearMap,local+.5).rgb;
    weight*=1.-detail;
    // Keep narrow paths legible without storing a second ground map.
    float localEdge=1.-smoothstep(540.,1720.,radius);
    survey.g=mix(survey.g,smoothstep(.21,.75,survey.g),localEdge);
    float curbEdge=smoothstep(.31,.56,survey.b);
    survey.r=mix(survey.r,mix(max(.655,survey.r),min(survey.r,.39),curbEdge),
      localEdge*.48*smoothstep(.21,.39,survey.b)*(1.-smoothstep(.72,.88,survey.b)));
    material=mix(material,survey.rg,weight);
    detail=max(detail,weight);
    roads=mix(roads,survey.b,weight);
    street=mix(street,survey.b*.74,weight);
    vec3 paving=material.r*mix(vec3(.82,.911,.994),vec3(1.034,.994,.933),smoothstep(.32,.669,material.r));
    vec3 garden=lawn*(material.r*1.47+.082+patches*.205);
    if(manhattan>.5 && radius<2000.){
      vec2 plaza=mat2(.862,-.507,.507,.862)*p;
      vec2 pavementGrid=plaza/2.65;
      vec2 aa=max(vec2(.023),fwidth(pavementGrid)*.42);
      vec2 joint=1.-smoothstep(vec2(0.),aa,abs(fract(pavementGrid)-.5));
      float visible=1.-smoothstep(.09,.35,max(aa.x,aa.y));
      float stone=hash(floor(pavementGrid+.5))-.5;
      float grout=(max(joint.x,joint.y)*.104-.019)*visible;
      float walk=smoothstep(.51,.81,material.r)*(1.-smoothstep(.29,.66,roads));
      paving*=1.+(stone*.064*visible-grout)*walk;
      float edge=smoothstep(.37,.69,material.g)*(1.-smoothstep(.73,.94,material.g));
      float meadow=.023*cos(dot(p,vec2(.414,.233)))+.058*(noise(p*.147)-.5);
      garden*=1.+meadow-.136*edge;
      if(season==2.)garden=mix(garden,vec3(.642,.395,.128),edge*.5);
    }
    land=mix(land,mix(paving,garden,material.g),detail);
    trees=mix(trees,material.g,detail);
    // On the dry hills above the Kura the atlas background is bare
    // ground. Preserve parks, pavement, industry, beaches and roads.
    if(valleySoil>.5){
      vec2 density=textureLod(atlas,uv,3.4).gb;
      float clear=1.-smoothstep(.003,.034,density.x+.36*density.y);
      float neutral=smoothstep(.185,.265,data.r)*(1.-smoothstep(.306,.376,data.r));
      float maskSoil=neutral*clear*(1.-trees)*(1.-smoothstep(.035,.28,street))*(1.-roads);
      float relief=smoothstep(.175,.63,patches*.69+grain*.31);
      vec3 soil=mix(vec3(.635,.547,.409),vec3(.412,.487,.293),relief);
      land=mix(land,soil,maskSoil*.91);
    }
    land=mix(land,vec3(.857,.922,.967),winter*(.89-.46*roads-.27*trees));
    land*=1.-weather.y*(.16+.17*roads);
    // Dense canopies catch sun, with narrower cool shadows towards the
    // understory. Filter the extra frequency on the city-wide shot.
    float canopy=trees*(1.-roads)*(1.-winter);
    float crowns=1.-smoothstep(3.,12.,max(fwidth(p).x,fwidth(p).y));
    float tuft=noise(p*.117)*.67+noise(p*.057)*.33;
    vec3 woodland=mix(vec3(.59,.736,.737),vec3(1.17,1.153,.92),smoothstep(.19,.86,tuft));
    land*=mix(vec3(1.),woodland,canopy*crowns);
    float ao=textureLod(atlas,uv,1.35).g;
    float shade=max(shadow(uv,1.)*.54,sunShade(vec3(0.,1.,0.)));
    float hill=clamp(dot(normalize(slope),sunlight)-sunlight.y,-.33,.29);
    land*=.88+hill*1.4+.17*patches+.08*(grain-.5)+.19*(cloud-.5);
    land*=mix(vec3(1.),vec3(.385,.506,.635),shade);
    land*=1.-min(.42,ao*mix(1.15,.64,detail));
    land*=mix(vec3(1.),vec3(1.06,.886,.811),min(1.,2.*dusk));
    vec3 dark=vec3(.033,.065,.116)+land*vec3(.1,.137,.205);
    dark*=1.-trees*.36;
    dark+=ambientGlow(uv);
    float asphalt=1.-smoothstep(.342,.62,material.r);
    dark+=vec3(1.,.572,.244)*pow(street,1.42)*mix(.55,.76,blend)*mix(1.,.18+.89*asphalt,detail);
    dark+=land*.093;
    dark+=vec3(.313,.48,.73)*data.g*(.19+grain*.24);
    if(manhattan>.5 && radius>16000.){
      dark+=vec3(1.,.56,.228)*(.32*street+.37*data.b)+vec3(.16,.26,.44)*ao;
    }
    vec3 color=mix(land,dark,min(1.,night+dusk*.53));
    vec2 streak=normalize(cameraPosition.xz-world.xz+.001)*vec2(1.,-1.)/span;
    vec3 reflectedLight=ambientGlow(uv-streak*(22.+18.*grain));
    float wet=weather.y*roads*asphalt*(.32+.68*smoothstep(.28,.64,patches));
    color+=wet*mix(vec3(.124,.159,.192),reflectedLight*.89+vec3(.07,.088,.11),night);
    if(radius<16000.) color=mix(color, mix(vec3(.65,.761,.815),vec3(.057,.093,.169),night),
      (1.-textureLod(boundary,uv,4.).a)*mix(.56,.15,manhattan));
    gl_FragColor=vec4(air(color),1.);
    #endif
  }
`;

// Ridge vertices are shared by the two roof slopes. Fold the end of the
// ridge inwards for a hip roof and suppress it on large and tall buildings.
export const roofShape = `
  uniform float manhattan, pitched;
  float roofRise(vec3 size, float seed){
    return (1.-manhattan)*step(1.-pitched,seed)*min(5.,min(size.x,size.z)*.205)*step(size.y,34.)*step(max(size.x,size.z),94.);
  }
`;
export const blockVertex =
  roofShape +
  `
  varying vec3 world, local;
  varying vec4 metrics;
  varying vec2 facade;
  void main(){
    vec3 size=vec3(length(instanceMatrix[0].xyz),length(instanceMatrix[1].xyz),length(instanceMatrix[2].xyz));
    float seed=instanceColor.r;
    vec3 pt=position;
    float rise=roofRise(size,seed);
    if(position.y>.55) {
      pt.y=.5+rise/size.y;
      pt.xz*=1.-rise*1.8/max(size.x,size.z);
    }
    if(size.z>size.x) pt.xz=vec2(-pt.z,pt.x);
    world=(instanceMatrix*vec4(pt,1.)).xyz;
    local=pt*size;
    metrics=vec4(size,seed);
    facade=vec2(uv.x*(uv.y<.0?min(size.x,size.z):max(size.x,size.z)), (pt.y+.5)*size.y);
    gl_Position=projectionMatrix*viewMatrix*vec4(world,1.);
  }
`;

export const blockFragment =
  shared +
  `
  varying vec3 local;
  varying vec4 metrics;
  varying vec2 facade;
  uniform vec3 roofPaint[4], wallPaint[4];
  uniform float pitched;
  uniform sampler2D offices;
  // Integrate a periodic strip across a pixel. Thin mullions and floor bands
  // converge to their mean coverage instead of appearing as dotted lines.
  float integral(float t,float fill){
    return floor(t)*fill+min(fract(t),fill);
  }
  float slats(float t,float fill,float dx){
    float w=max(.008,dx);
    float lo=t-w*.5;
    return mix((integral(lo+w,fill)-integral(lo,fill))/w,fill,smoothstep(.48,1.25,w));
  }
  float rect(vec2 p,vec2 halfSize,vec2 aa){
    vec2 f=1.-smoothstep(halfSize-aa,halfSize+aa,abs(p));
    return f.x*f.y;
  }
  void main(){
    vec3 n=normalize(cross(dFdx(world),dFdy(world)));
    float seed=metrics.w;
    float tone=fract(seed*13.72);
    float height=clamp(.5+local.y/metrics.y,0.,1.);
    float tower=smoothstep(43.,121.,metrics.y);
    // Independent, per-building choices. A curtain wall, a stone tower
    // and a loft each have their own floor spacing and structural rhythm.
    float style=fract(seed*7.319+.107);
    float variation=fract(seed*39.754);
    float glass=step(.91-.52*tower,style)*step(39.,metrics.y);
    float loft=(1.-tower)*step(style,.52);
    float fin=step(.24,style)*step(style,.64)*tower;
    float band=step(.7,style)*step(style,.88);
    float bronze=step(.865,style)*glass;
    float sun=max(0.,dot(n,sunlight));
    float shade=sunShade(n);
    float direct=sun*(1.-shade*.93)*(1.-.78*weather.x);
    float duskLight=min(1.,dusk*1.74)*(1.-weather.x);
    vec3 tint=mix(vec3(1.,.933,.836),vec3(1.,.555,.267),duskLight);
    vec3 view=normalize(cameraPosition-world);
    float spec=pow(max(dot(reflect(-view,n),sunlight),0.),8.);
    vec3 glow=ambientGlow(coord(world.xz));
    vec2 footprint=max(fwidth(local.xz),vec2(.1));
    vec2 pitch=vec2(mix(2.65+1.45*tone,2.1+variation,glass),3.02+.92*variation+.49*loft+.38*tower);
    // Six facade rhythms independent of the six material families.
    float bay=floor(fract(seed*91.81)*6.);
    float finish=floor(fract(seed*53.71)*6.);
    bool paired=bay<1.;
    bool ribbon=bay==1.;
    bool triplet=bay==2.;
    bool ribs=bay==3.;
    bool lintel=bay==4.;
    if(manhattan>.5){
      pitch.x*=paired?.71:triplet?.625:ribs?.79:lintel?1.13:1.;
      if(ribbon)band=max(.73,band);
      if(ribs)fin=max(.84,fin);
      if(bay==5.)pitch.y*=1.13;
    }
    vec2 grid=facade/pitch;
    #ifdef DISTRICT
      // Fit complete bays to each facade, reserving masonry at its ends.
      if(metrics.x>0.){
        pitch.x=metrics.x/max(1.,floor(metrics.x/pitch.x+.5));
        pitch.y=metrics.y/max(1.,floor(metrics.y/pitch.y+.5));
        grid=facade/pitch+vec2(.22,.19);
      }
    #endif
    vec2 fw=fwidth(grid);
    vec4 suite=texture2D(offices,grid/64.+vec2(seed,tone));
    vec3 color;
    if(n.y>.52){
      // Mineral roofs with a parapet, a setback and its short cast shadow.
      vec3 slate=mix(vec3(.271,.303,.324),vec3(.805,.773,.714),tone);
      if(manhattan>.5 && variation>.846)slate=vec3(.689,.711,.704);
      if(manhattan>.5 && style<.128 && metrics.y>70.)slate=vec3(.273,.495,.464);
      #ifdef DISTRICT
        vec2 tile=facade/vec2(4.8+seed*3.,6.9);
      #else
        vec2 tile=world.xz/vec2(6.,9.);
      #endif
      vec2 line=fwidth(tile);
      float seam=slats(tile.x,.958,line.x)*slats(tile.y,.963,line.y);
      slate*=.84+.16*seam;
      if(manhattan<.5){
        // Subtle colour continuity across a neighbourhood, individual roofs
        // within it. Seed and dimensions agree with the ridge vertex shader.
        float slope=step(1.-pitched,seed)*step(metrics.y,34.)*step(max(metrics.x,metrics.z),94.);
        float zone=noise(world.xz/400.);
        vec3 pigment=roofPaint[int(min(3.,floor(variation*4.)))];
        vec3 zinc=mix(vec3(.325,.386,.423),vec3(.658,.658,.612),.73*tone+.27*zone);
        slate=mix(zinc,pigment*(.84+.25*tone),.13+.87*slope);
        slate*=.93+.13*zone;
      }
      #ifdef DISTRICT
        if(metrics.y<14.){
          slate=mix(vec3(.215,.244,.292),vec3(.542,.486,.443),tone);
          if(variation>.853)slate=vec3(.62,.331,.236);
          if(n.y<.996)slate*=.85+.14*slats(world.y*2.8,.8,fwidth(world.y)*2.8);
        }
      #endif
      #ifdef DISTRICT
        float resolvedSheet=1.-smoothstep(.24,.89,max(line.x,line.y));
        float tar=slats(tile.x*4.,.928,line.x*4.);
        float mottling=hash(floor(tile)+seed*17.)-.5;
        slate*=1.+resolvedSheet*(.059*mottling+.127*(tar-.93));
        if(metrics.x<-.5)slate=mix(slate,vec3(.843,.819,.756),.625);
      #endif
      if(season==3.)slate=vec3(.91,.957,1.);
      #ifdef SURVEY
      // Real setbacks and roof structures already exist in the LOD2 mesh.
      float trim=0.,resolved=0.;
      #else
      vec2 halfSize=metrics.xz*.5;
      vec2 aa=footprint*.55;
      float trim=1.-rect(local.xz,halfSize-1.,aa);
      vec2 center=halfSize*vec2((seed-.5)*.71,(tone-.5)*.67);
      vec2 roofUnit=min(halfSize*.396,vec2(12.,8.));
      float resolved=smoothstep(3.,11.,min(metrics.x,metrics.z)/max(footprint.x,footprint.y));
      float raised=rect(local.xz-center,roofUnit,aa);
      float shadow=rect(local.xz-center-vec2(2.,2.6),roofUnit,aa);
      float levelRoof=step(.994,n.y);
      float equipment=levelRoof*step(.26,variation);
      slate+=resolved*(equipment*(.093*raised-.182*shadow*(1.-raised))+.11*trim);
      #ifndef DISTRICT
        // A narrow ridge highlight replaces the equipment on clay roofs.
        float ridge=rect(local.xz,vec2(max(.1,halfSize.x-1.),.49),aa);
        slate+=resolved*(1.-levelRoof)*ridge*.104;
      #endif
      #endif
      vec3 day=slate*(vec3(.472,.524,.609)+direct*.746*tint);
      vec3 dark=vec3(.025,.054,.121)+slate*vec3(.066,.114,.166)+glow*.33+trim*resolved*.064;
      if(season==3.)dark+=vec3(.171,.241,.309);
      color=mix(day,dark,night);
    }else{
      float x=slats(grid.x,mix(.43+.16*variation,.91,glass),fw.x);
      float y=slats(grid.y,mix(.54+.14*tone,.825,glass),fw.y);
      float windowArea=mix(x*y,y,band*.94);
      vec3 stone=mix(vec3(.716,.619,.494),vec3(.981,.951,.86),tone);
      if(manhattan<.5){
        vec3 pigment=wallPaint[int(min(3.,floor(variation*4.)))];
        stone=mix(stone,pigment,.8-.46*tower);
      }
      vec3 brick=mix(vec3(.48,.24,.164),vec3(.808,.561,.405),variation);
      stone=mix(stone,brick,loft*(.35+.65*manhattan));
      if(style<.118 && tower>.45)stone=mix(vec3(.598,.373,.286),vec3(.816,.506,.31),variation);
      if(style>.88)stone=vec3(.308,.303,.285);
      vec3 metal=mix(vec3(.128,.179,.217),vec3(.575,.622,.65),variation);
      metal=mix(metal,vec3(.274,.216,.168),bronze);
      stone=mix(stone,metal,glass*(1.-fin*.7));
      if(manhattan>.5){
        vec3 coat=finish<1.?vec3(.664,.369,.265):
          finish<2.?vec3(.938,.852,.688):
          finish<3.?vec3(.526,.451,.408):
          finish<4.?vec3(.314,.492,.512):
          finish<5.?vec3(.46,.336,.246):vec3(.768,.808,.805);
        stone=mix(stone,coat,.355+.214*glass);
        if(paired || triplet){
          float count=paired?2.:3.;
          windowArea*=.17+.83*slats(grid.x/count,1.-.66/count,fw.x/count);
        }
        if(lintel)windowArea*=.55+.45*slats(grid.y,.587,fw.y);
        if(bay==5.){
          windowArea*=.58+.42*slats(grid.x*2.,.8,fw.x*2.);
          stone+=.089*(1.-slats(grid.y,.86,fw.y));
        }
      }
      float post=1.-slats(grid.x/3.,.818,fw.x/3.);
      float ledge=1.-slats(grid.y/5.,.949,fw.y/5.);
      windowArea*=1.-post*fin*.96;
      windowArea*=1.-ledge*(.84-.55*glass);
      #ifdef DISTRICT
        // Corners, courses and deep lintels on masonry. Filter subpixel
        // details away before they start to alias.
        float outside=min(facade.x,metrics.x-facade.x);
        float masonry=1.-glass;
        float fine=1.-smoothstep(.25,.85,max(fw.x,fw.y));
        float edge=1.-smoothstep(.0,.43+fwidth(facade.x)*.35,outside);
        float floorTrim=1.-slats(grid.y-.035,.914,fw.y);
        float sill=1.-slats(grid.y-.16,.929,fw.y);
        float frame=1.-slats(grid.x*2.,.932,fw.x*2.);
        windowArea*=smoothstep(.55,1.87,metrics.x)*(1.-.96*edge);
        windowArea*=1.-fine*(.45*frame+.16*sill);
        stone*=1.+masonry*fine*(.24*sill-.225*floorTrim+.12*edge);
        float cornice=metrics.y-facade.y;
        float aa=max(.08,fwidth(facade.y));
        float lip=1.-smoothstep(.28,.42+aa,cornice);
        float under=1.-smoothstep(.64,1.08+aa,cornice);
        windowArea*=1.-under;
        stone*=1.+masonry*(.54*lip-.29*under);
        if(metrics.y<14.){
          // Siding, warm brick and painted row houses.
          float timber=step(.64,variation);
          vec3 siding=mix(vec3(.482,.558,.559),vec3(.936,.874,.736),tone);
          stone=mix(mix(brick,stone,.29),siding,timber);
          stone*=1.+.148*(slats(facade.y*3.2,.845,aa*3.2)-.845);
          windowArea*=.88;
        }
      #endif
      vec3 ambient=mix(vec3(.59,.634,.718),vec3(.402,.418,.541),duskLight);
      vec3 diffuse=stone*(ambient+direct*.741*tint);
      diffuse+=post*fin*.082+ledge*.054;
      // The reflected colour depends on the direction of the wall as well
      // as its height. Bronze, smoke and blue-green glazing reflect differently.
      vec3 reflected=reflect(-view,n);
      float face=.5+.5*dot(n,vec3(.87,0.,-.49));
      vec3 sky=mix(vec3(.245,.412,.561),vec3(.594,.745,.847),face);
      vec3 filterColor=mix(vec3(.535,.777,.804),vec3(.925,.983,1.),tone);
      if(variation<.28)filterColor=vec3(.48,.563,.654);
      if(bronze>.5)filterColor=vec3(.946,.692,.529);
      float high=clamp(.11+.75*height+.25*reflected.y,0.,1.);
      vec3 reflection=mix(vec3(.086,.154,.207),sky,high)*filterColor;
      if(manhattan>.5 || glass>.5){
        // Sample the city's actual height mask along the reflected ray.
        // Nearby towers break up broad mirrored walls without a render pass.
        vec2 ray=reflected.xz*vec2(1.,-1.)/span;
        vec2 here=coord(world.xz);
        float closeH=textureLod(atlas,here+ray*71.,.65).g;
        float farH=textureLod(atlas,here+ray*174.,1.35).g;
        float skyline=max(closeH*115.-reflected.y*71.,farH*145.-reflected.y*174.);
        float occlusion=smoothstep(-10.,16.,skyline-world.y);
        reflection=mix(reflection,vec3(.127,.208,.254)+.14*stone,.71*occlusion);
        reflection+=vec3(.092,.131,.142)*glass*(1.-occlusion)*smoothstep(.22,.91,height);
      }
      reflection+=spec*vec3(.29,.21,.129)+direct*.105;
      reflection=mix(reflection,vec3(1.,.653,.419),duskLight*(.1+.73*spec+.15*direct)*height);
      vec3 pane=mix(vec3(.121,.175,.223)+direct*.12,reflection,glass*.82+.145);
      vec3 day=mix(diffuse,pane,.91*windowArea);
      day+=(direct*.42+.096*spec)*vec3(1.,.488,.222)*duskLight;
      day*=.588+.412*smoothstep(-.14,.81,height);
      // Recessed shopfronts and cap courses on masonry buildings.
      float podium=1.-smoothstep(5.,8.,facade.y);
      float cap=smoothstep(1.-min(.09,3./metrics.y),1.,height);
      day=mix(day,day*.53+vec3(.021,.04,.06),podium*(1.-glass*.55));
      day+=cap*(1.-glass)*vec3(.147,.129,.108);
      vec3 cool=vec3(.016,.041,.089)+vec3(.046,.075,.128)*height+glow*.36;
      cool+=glass*reflection*.14;
      // Integrate the shared light map over a pixel, then fade it at distance.
      float light=suite.r*(.37+.39*tower)*(.55+.56*windowArea)+podium*.088;
      float floorBand=slats(grid.y*.25,.86,fw.y*.25);
      float rib=slats(grid.x/3.,.755,fw.x/3.);
      float structure=(rib-.755)*.061+(floorBand-.86)*.074;
      day+=tower*structure+(.061+.069*glass)*(suite.a-.66);
      day*=.946+.079*suite.b;
      cool+=structure*tower*.48;
      vec3 lamp=mix(vec3(1.,.724,.418),vec3(.584,.835,1.),step(.668,fract(seed*8.13)));
      float accent=tower*step(.71,seed)*smoothstep(.946,.992,height);
      vec3 emission=lamp*(light*(.82+.46*seed)+.378*accent);
      float shop=podium*slats(facade.x*.246,.88,fw.x*pitch.x*.246)*smoothstep(.2,1.3,facade.y);
      emission+=shop*mix(vec3(1.,.62,.235),vec3(.65,.919,1.),step(.86,style))*(.31+.62*suite.r);
      color=mix(day,cool,night)+emission*min(1.,night+dusk*.72);
    }
    #ifdef SURVEY
    // Oxidized copper on the pyramidal top of 40 Wall and the Woolworth crown.
    if((metrics.y>270. && abs(seed-.565)<.0001 && height>.891) ||
       (metrics.y>246. && abs(seed-.299)<.0001 && height>.909)){
       color=mix(vec3(.173,.412,.353)*(.75+.72*direct),vec3(.109,.425,.361),night);
    }
    #endif
    gl_FragColor=vec4(air(color),1.);
  }
`;

export const lampVertex = `
  attribute float strength;
  uniform float scale, radius, span;
  uniform sampler2D boundary;
  varying vec2 lamp;
  void main(){
    vec4 p=modelViewMatrix*vec4(position,1.);
    gl_Position=projectionMatrix*p;
    float size=scale/max(1.,-p.z)*(9.+16.*strength);
    gl_PointSize=clamp(size,1.8,15.);
    lamp=vec2(strength, min(1.,size*.31)*(radius<14000.?1.-smoothstep(2.1,3.5,-p.z/radius):1.));
    if(radius>16000.) lamp.y*=textureLod(boundary,.5+position.xz*vec2(1.,-1.)/span,0.).a;
  }
`;

export const lampFragment = `
  varying vec2 lamp;
  uniform float power;
  void main(){
    vec2 delta=gl_PointCoord-.5;
    float r2=dot(delta,delta);
    float shine=exp(-54.*r2)*.625 + exp(-15.*r2)*.093;
    vec3 color=lamp.x>.99 ? vec3(.29,.615,.96) : mix(vec3(1.,.40,.115),vec3(1.,.713,.35),lamp.x);
    gl_FragColor=vec4(color,shine*lamp.y*lamp.x*power);
  }
`;

export const shoreVertex = `
  attribute vec3 feature;
  varying vec3 world, detail;
  void main(){
    world=position;
    detail=feature;
    gl_Position=projectionMatrix*viewMatrix*vec4(position,1.);
  }
`;
export const shoreFragment =
  shared +
  `
  varying vec3 detail;
  void main(){
    vec2 uv=coord(world.xz);
    bool urban=manhattan>.5 && world.x>-5900. && world.x<3400. && world.z>-12000. && world.z<1400.;
    float v=detail.z;
    float stepWidth=fwidth(detail.y);
    float seam=(1.-smoothstep(.013,.125,abs(fract(detail.y/6.)-.5)))*(1.-smoothstep(1.,5.,stepWidth));
    vec3 n=normalize(cross(dFdx(world),dFdy(world)));
    float lit=max(dot(n,sunlight),0.)*(1.-sunShade(n)*.72);
    vec3 base;
    float lights=0.;
    if(detail.x<.5){
      base=mix(vec3(.058,.147,.166),vec3(.39,.371,.324),smoothstep(.21,.69,v));
      base+=vec3(.38,.367,.34)*smoothstep(.81,.98,v);
      base*=1.-seam*.31;
    }else if(detail.x<1.5){
      base=urban?vec3(.587,.562,.523):vec3(.44,.501,.307);
      base*=1.-seam*.149;
      base+=vec3(.158,.161,.162)*(1.-smoothstep(.0,.26,v));
      if(urban)lights=.13+pow(max(0.,cos(detail.y*.185)),12.)*.96;
    }else{
      base=vec3(.536,.476,.402)+.048*noise(world.xz*.083);
    }
    if(season==3. && detail.x>.5)base=mix(base,vec3(.856,.926,.98),.77);
    vec3 day=base*(vec3(.51,.604,.688)+lit*mix(vec3(.72,.695,.61),vec3(.938,.594,.305),dusk));
    vec3 dark=base*vec3(.128,.194,.32)+ambientGlow(uv)*.37+vec3(.954,.641,.305)*lights;
    gl_FragColor=vec4(air(mix(day,dark,night)),1.);
  }
`;

export const furnitureVertex = `
 varying vec3 world,tint;
 #ifdef CANOPY
 varying vec3 crown;
 varying vec2 leafUV;
 varying float species;
 #endif
 void main(){
   world=(instanceMatrix*vec4(position,1.)).xyz;
   tint=instanceColor;
   #ifdef CANOPY
   crown=mat3(instanceMatrix)*position;
   leafUV=uv-vec2(2.,0.);
   species=fract(dot(instanceMatrix[3].xz,vec2(.0637,.0763)));
   #endif
   gl_Position=projectionMatrix*viewMatrix*vec4(world,1.);
 }
`;
export const furnitureFragment =
  shared +
  `
 varying vec3 tint;
 #ifdef CANOPY
 uniform sampler2D crownAtlas;
 varying vec3 crown;
 varying vec2 leafUV;
 varying float species;
 #endif
 void main(){
   vec3 n=normalize(cross(dFdx(world),dFdy(world)));
   float lit=max(dot(n,sunlight),0.);
   vec3 paint=sqrt(tint);
   #ifdef LUMINOUS
   gl_FragColor=vec4(air(paint*(1.1+night*.8)),1.);
   return;
   #endif
   #ifdef MONUMENT
    // Small highlights on stone and steel, and architectural floodlighting.
    float facing=abs(n.x)*.68+.32;
    vec3 litStone=paint*(vec3(.48,.54,.65)+lit*mix(vec3(.74,.68,.55),vec3(1.,.58,.26),dusk));
    vec3 nightStone=paint*vec3(.265,.292,.389)+ambientGlow(coord(world.xz))*.61;
    nightStone+=paint*paint*vec3(.412,.286,.182)*facing*smoothstep(23.,99.,world.y);
    gl_FragColor=vec4(air(mix(litStone,nightStone,min(1.,night+dusk*.46))),1.);
    return;
   #endif
   #ifdef CANOPY
    vec4 leaf=texture2D(crownAtlas,leafUV);
    leaf.rgb/=max(leaf.a,.52);
    bool winter=season>2.5;
    if((winter?max(leaf.g*2.2,leaf.a*smoothstep(.76,.94,leaf.r)*.65):leaf.a)<.39) discard;
    vec3 rounded=normalize(crown+vec3(.001,.21,0.));
    float sky=clamp(.53+.47*rounded.y,.0,1.);
    float twigs=noise(world.xz*1.27+world.y*.857);
    float sparkle=leaf.r*.69+leaf.b*.14+.27+.37*(twigs-.5);
    float depth=sunShade(rounded);
    lit=(.31+.69*max(0.,dot(rounded,sunlight)))*(.51+.49*sky)*(1.-.85*depth);
    paint=mix(paint,vec3(.21,.397,.216),.18);
    if(season<.5)paint=mix(paint,vec3(.69,.825,.309),.23+.23*species);
    if(season==2.)paint=mix(vec3(.647,.211,.097),vec3(.997,.751,.175),smoothstep(.06,.91,species*.8+leaf.b*.2));
    if(winter)paint=mix(vec3(.32,.285,.26),vec3(.921,.952,.983),smoothstep(.39,.92,leaf.r+sky*.23));
    paint*=sparkle*(.695+.495*sky)*(1.-.245*depth);
    paint+=vec3(.109,.118,.012)*lit*lit*(winter?0.:1.);
   #endif
   vec3 day=paint*(vec3(.48,.574,.73)+lit*mix(vec3(.66,.608,.50),vec3(.892,.538,.255),dusk));
   vec3 dark=paint*vec3(.135,.214,.356)+ambientGlow(coord(world.xz))*.53;
   gl_FragColor=vec4(air(mix(day,dark,night)),1.);
 }
`;
