// The energy core: a pink sphere of scrambled light, struck by cyan lightning when you speak.
import * as THREE from "three";

const NOISE = /* glsl */ `
  float hash(vec2 p) {
    p = fract(p * vec2(123.34, 456.21));
    p += dot(p, p + 45.32);
    return fract(p.x * p.y);
  }
  float hash3(vec3 p) {
    p = fract(p * 0.3183099 + 0.1);
    p *= 17.0;
    return fract(p.x * p.y * p.z * (p.x + p.y + p.z));
  }
  float noise(vec3 x) {
    vec3 i = floor(x), f = fract(x);
    f = f * f * (3.0 - 2.0 * f);
    return mix(
      mix(mix(hash3(i), hash3(i + vec3(1, 0, 0)), f.x),
          mix(hash3(i + vec3(0, 1, 0)), hash3(i + vec3(1, 1, 0)), f.x), f.y),
      mix(mix(hash3(i + vec3(0, 0, 1)), hash3(i + vec3(1, 0, 1)), f.x),
          mix(hash3(i + vec3(0, 1, 1)), hash3(i + vec3(1, 1, 1)), f.x), f.y), f.z);
  }
  float fbm(vec3 p) {
    float sum = 0.0, size = 0.5;
    for (int i = 0; i < 4; i++) { sum += size * noise(p); p = p * 2.03 + 7.1; size *= 0.5; }
    return sum;
  }
  // Thin bright veins, where the noise crosses its middle value.
  float veins(vec3 p, float sharp) {
    return pow(1.0 - abs(2.0 * noise(p) - 1.0), sharp);
  }
`;

