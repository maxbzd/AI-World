import * as T from '../vendor/three.module.min.js';

// Keep the static city colour and depth. A stationary camera can see moving
// water and traffic without drawing a million building triangles every frame.
const vertexShader = `
varying vec2 st;
void main(){st=uv;gl_Position=vec4(position.xy,0.,1.);}
`;
const fragmentShader = `
uniform sampler2D colour,depthMap;
uniform mat4 inversePV;
uniform vec2 planes;
uniform float night,dusk,elapsed,radius;
uniform vec4 weather;
varying vec2 st;
float distanceAt(float z){return planes.x*planes.y/(planes.y-z*(planes.y-planes.x));}
void main(){
  float z=texture2D(depthMap,st).r;
  vec3 c=texture2D(colour,st).rgb;
  gl_FragDepth=z;
  if(z<.99998){
    vec4 p=inversePV*vec4(st*2.-1.,z*2.-1.,1.);
    vec3 world=p.xyz/p.w;
    vec2 pixel=1./vec2(textureSize(colour,0));
    float depth=distanceAt(z);
    float ao=0.;
    vec3 bloom=vec3(0.);
    vec2 dir=vec2(1.,0.);
    // Reject distant foreground silhouettes, retaining only contact shade.
    for(int i=0;i<8;i++){
      vec2 q=st+dir*pixel*(2.2+float(i)*.98);
      float delta=depth-distanceAt(texture2D(depthMap,q).r);
      ao+=smoothstep(1.4,5.5,delta)*(1.-smoothstep(12.,42.,delta));
      vec3 tap=texture2D(colour,q).rgb;
      bloom+=max(tap-vec3(.57,.4,.27),vec3(0.));
      dir=mat2(-.737,.676,-.676,-.737)*dir;
    }
    float near=1.-smoothstep(2400.,6500.,depth);
    float fogFade=1.-smoothstep(1.65,3.29,depth/max(925.,radius));
    c*=1.-.048*ao*near*(1.-night*.72);
    c+=bloom*(night*.092+dusk*.048)*fogFade;
    vec2 s=(world.xz-elapsed*vec2(5.,2.))*.0029;
    float clouds=.47*sin(s.x+s.y*.44)+.34*sin(s.y*1.68-s.x*.71)+.19*cos(s.y*3.1+s.x*.57);
    float shade=smoothstep(.16,.85,clouds)*(.086+.15*weather.x)*(1.-night);
    c*=vec3(1.)-shade*fogFade*vec3(1.,.89,.63);
    c+=vec3(.042,.029,.015)*exp(-max(0.,world.y)/78.)*(1.-night)*near;
  }
  gl_FragColor=vec4(c,1.);
}
`;

export function compositor(surface, actors, uniforms) {
  const layer = new T.Scene();
  // The static pass records the water plane before the buildings. Recover it
  // with a depth test so roads, boats and bridges occlude the live reflection.
  const sea = new T.Mesh(
    surface.geometry,
    new T.ShaderMaterial({
      vertexShader: surface.material.vertexShader,
      fragmentShader: surface.material.fragmentShader,
      uniforms,
      defines: { WATER_SURFACE: 1 },
      side: T.DoubleSide,
      depthFunc: T.LessEqualDepth,
      polygonOffset: true,
      polygonOffsetUnits: -2,
      depthWrite: false,
    }),
  );
  sea.renderOrder = -1;
  const u = {
    ...uniforms,
    colour: { value: null },
    depthMap: { value: null },
    inversePV: { value: new T.Matrix4() },
    planes: { value: new T.Vector2() },
  };
  const screen = new T.Mesh(
    new T.PlaneGeometry(2, 2),
    new T.ShaderMaterial({
      uniforms: u,
      vertexShader,
      fragmentShader,
      depthFunc: T.AlwaysDepth,
    }),
  );
  screen.frustumCulled = false;
  screen.renderOrder = -2;
  layer.add(screen, sea, actors.group);
  let target,
    stats = {};
  function release() {
    target?.dispose();
    target = null;
    u.colour.value = u.depthMap.value = null;
  }
  function draw(renderer, scene, camera, refresh, t, r) {
    const { width: w, height: h } = renderer.domElement;
    if (!target || w !== target.width || h !== target.height) {
      release();
      target = new T.WebGLRenderTarget(w, h, {
        depthTexture: new T.DepthTexture(w, h, T.UnsignedIntType),
        samples: w * h < 2700000 ? 2 : 0,
      });
      u.colour.value = target.texture;
      u.depthMap.value = target.depthTexture;
      refresh = true;
    }
    u.elapsed.value = t;
    if (refresh) camera.updateMatrixWorld();
    actors.sync(t, r, camera.position, camera);
    api.near?.sync(t, r, camera.position, camera);
    if (refresh) {
      u.inversePV.value.multiplyMatrices(camera.matrixWorld, camera.projectionMatrixInverse);
      u.planes.value.set(camera.near, camera.far);
      renderer.setRenderTarget(target);
      try {
        renderer.render(scene, camera);
        stats = { staticCalls: renderer.info.render.calls, staticTriangles: renderer.info.render.triangles };
      } finally {
        renderer.setRenderTarget(null);
      }
    }
    renderer.render(layer, camera);
    return { ...stats, ...actors.counts, reused: !refresh, phase: t };
  }
  const api = { draw, release, layer, near: null };
  return api;
}
