import * as T from '../vendor/three.module.min.js';

// These uniforms are shared between street materials, sky and the city overview.
// x is cloud opacity, y rain, z snow and w additional ground fog.
const conditions = new T.Vector4(0, 0, 0, 0);
export const climate = {
  weather: { value: conditions },
  windTime: { value: 0 },
};
const wet = {
  ...climate,
  reflection: { value: null },
  mirrorProjection: { value: new T.Matrix4() },
  mirrorLevel: { value: -1000 },
};

// In rain only, capture a downsampled mirror from under the local road plane.
// Reuse the capture as drops move. Fade it on slopes away from the focal height.
function reflector() {
  const mirror = new T.PerspectiveCamera();
  let target;
  const draw = (renderer, scene, camera, y, radius) => {
    wet.mirrorLevel.value = -1000;
    wet.reflection.value = null;
    if (!conditions.y || radius > 380 || camera.position.y < y + 1) return;
    target ??= new T.WebGLRenderTarget(1, 1, {
      generateMipmaps: true,
      minFilter: T.LinearMipmapLinearFilter,
    });
    const width = Math.min(renderer.domElement.width * 0.45, 832);
    target.setSize(Math.max(1, Math.floor(width)), Math.max(1, Math.floor(width / camera.aspect)));
    mirror.copy(camera);
    mirror.position.y = y * 2 - camera.position.y;
    const dir = camera.getWorldDirection(new T.Vector3());
    dir.y *= -1;
    mirror.up.set(0, -1, 0);
    mirror.lookAt(dir.add(mirror.position));
    mirror.updateMatrixWorld();
    wet.mirrorProjection.value.multiplyMatrices(mirror.projectionMatrix, mirror.matrixWorldInverse);
    // Clip everything below the road with an oblique near plane.
    const plane = new T.Plane(new T.Vector3(0, 1, 0), -y - 0.12).applyMatrix4(mirror.matrixWorldInverse);
    const clip = new T.Vector4(...plane.normal, plane.constant);
    const m = mirror.projectionMatrix.elements;
    const q = new T.Vector4(Math.sign(clip.x) / m[0], Math.sign(clip.y) / m[5], -1, (1 + m[10]) / m[14]);
    clip.multiplyScalar(2 / clip.dot(q));
    m[2] = clip.x;
    m[6] = clip.y;
    m[10] = clip.z + 1;
    m[14] = clip.w;
    mirror.projectionMatrixInverse.copy(mirror.projectionMatrix).invert();
    renderer.setRenderTarget(target);
    renderer.render(scene, mirror);
    renderer.setRenderTarget(null);
    wet.reflection.value = target.texture;
    wet.mirrorLevel.value = y;
  };
  draw.release = () => {
    target?.dispose();
    target = null;
    wet.reflection.value = null;
  };
  return draw;
}