const PLANE = /* glsl */ `
  varying vec2 vPoint;
  void main() {
    vPoint = position.xy;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

const CORE = /* glsl */ `
  uniform float uTime, uSpin, uLevel, uVoice, uListen, uThink;
  varying vec2 vPoint;
  ${NOISE}
  void main() {
    vec2 p = vPoint;
    // Whole rows of the picture slip sideways, like a scrambled signal.
    float row = floor(p.y * 64.0);
    float beat = floor(uTime * 7.0);
    float slip = step(0.80 - 0.18 * uListen, hash(vec2(row, beat)));
    p.x += slip * (hash(vec2(row, beat + 9.0)) - 0.5) * (0.07 + 0.20 * uLevel + 0.10 * uVoice);

    float r = length(p);
    float angle = atan(p.y, p.x);
    float fray = fbm(vec3(cos(angle) * 5.0, sin(angle) * 5.0, uTime * 0.25));
    float chips = noise(vec3(p * 24.0, uTime * 0.5));
    float edge = 0.955 + 0.085 * fray + 0.05 * (chips - 0.5) + 0.02 * uVoice;

    // The glow around it.
    float away = max(r - 0.95, 0.0);
    float glow = 0.62 * exp(-away * 5.2) + 0.20 * exp(-away * 1.9);
    glow *= 0.85 + 0.5 * uVoice + 0.25 * uLevel;
    vec3 color = vec3(1.0, 0.24, 0.57);
    float alpha = clamp(glow, 0.0, 0.8) * smoothstep(2.35, 1.1, r);

    if (r < edge) {
      float z = sqrt(max(0.0, 1.0 - min(r * r, 1.0)));
      vec3 n = vec3(p, z);
      float c = cos(uSpin), s = sin(uSpin);
      vec3 turned = vec3(c * n.x + s * n.z, n.y, -s * n.x + c * n.z);

      vec3 warp = vec3(fbm(turned * 2.2 + uTime * 0.12), fbm(turned * 2.2 + 4.7), fbm(turned * 2.2 - uTime * 0.1));
      float cloud = fbm(turned * 2.4 + warp * 1.7);
      float vein = veins(turned * 5.5 + warp * 2.5, 9.0) + 0.7 * veins(turned * 12.0 + warp * 3.0, 11.0);

      // Horizontal dashes of light.
      float dash = noise(vec3(p.x * 9.0 + uTime * 1.2 * (hash(vec2(row, 3.0)) - 0.5), p.y * 95.0, uTime * 0.4));
      dash = smoothstep(0.74, 0.92, dash);

      // Rings around a bright eye. Thinking winds them up.
      vec2 eye = p - vec2(0.02, -0.02);
      float ring = length(eye * vec2(1.0, 1.12));
      float turn = atan(eye.y, eye.x);
      float swirl = sin(ring * 21.0 - uTime * (0.8 + 5.0 * uThink) + turn * 2.0 + warp.x * 5.0);
      swirl = smoothstep(0.35, 1.0, swirl) * smoothstep(0.95, 0.25, ring);

      vec3 plum = vec3(0.085, 0.012, 0.10), magenta = vec3(0.56, 0.012, 0.19);
      vec3 pink = vec3(0.98, 0.10, 0.37), pale = vec3(1.0, 0.72, 0.85);
      color = mix(plum, magenta, smoothstep(0.30, 0.56, cloud));
      color = mix(color, pink, smoothstep(0.50, 0.74, cloud + 0.16 * swirl));
      color += pink * vein * 0.85;
      color = mix(color, pink, swirl * 0.42);
      color = mix(color, pink, dash);
      color = mix(color, pale, dash * dash * 0.9);

      // The bright heart swells with Zoey's voice.
      float heart = exp(-ring * ring * (9.0 - 4.5 * uVoice)) * (0.72 + 0.55 * uVoice + 0.2 * uListen);
      heart *= 0.65 + 0.7 * noise(vec3(p.x * 6.0, p.y * 42.0, uTime * 1.6));
      // Through pink on the way to white, or the dark plum would turn grey.
      color = mix(color, vec3(1.0, 0.22, 0.50), clamp(heart * 1.7, 0.0, 1.0));
      color = mix(color, vec3(1.0, 0.90, 0.95), smoothstep(0.38, 0.95, heart));
      float pupil = smoothstep(0.030, 0.0, abs(ring - 0.105 - 0.02 * uVoice));
      color = mix(color, magenta, pupil * 0.7);

      // A frayed, brighter rim.
      float rim = smoothstep(0.76, 0.99, r);
      color = mix(color, pink, rim * 0.55 * (0.4 + chips));
      color = mix(color, pale, rim * smoothstep(0.62, 0.8, chips) * 0.9);

      // Your lightning lights the side it strikes.
      float struck = smoothstep(0.55, 0.0, length((p - vec2(-0.86, 0.0)) * vec2(1.0, 0.62)));
      vec3 cyan = vec3(0.12, 0.72, 0.90);
      color = mix(color, cyan * (0.35 + 1.1 * cloud + vein), struck * (0.10 + 0.62 * uListen + 0.5 * uLevel));
      alpha = max(alpha, smoothstep(edge, edge - 0.02, r));
    }

    gl_FragColor = vec4(color, alpha);
    #include <colorspace_fragment>
  }
`;

const LIGHTNING = /* glsl */ `
  uniform float uTime, uLevel, uListen, uStart;
  varying vec2 vPoint;
  ${NOISE}
  // A jagged line that jumps to a new shape many times a second.
  float path(float x, float seed) {
    float t = floor(uTime * 15.0) * 1.7 + seed;
    float y = (noise(vec3(x * 1.7, t * 0.21, seed)) - 0.5) * 1.1;
    y += (noise(vec3(x * 6.0, t, seed)) - 0.5) * 0.42;
    y += (noise(vec3(x * 21.0, t, seed + 3.0)) - 0.5) * 0.13;
    return y;
  }
  void main() {
    vec2 p = vPoint;
    float heart = -0.12;                                  // Where the bolt lands.
    float reach = clamp((heart - p.x) / (heart - uStart), 0.0, 1.0);
    float loose = smoothstep(0.0, 0.45, reach);           // It tightens towards the core.
    float power = 0.16 + 0.55 * uListen + 1.1 * uLevel;
    float swing = loose * (0.10 + 0.24 * uListen + 0.85 * uLevel);

    float main_ = abs(p.y - path(p.x, 1.0) * swing);
    float width = 0.006 + 0.012 * uListen + 0.018 * uLevel;
    float bolt = smoothstep(width, width * 0.25, main_);
    float glow = exp(-main_ * (30.0 - 14.0 * uLevel)) * 0.55;
    float side = 0.0;
    for (int i = 0; i < 3; i++) {
      float seed = 11.0 + float(i) * 7.0;
      float gap = abs(p.y - path(p.x, 1.0) * swing - path(p.x * 1.4, seed) * swing * 1.1);
      float flash = step(0.45, noise(vec3(p.x * 2.2, floor(uTime * 15.0) * 0.9, seed)));
      side += smoothstep(0.0075, 0.001, gap) * flash;
    }
    side *= loose * (0.3 + uListen);

    float ends = smoothstep(heart + 0.04, heart - 0.10, p.x);
    float shape = clamp(bolt + side * 0.7 + glow, 0.0, 1.0) * ends * clamp(power, 0.0, 1.0);
    vec3 color = mix(vec3(0.03, 0.44, 0.60), vec3(0.10, 0.68, 0.82), glow);
    // Inside the pink sphere the bolt burns white.
    float inside = smoothstep(1.02, 0.90, length(p));
    color = mix(color, vec3(0.80, 0.97, 1.0), max(inside * 0.9, bolt * 0.45));
    gl_FragColor = vec4(color, shape);
    #include <colorspace_fragment>
  }
