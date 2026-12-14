// Each vertex carries four unsigned bytes shared by a complete wall:
// house variation, bay count, storey count, bay width (in 1/32 m).
// All details are evaluated in the existing opaque pass.
export const wallShader = `
varying vec2 bay;
varying vec3 local;
varying vec4 wall;
uniform float dark;
uniform sampler2D offices;
uniform vec3 district;
uniform vec3 skyTint;

float brickRandom(vec2 k){
 vec3 p=fract(k.xyx*vec3(.1031,.103,.0973));
 p+=dot(p,p.yzx+33.33);
 return fract((p.x+p.y)*p.z);
}
float lineAA(float a,float w,float aa){return 1.-smoothstep(w-aa,w+aa,abs(a));}
vec3 streetWall(vec3 lit,vec3 N){
 vec2 fw=max(fwidth(bay),vec2(.0001));
 float px=max(fw.x,fw.y);
 float aa=clamp(px*.53,.002,.124);
 float detail=1.-smoothstep(.042,.235,px);
 float resolve=1.-smoothstep(.18,.59,px);
 float seed=wall.x/255.;
 float family=fract(seed*13.23);
 float height=wall.z;
 float high=step(9.,height);
 float tower=high*step(.86,seed);
 float loft=max(step(.65,family),tower);
 float brick=step(seed,district.x)*(1.-tower);
 float classic=step(family,district.y)*(1.-high)*(1.-loft);
 float wide=step(.80,family)*(1.-tower);
 vec2 cell=fract(bay);
 vec2 q=cell-.5;
 vec2 d=abs(q);
 float corner=min(bay.x,wall.y-bay.x);
 float floorY=floor(bay.y);
 float crown=height-bay.y;
 float reveal=smoothstep(.02,.8,bay.y);
 float cover=.65+.35*reveal;
 vec2 offset=vec2(floor(seed*63.),floor(family*63.));
 // Sample the middle of the suite. Filtering at the boundary between
 // adjoining rooms used to bleach both sets of frames.
 vec4 suite=texture2D(offices,(floor(bay)+.5+offset)/64.);
 if(resolve<.001){
  vec3 smallPane=vec3(.067,.107,.153)*(1.-.91*dark)+vec3(1.,.49,.183)*suite.r*dark;
  return mix(lit,smallPane,mix(.29,.71,tower))*cover;
 }
 float shade=suite.a;
 vec2 opening=mix(vec2(.204+.055*seed,.296),vec2(.345,.303),loft);
 opening=mix(opening,vec2(.46,.426),tower);
 float arch=classic*step(.18,family)*step(.99,floorY);
 float roundTop=max(0.,q.y-.155)*1.5;
 float topCurve=length(vec2(q.x,roundTop))-.015;
 float edge=max(mix(d.x,topCurve,arch)-opening.x,d.y-opening.y);
 float pane=1.-smoothstep(-aa,aa,edge);
 float trim=1.-smoothstep(.033-aa,.033+aa,edge);
 float beam=lineAA(cell.y-.065,.016,aa);
 float ledge=lineAA(crown-.082,.049,aa);
 float plinth=1.-smoothstep(.09,.17,bay.y);
 // Lower courses collect less skylight. Emphasise the upper edges of
 // projecting cornices and the contact shade immediately below them.
 lit*=mix(.77,1.,smoothstep(0.,3.8,bay.y));
 lit*=1.-.255*lineAA(crown-.16,.052,aa+.034)*resolve;
 lit*=1.-.29*plinth;
 vec3 stone=lit*1.21+vec3(.054,.049,.04)*(1.-.88*dark);
 vec3 iron=lit*.19+vec3(.016,.022,.027)*(1.-.85*dark);
 vec3 frame=mix(stone,iron,step(.68,seed)*.86);
 if(detail>.001){
  vec2 p=vec2(bay.x*wall.w/32.,local.y);
  vec2 blocks=p*mix(vec2(1.12,2.24),vec2(3.82,8.95),brick);
  vec2 span=fwidth(blocks);
  float clear=1.-smoothstep(.28,1.18,max(span.x,span.y));
  blocks.x+=.5*mod(floor(blocks.y),2.);
  vec2 m=abs(fract(blocks)-.5);
  float joint=max(smoothstep(.448,.49,m.x),smoothstep(.388,.5,m.y));
  float brickTone=brickRandom(floor(blocks));
  float ashlar=max(brick,max(classic*.45,1.-step(1.,bay.y)));
  lit=mix(lit,lit*(.86+.27*brickTone)+(.22*stone+.016*(1.-dark))*joint,ashlar*detail*clear);
  float quoin=1.-smoothstep(.136-aa,.136+aa,corner-.048*mod(floor(bay.y*6.),2.));
  lit=mix(lit,stone,.66*quoin*classic*detail);
  float topBand=lineAA(cell.y-.94,.013,aa);
  lit=mix(lit,stone,(.34*beam+.51*topBand)*detail*(1.-tower));
  float sill=lineAA(cell.y-.178,.023,aa)*lineAA(q.x,opening.x+.056,aa);
  float lintel=lineAA(cell.y-.835,.026,aa)*lineAA(q.x,opening.x+.065,aa);
  float contact=lineAA(cell.y-.131,.025,aa+.018)*lineAA(q.x,opening.x+.054,aa);
  lit*=1.-.34*detail*contact;
  lit=mix(lit,stone,max(sill,lintel*classic)*detail*(1.-tower));
  lit*=1.-.26*detail*lineAA(edge-.043,.029,aa+.013);
 }
 lit=mix(lit,stone,ledge*resolve*(1.-tower));
 lit=mix(lit,frame,trim*resolve);
 vec3 eye=normalize(cameraPosition-local);
 vec3 ray=reflect(-eye,N);
 float facing=clamp(dot(eye,N),.05,1.);
 float sky=smoothstep(-.35,.48,ray.y+bay.y*.048-.11+.19*ray.x);
 float angle=1.-facing;
 vec3 skyColor=mix(vec3(.037,.068,.093),vec3(.29,.49,.70),sky);
 skyColor=mix(skyColor,skyTint,.31*sky);
 vec3 glass=skyColor*(.41+.68*shade+.27*angle)*(1.-.9*dark);
 vec3 lamp=mix(vec3(1.68,.724,.235),vec3(.68,.874,1.14),step(.839,shade));
 float awake=dark*suite.r;
 glass=mix(glass,lamp,awake);
 if(detail>.001){
  // A second plane behind the reveal moves with the camera. Its jamb,
  // curtains, dropped blinds and pools of lamplight share one room seed.
  vec2 slope=vec2(dot(eye,vec3(N.z,0.,-N.x)),eye.y)/max(.29,facing);
  vec2 room=q/opening-slope*.39;
  float sideWall=smoothstep(.67,1.15,abs(room.x));
  float ceiling=smoothstep(.64,.95,room.y);
  float curtains=step(.57,shade)*smoothstep(.5+shade*.29,.96,abs(room.x));
  float blinds=step(.71,shade)*smoothstep(.005,.05,q.y-.31+(shade-.71)*1.76);
  float curtainFold=.74+.26*cos(32.*room.x);
  float blindsShade=.86+.14*sin(q.y*121.)*(1.-smoothstep(.015,.047,fw.y));
  vec3 interior=mix(vec3(.013,.023,.032),vec3(.14,.092,.068),shade*.71);
  interior*=1.-.54*sideWall-.21*ceiling;
  vec2 lightPos=room-vec2((shade-.64)*2.,.31);
  interior+=lamp*awake*(.32+.92/(1.+dot(lightPos,lightPos)*5.));
  interior=mix(interior,vec3(.35,.294,.205)*(.36+awake)*curtainFold,curtains*.74);
  interior=mix(interior,vec3(.29,.26,.221)*(.63+awake)*blindsShade,blinds*.95);
  float refl=clamp(.26+angle*.65+tower*.25,.20,.92);
  vec3 reflected=skyColor*(1.-dark*.92)*(.75+.39*shade);
  vec2 skyline=vec2(bay.x*.35+ray.x*3.5,ray.y*3.7+bay.y*.18);
  float across=1.-smoothstep(.15,.21,skyline.y-brickRandom(vec2(floor(skyline.x),seed))*.92);
  reflected*=1.-across*.42;
  glass=mix(glass,mix(interior,reflected,refl),detail*.9);
  float recess=1.-smoothstep(.006,.078+aa,-edge);
  float head=smoothstep(.16,.28,q.y);
  glass*=1.-detail*(.48*recess+.24*head);
  float barX=mix(d.x,abs(d.x-opening.x*.37),max(wide,loft));
  float barY=abs(q.y-mix(.112,.025,step(.63,seed)));
  float grid=max(lineAA(barX,.009,aa),lineAA(barY,.01,aa));
  float smallPane=step(.77,seed)*max(lineAA(d.y-.175,.006,aa),lineAA(d.x-.115,.006,aa));
  vec3 sash=mix(iron,stone*.83,step(seed,district.z));
  glass=mix(glass,sash,detail*max(grid,smallPane*.76)*.91);
 }
 float distant=mix(.29,.71,tower);
 return mix(lit,glass,mix(distant,pane,resolve))*cover;
}
`;