export function dampSurface(s) {
  Object.assign(s.uniforms, wet);
  s.vertexShader =
    'varying vec3 surface;\n' +
    s.vertexShader.replace(
      '#include <project_vertex>',
      `
    #include <project_vertex>
    vec4 surf=vec4(transformed,1.);
    #ifdef USE_INSTANCING
      surf=instanceMatrix*surf;
    #endif
    surface=(modelMatrix*surf).xyz;`,
    );
  s.fragmentShader =
    `
    varying vec3 surface;
    uniform vec4 weather;
    uniform float windTime,mirrorLevel;
    uniform sampler2D reflection;
    uniform mat4 mirrorProjection;
    float dropHash(vec2 p) {
      vec3 a=fract(p.xyx*vec3(.1031,.103,.0973));
      a+=dot(a,a.yzx+33.33);
      return fract((a.x+a.y)*a.z);
    }
    float wetNoise(vec2 p){
      vec2 f=fract(p), i=floor(p); f=f*f*(3.-2.*f);
      return mix(mix(dropHash(i),dropHash(i+vec2(1,0)),f.x),mix(dropHash(i+vec2(0,1)),dropHash(i+1.),f.x),f.y);
    }
  ` +
    s.fragmentShader.replace(
      '#include <opaque_fragment>',
      `
    if(weather.y>0. && diffuseColor.b<diffuseColor.r*1.85 && diffuseColor.g<diffuseColor.r*1.04){
      vec2 groundPos=surface.xz;
      float uneven=wetNoise(groundPos*.52)*.65+wetNoise(groundPos*1.67)*.35;
      float pools=smoothstep(.475,.766,uneven+.14*(weather.y-.5));
      vec2 cell=groundPos*1.52;
      float drop=dropHash(floor(cell));
      float phase=fract(drop+windTime*(1.45+drop*.55));
      vec2 center=fract(cell)-.36-.28*vec2(drop,fract(drop*7.3));
      float ring=length(center)-phase*.32;
      float ripple=(1.-smoothstep(.0,.044,abs(ring)))*(1.-phase);
      float fresnel=pow(1.-abs(normalize(cameraPosition-surface).y),2.);
      vec3 shine=fogColor*(.125+.4*fresnel);
      float valid=1.-smoothstep(.29,2.6,abs(surface.y-mirrorLevel));
      if(valid>0.){
        vec4 screen=mirrorProjection*vec4(surface.x,mirrorLevel,surface.z,1.);
        vec2 ref=screen.xy/screen.w*.5+.5;
        ref+=vec2(.008,.036)*(uneven-.5)+ripple*center*.041;
        shine=mix(shine,texture2D(reflection,ref,1.5).rgb,valid);
      }
      shine*=1.-smoothstep(.2,.57,max(shine.r,shine.b))*.24;
      outgoingLight*=1.-weather.y*(.51+.21*uneven);
      outgoingLight=mix(outgoingLight,shine,weather.y*(.12+.37*pools+.32*fresnel));
      outgoingLight+=vec3(.14,.185,.225)*pools*ripple*weather.y;
    }
    #include <opaque_fragment>`,
    );
}

// A world-aligned volume wraps around the camera. View-facing quads use real depth,
// so particles disappear behind roofs and buildings, including when looking down.
function precipitation() {
  const geo = new T.InstancedBufferGeometry().copy(new T.PlaneGeometry(1, 1));
  const seeds = new Float32Array(12000 * 4);
  let seed = 516;
  for (let k = 0; k < seeds.length; k++) {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    seeds[k] = seed / 4294967296;
  }
  geo.setAttribute('particle', new T.InstancedBufferAttribute(seeds, 4));
  const mat = new T.ShaderMaterial({
    uniforms: {
      ...climate,
      anchor: { value: new T.Vector3() },
      brightness: { value: 1 },
      density: { value: 1 },
    },
    transparent: true,
    depthWrite: false,
    side: T.DoubleSide,
    forceSinglePass: true,
    vertexShader: `
      attribute vec4 particle;
      uniform vec3 anchor;
      uniform float windTime, density;
      uniform vec4 weather;
      varying vec2 pos;
      varying float fade;
      void main(){
        float k=particle.w;
        float snow=step(.01,weather.z);
        vec3 speed=mix(vec3(4.4,-14.-k*6.,-.75),vec3(.96,-1.55-k,.51),snow);
        float t=windTime;
        vec3 drift=vec3(sin(t*1.5+k*323.),0.,cos(t+k*130.))*.43*snow;
        vec3 p=mod(particle.xyz*76.+speed*t+drift-anchor,76.)-38.+anchor;
        vec4 view=viewMatrix*vec4(p,1.);
        float depth=-view.z;
        float width=max(depth*.0017,.018)*(.7+.72*k);
        vec2 dir=normalize((mat3(viewMatrix)*speed).xy+vec2(.0001));
        vec2 line=dir*(.43+k*.39)*position.y+vec2(-dir.y,dir.x)*width*position.x;
        view.xy+=mix(line,position.xy*(width*2.8+.05*k),snow);
        fade=smoothstep(1.5,6.,depth)*(1.-smoothstep(33.,56.,depth))*(.47+.53*k)*density;
        pos=uv*2.-1.;
        gl_Position=projectionMatrix*view;
      }`,
    fragmentShader: `
      uniform vec4 weather;
      uniform float brightness;
      varying vec2 pos;
      varying float fade;
      void main(){
        float blur=1.-smoothstep(.12,1.,dot(pos,pos));
        float a=weather.z>0.?blur*.98:blur*.46;
        gl_FragColor=vec4(vec3(.84,.924,1.)*brightness,a*fade);
      }`,
  });
  const mesh = new T.Mesh(geo, mat);
  mesh.frustumCulled = false;
  mesh.renderOrder = 20;
  mesh.visible = false;
  return mesh;
}