`;

// The broken scaffold that orbits the lower right, built from short jittered strips.
function scaffold() {
  const corners = [], seeds = [];
  let state = 7;
  const random = () => ((state = (state * 16807) % 2147483647) / 2147483647);
  const strip = (a, b, width) => {
    const dx = b[0] - a[0], dy = b[1] - a[1], length = Math.hypot(dx, dy) || 1;
    width *= 1.5;
    const nx = (-dy / length) * width, ny = (dx / length) * width;
    const za = (random() - 0.5) * 0.12, zb = (random() - 0.5) * 0.12, seed = random();
    corners.push(
      a[0] + nx, a[1] + ny, za, a[0] - nx, a[1] - ny, za, b[0] + nx, b[1] + ny, zb,
      b[0] + nx, b[1] + ny, zb, a[0] - nx, a[1] - ny, za, b[0] - nx, b[1] - ny, zb,
    );
    for (let i = 0; i < 6; i++) seeds.push(seed);
  };
  const at = (angle, radius) => [Math.cos(angle) * radius, Math.sin(angle) * radius];
  const wobble = (size) => (random() - 0.5) * size;

  for (let angle = -2.05; angle < 0.62; angle += 0.045) {
    if (random() > 0.16) strip(at(angle, 1.34 + wobble(0.025)), at(angle + 0.04, 1.34 + wobble(0.025)), 0.006);
    if (random() > 0.55) strip(at(angle, 1.27 + wobble(0.03)), at(angle + 0.05, 1.27 + wobble(0.03)), 0.0035);
    if (random() > 0.42 && angle < 0.25) {
      const lean = wobble(0.09), broken = random() > 0.72 ? 0.5 : 1;
      strip(at(angle, 1.34), at(angle + lean, 1.34 - 0.36 * broken), 0.0045 + random() * 0.003);
      if (random() > 0.5) strip(at(angle + lean, 1.02), at(angle + lean + 0.06, 1.05 + random() * 0.2), 0.003);
    }
  }
  for (let angle = 0.7; angle < 1.05; angle += 0.07) {
    strip(at(angle, 1.38 + wobble(0.03)), at(angle + 0.045, 1.38 + wobble(0.03)), 0.005);
  }
  for (const start of [2.35, 3.45, 3.95]) {
    for (let i = 0; i < 4; i++) {
      strip(at(start + i * 0.05, 1.2 + wobble(0.1)), at(start + 0.05 + i * 0.05, 1.2 + wobble(0.1)), 0.004);
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(corners, 3));
  geometry.setAttribute("seed", new THREE.Float32BufferAttribute(seeds, 1));
  return geometry;
}

const SCAFFOLD_VERTEX = /* glsl */ `
  attribute float seed;
  uniform float uTime, uVoice, uLevel;
  varying float vLight;
  void main() {
    float flicker = step(0.10, fract(sin(floor(uTime * 5.0 + seed * 40.0) * 12.9898 + seed * 78.233) * 43758.5453));
    vLight = (0.45 + 0.55 * fract(seed * 13.7)) * mix(0.35, 1.0, flicker);
    vec3 spot = position * (1.0 + 0.05 * uVoice + 0.05 * uLevel * seed);
    gl_Position = projectionMatrix * modelViewMatrix * vec4(spot, 1.0);
  }
`;
const SCAFFOLD_FRAGMENT = /* glsl */ `
  varying float vLight;
  void main() {
    gl_FragColor = vec4(mix(vec3(1.0, 0.32, 0.62), vec3(0.80, 0.03, 0.30), vLight), vLight);
    #include <colorspace_fragment>
  }
`;

export function createCore(canvas) {
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches ? 0.25 : 1;
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.75));
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(30, 1, 0.1, 50);

  const uniforms = {
    uTime: { value: 0 }, uSpin: { value: 0 }, uLevel: { value: 0 }, uVoice: { value: 0 },
    uListen: { value: 0 }, uThink: { value: 0 }, uStart: { value: -4 },
  };
  const layer = (geometry, vertexShader, fragmentShader, order) => {
    const mesh = new THREE.Mesh(geometry, new THREE.ShaderMaterial({
      uniforms, vertexShader, fragmentShader, transparent: true, depthTest: false, depthWrite: false,
      side: THREE.DoubleSide,
    }));
    mesh.renderOrder = order;
    mesh.frustumCulled = false;
    scene.add(mesh);
    return mesh;
  };
  layer(new THREE.PlaneGeometry(4.8, 4.8), PLANE, CORE, 1);
  const frame = layer(scaffold(), SCAFFOLD_VERTEX, SCAFFOLD_FRAGMENT, 2);
  const bolt = layer(new THREE.PlaneGeometry(1, 1), PLANE, LIGHTNING, 3);

  function resize() {
    const width = innerWidth, height = innerHeight;
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    // Keep the core and its scaffold on screen, centred at 38% of the height.
    const tall = Math.max(4.75, 3.1 / camera.aspect);
    camera.position.z = tall / 2 / Math.tan(THREE.MathUtils.degToRad(15));
    camera.setViewOffset(width, height, 0, height * 0.12, width, height);
    const start = (-tall * camera.aspect) / 2 - 0.2;
    uniforms.uStart.value = start;
    bolt.geometry.dispose();
    bolt.geometry = new THREE.PlaneGeometry(-start, 2.6).translate(start / 2, 0, 0);
  }
  addEventListener("resize", resize);
  resize();

  let state = "starting", level = 0, orbit = 0;
  const pointer = new THREE.Vector2();
  addEventListener("pointermove", (e) => pointer.set(e.clientX / innerWidth - 0.5, e.clientY / innerHeight - 0.5));

  const timer = new THREE.Timer();
  timer.connect(document);
  const ease = (uniform, goal, speed, delta) => {
    uniform.value += (goal - uniform.value) * (1 - Math.exp(-speed * delta));
  };

  renderer.setAnimationLoop(() => {
    timer.update();
    const delta = Math.min(timer.getDelta(), 0.05), time = timer.getElapsed();
    const thinking = state === "thinking" || state === "working" || state === "starting";
    // Zoey's voice has no level of its own, so give it a speech-like rhythm.
    const syllables = 0.55 + 0.3 * Math.sin(time * 11) * Math.sin(time * 4.3) + 0.15 * Math.sin(time * 23);
    ease(uniforms.uVoice, state === "speaking" ? syllables : 0.05 + 0.05 * Math.sin(time * 1.3), 12, delta);
    ease(uniforms.uListen, state === "listening" ? 1 : state === "waiting" ? 0.35 : 0, 9, delta);
    ease(uniforms.uThink, thinking ? 1 : 0, 4, delta);
    ease(uniforms.uLevel, level, 18, delta);
    uniforms.uTime.value += delta * calm;
    uniforms.uSpin.value += delta * calm * (0.16 + 0.9 * uniforms.uThink.value + 0.3 * uniforms.uVoice.value);
    orbit += delta * calm * uniforms.uThink.value * 1.1;
    if (!thinking) orbit += (Math.round(orbit / (2 * Math.PI)) * 2 * Math.PI - orbit) * Math.min(1, delta * 1.5);
    frame.rotation.set(pointer.y * 0.25, pointer.x * 0.35, orbit + 0.03 * Math.sin(time * 0.4));
    renderer.render(scene, camera);
  });

  return {
    setState(value) { state = value; if (value !== "listening") level = 0; },
    setLevel(value) { level = value; },
  };
}