export function createWeather(scene, onChange) {
  const drops = precipitation();
  scene.add(drops);
  const mirror = reflector();
  const amount = document.querySelector('#amount');
  const buttons = document.querySelectorAll('#conditions button');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  let mode = 'clear',
    last = 0;
  function choose(next) {
    mode = next;
    if (mode === 'clear') climate.windTime.value = 0;
    const w = +amount.value / 100;
    const profiles = {
      clear: [0, 0, 0, 0],
      clouds: [w * 0.54, 0, 0, 0],
      grey: [0.43 + 0.57 * w, 0, 0, 0.12 * w],
      rain: [0.51 + 0.47 * w, w, 0, 0.34 * w],
      fog: [0.33 + 0.31 * w, 0, 0, w],
      snow: [0.46 + 0.36 * w, 0, w, 0.41 * w],
    };
    conditions.fromArray(profiles[mode]);
    for (const b of buttons) b.setAttribute('aria-pressed', b.dataset.mode === mode);
    document.querySelector('#strength').hidden = mode === 'clear';
    document.querySelector('#strength output').textContent = amount.value + '%';
    onChange();
  }
  for (const b of buttons) b.onclick = () => choose(b.dataset.mode);
  amount.oninput = () => choose(mode);
  return {
    release: mirror.release,
    // Transfer precipitation to the live pass with the same camera and depth.
    setLayer(parent) {
      const next = parent || scene;
      if (drops.parent !== next) next.add(drops);
    },
    get mode() {
      return mode;
    },
    get amount() {
      return mode === 'clear' ? 0 : +amount.value;
    },
    light(sun, hemi, fog, night, r) {
      const { x: cloud, y: rain, z: snow, w: mist } = conditions;
      sun.intensity *= 1 - 0.92 * cloud;
      hemi.intensity *= 1 + 0.39 * cloud;
      fog.color.lerp(new T.Color(0xb2c2d2).lerp(new T.Color(0x233451), night), cloud);
      fog.color.multiplyScalar(1 - rain * 0.39 + snow * 0.22);
      fog.density *= (1 + mist * 4.4 + cloud * 0.16) / (1 + mist * Math.min(1.39, r * 0.0025));
    },
    animate(now, radius) {
      if (mode === 'clear' || reduced.matches) return false;
      const particles = (conditions.y || conditions.z) && radius < 1500;
      if (now - last < (particles ? 31 : 125)) return false;
      climate.windTime.value += Math.min(0.16, (now - last) / 1000);
      last = now;
      return true;
    },
    render(renderer, camera, r, y, night, changed) {
      drops.visible = false;
      if (changed) mirror(renderer, scene, camera, y, r);
      const amount = conditions.y + conditions.z;
      if (!amount || r >= 1500) return;
      const u = drops.material.uniforms;
      drops.visible = true;
      drops.geometry.instanceCount = Math.round(12000 * amount);
      camera.getWorldDirection(u.anchor.value).multiplyScalar(20).add(camera.position);
      u.brightness.value = 1 - night * 0.32;
      u.density.value = 1 - T.MathUtils.smoothstep(r, 500, 1500);
    },
  };
}
