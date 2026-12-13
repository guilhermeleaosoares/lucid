/**
 * Lucid interactive 3D optical sculpture (Three.js WebGL).
 * Motif: faceted royal-cobalt sapphire gemstone cradled by translucent frosted
 * cyan-glass sinusoidal wave laminates on a quiet alabaster studio stage.
 */
import * as THREE from 'three';

const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
const lerp = (a, b, t) => a + (b - a) * t;
const smoothstep = (t) => t * t * (3 - 2 * t);

/** Build a procedural studio lightbox environment so sapphire facets gleam cleanly on a light page. */
function buildStudioEnvironment(renderer) {
  const pmrem = new THREE.PMREMGenerator(renderer);
  const envScene = new THREE.Scene();
  envScene.background = new THREE.Color(0xeef2f7);

  const panels = [
    // Crisp white specular key overhead
    { pos: [0, 9, 2], rot: [Math.PI / 2, 0, 0], size: [12, 8], color: 0xffffff },
    // Electric glacial-cyan rim left-front
    { pos: [-8, 3, 5], rot: [0, Math.PI / 3, 0], size: [5, 9], color: 0x6ce8ff },
    // Deep royal-cobalt facet reflection right
    { pos: [8, 1.5, -3], rot: [0, -Math.PI * 0.6, 0], size: [8, 9], color: 0x0935b8 },
    // Deep sapphire navy contrast planes so crystal facets show jewel-grade dark/light tonal range
    { pos: [-5, -2, -7], rot: [0, 0.45, 0], size: [7, 10], color: 0x041345 },
    { pos: [5, -1, 7], rot: [0, -0.55, 0], size: [5, 9], color: 0x061b5e },
    { pos: [0, -6, 0], rot: [-Math.PI / 2, 0, 0], size: [16, 16], color: 0x0c2d80 },
    // Small sharp specular glint strip for diamond-like fire on facet bevels
    { pos: [3.2, 5.2, 6.2], rot: [0.3, -0.4, 0], size: [2.2, 4.5], color: 0xe6f8ff },
  ];

  for (const p of panels) {
    const geo = new THREE.PlaneGeometry(p.size[0], p.size[1]);
    const mat = new THREE.MeshBasicMaterial({ color: p.color, side: THREE.DoubleSide });
    const mesh = new THREE.Mesh(geo, mat);
    mesh.position.set(...p.pos);
    mesh.rotation.set(...p.rot);
    envScene.add(mesh);
  }

  const envRT = pmrem.fromScene(envScene, 0.035);
  pmrem.dispose();
  return envRT.texture;
}

/** Create a precision-cut elongated octahedral/emerald-inspired sapphire gemstone geometry. */
function createSapphireGeometry() {
  // Custom faceted crystal with crisp crown, pavilion, and girdle planes
  const base = new THREE.OctahedronGeometry(0.92, 1);
  const pos = base.attributes.position;
  for (let i = 0; i < pos.count; i++) {
    let x = pos.getX(i);
    let y = pos.getY(i);
    let z = pos.getZ(i);
    // Elongate vertically into an architectural cushion-cut diamond/sapphire silhouette
    y *= 1.18;
    x *= 0.88;
    z *= 0.72;
    // Slight bevel flattening on the front/back table facets
    if (Math.abs(z) > 0.56) {
      z = Math.sign(z) * (0.56 + (Math.abs(z) - 0.56) * 0.35);
    }
    pos.setXYZ(i, x, y, z);
  }
  base.computeVertexNormals();
  // Convert to non-indexed for razor-sharp planar gem facets
  const faceted = base.toNonIndexed();
  faceted.computeVertexNormals();
  return faceted;
}

/** Create one translucent curved wave-laminate rib mirroring the neural hero sculpture. */
function createWaveRibGeometry(height = 3.55, depth = 0.78, thickness = 0.088, phaseShift = 0) {
  const shape = new THREE.Shape();
  const steps = 42;
  const halfH = height * 0.5;
  const leftPts = [];
  const rightPts = [];

  for (let i = 0; i <= steps; i++) {
    const u = i / steps; // 0 (bottom) -> 1 (top)
    const y = -halfH + u * height;
    // Signature S-curve wave profile cradling the gemstone center
    const wave =
      Math.sin(u * Math.PI * 2.15 + 0.35 + phaseShift) * 0.34 +
      Math.sin(u * Math.PI) * 0.14;
    // Subtle taper at top & bottom heels
    const w = thickness * (0.78 + 0.28 * Math.sin(u * Math.PI));
    leftPts.push([wave - w * 0.5, y]);
    rightPts.push([wave + w * 0.5, y]);
  }

  shape.moveTo(leftPts[0][0], leftPts[0][1]);
  for (let i = 1; i <= steps; i++) shape.lineTo(leftPts[i][0], leftPts[i][1]);
  for (let i = steps; i >= 0; i--) shape.lineTo(rightPts[i][0], rightPts[i][1]);
  shape.closePath();

  const geo = new THREE.ExtrudeGeometry(shape, {
    depth,
    bevelEnabled: true,
    bevelThickness: 0.022,
    bevelSize: 0.018,
    bevelSegments: 3,
    curveSegments: 16,
  });
  geo.translate(0, 0, -depth * 0.5);
  geo.computeVertexNormals();
  return geo;
}

/** Soft studio ground shadow texture rendered onto a floor plane. */
function createSoftShadowTexture() {
  const size = 256;
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');
  const grad = ctx.createRadialGradient(size / 2, size / 2, 12, size / 2, size / 2, size / 2);
  grad.addColorStop(0, 'rgba(18, 42, 92, 0.20)');
  grad.addColorStop(0.45, 'rgba(20, 48, 108, 0.09)');
  grad.addColorStop(1, 'rgba(20, 48, 108, 0)');
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, size, size);
  const tex = new THREE.CanvasTexture(canvas);
  return tex;
}

export function initLucidScene(canvas, { onReady } = {}) {
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  let renderer;
  try {
    renderer = new THREE.WebGLRenderer({
      canvas,
      antialias: true,
      alpha: true,
      powerPreference: 'high-performance',
    });
  } catch {
    return null;
  }

  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(window.innerWidth, window.innerHeight, false);
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.12;
  renderer.outputColorSpace = THREE.SRGBColorSpace;

  const scene = new THREE.Scene();
  const envMap = buildStudioEnvironment(renderer);
  scene.environment = envMap;

  const camera = new THREE.PerspectiveCamera(34, window.innerWidth / window.innerHeight, 0.1, 60);
  camera.position.set(0, 0.15, 8.6);

  // Clean clinical studio lighting with high-contrast sapphire facet sculpting
  const hemiLight = new THREE.HemisphereLight(0xf2f7ff, 0x0d2b78, 0.9);
  scene.add(hemiLight);

  const keyLight = new THREE.DirectionalLight(0xffffff, 2.6);
  keyLight.position.set(5.0, 7.0, 6.0);
  scene.add(keyLight);

  const rimCyan = new THREE.DirectionalLight(0x28dcff, 2.2);
  rimCyan.position.set(-6.0, 2.0, 4.0);
  scene.add(rimCyan);

  const backCobalt = new THREE.DirectionalLight(0x1652f0, 1.8);
  backCobalt.position.set(2.0, -3.0, -5.0);
  scene.add(backCobalt);

  const corePoint = new THREE.PointLight(0x1652f0, 3.6, 9, 1.5);
  corePoint.position.set(0.2, 0.2, 1.6);
  scene.add(corePoint);

  // Root sculpture group (moves & rotates smoothly with scroll + pointer)
  const root = new THREE.Group();
  scene.add(root);

  // --- 1. Faceted Royal-Sapphire Gemstone Core ---
  const gemGroup = new THREE.Group();
  root.add(gemGroup);

  const gemGeo = createSapphireGeometry();
  const sapphireMat = new THREE.MeshPhysicalMaterial({
    color: new THREE.Color(0x093cd6),
    emissive: new THREE.Color(0x04186b),
    emissiveIntensity: 0.45,
    metalness: 0.28,
    roughness: 0.14,
    ior: 1.77,
    reflectivity: 1.0,
    clearcoat: 1.0,
    clearcoatRoughness: 0.06,
    envMapIntensity: 0.85,
    flatShading: true,
  });
  const gemMesh = new THREE.Mesh(gemGeo, sapphireMat);
  gemGroup.add(gemMesh);

  // Inner luminous prism heart for crisp depth through the sapphire
  const innerGeo = new THREE.OctahedronGeometry(0.42, 0);
  innerGeo.scale(0.82, 1.15, 0.62);
  const innerMat = new THREE.MeshPhysicalMaterial({
    color: new THREE.Color(0x1cb8ff),
    emissive: new THREE.Color(0x0f46e6),
    emissiveIntensity: 0.9,
    roughness: 0.12,
    metalness: 0.25,
    flatShading: true,
  });
  const innerGem = new THREE.Mesh(innerGeo, innerMat);
  gemGroup.add(innerGem);

  // Crisp cyan-cobalt facet edge glints
  const edgeGeo = new THREE.EdgesGeometry(gemGeo, 16);
  const edgeMat = new THREE.LineBasicMaterial({
    color: 0x5be2ff,
    transparent: true,
    opacity: 0.52,
  });
  const gemEdges = new THREE.LineSegments(edgeGeo, edgeMat);
  gemEdges.scale.setScalar(1.003);
  gemGroup.add(gemEdges);

  // --- 2. Six Frosted Cyan-Glass Neural Wave Laminates ---
  const ribsGroup = new THREE.Group();
  root.add(ribsGroup);

  const ribSpecs = [
    // Left stack (3 ribs flanking the gemstone, innermost hugs sapphire)
    { side: -1, rank: 0, baseX: -0.78, baseZ: 0.08, tint: 0x2289eb, rough: 0.26, opacity: 0.78, height: 3.45 },
    { side: -1, rank: 1, baseX: -1.03, baseZ: -0.04, tint: 0x55bde8, rough: 0.32, opacity: 0.66, height: 3.28 },
    { side: -1, rank: 2, baseX: -1.27, baseZ: -0.16, tint: 0x8ad5ef, rough: 0.38, opacity: 0.54, height: 3.10 },
    // Right stack (3 mirrored ribs)
    { side: 1, rank: 0, baseX: 0.78, baseZ: 0.08, tint: 0x2289eb, rough: 0.26, opacity: 0.78, height: 3.45 },
    { side: 1, rank: 1, baseX: 1.03, baseZ: -0.04, tint: 0x55bde8, rough: 0.32, opacity: 0.66, height: 3.28 },
    { side: 1, rank: 2, baseX: 1.27, baseZ: -0.16, tint: 0x8ad5ef, rough: 0.38, opacity: 0.54, height: 3.10 },
  ];

  const ribs = ribSpecs.map((spec) => {
    const geo = createWaveRibGeometry(spec.height, 0.72 - spec.rank * 0.07, 0.088, spec.side * 0.14);
    const mat = new THREE.MeshPhysicalMaterial({
      color: new THREE.Color(spec.tint),
      roughness: spec.rough,
      metalness: 0.04,
      transmission: 0.38,
      thickness: 0.45,
      ior: 1.48,
      transparent: true,
      opacity: spec.opacity,
      clearcoat: 0.55,
      clearcoatRoughness: 0.24,
      envMapIntensity: 1.2,
    });
    const mesh = new THREE.Mesh(geo, mat);
    mesh.position.set(spec.baseX, 0, spec.baseZ);
    ribsGroup.add(mesh);
    return { mesh, spec };
  });

  // --- 3. Calibration Ring (appears subtly during Recall Gate & interactive verification) ---
  const gateRingGeo = new THREE.TorusGeometry(1.48, 0.012, 12, 96);
  const gateRingMat = new THREE.MeshBasicMaterial({
    color: 0x1652f0,
    transparent: true,
    opacity: 0.0,
  });
  const gateRing = new THREE.Mesh(gateRingGeo, gateRingMat);
  gateRing.rotation.x = Math.PI * 0.44;
  root.add(gateRing);

  // Fine impulse nodes orbiting the crystal during Wake & Sleep states
  const nodeGeo = new THREE.SphereGeometry(0.036, 14, 14);
  const nodes = [];
  for (let i = 0; i < 6; i++) {
    const nMat = new THREE.MeshBasicMaterial({
      color: i % 2 === 0 ? 0x00b4e6 : 0x1652f0,
      transparent: true,
      opacity: 0.75,
    });
    const m = new THREE.Mesh(nodeGeo, nMat);
    root.add(m);
    nodes.push({ mesh: m, angle: (i / 6) * Math.PI * 2, radius: 1.38 + (i % 2) * 0.24, yAmp: 0.55 + (i % 3) * 0.22 });
  }

  // Soft studio contact shadow beneath sculpture
  const shadowMat = new THREE.MeshBasicMaterial({
    map: createSoftShadowTexture(),
    transparent: true,
    depthWrite: false,
    opacity: 0.85,
  });
  const shadowPlane = new THREE.Mesh(new THREE.PlaneGeometry(4.4, 2.2), shadowMat);
  shadowPlane.rotation.x = -Math.PI / 2;
  shadowPlane.position.set(0, -1.96, 0);
  root.add(shadowPlane);

  // --- Reactive Input & Scroll Choreography State ---
  const state = {
    scrollProgress: 0, // 0..1 across page
    stageMode: 'auto', // 'auto' | 'wake' | 'sleep' | 'gate'
    pointerX: 0,
    pointerY: 0,
    targetPointerX: 0,
    targetPointerY: 0,
    dragRotY: 0,
    dragRotX: 0,
    dragging: false,
    lastClientX: 0,
    lastClientY: 0,
    pulse: 0,
  };

  function isMobile() {
    return window.innerWidth < 960;
  }

  window.addEventListener('pointermove', (e) => {
    const nx = (e.clientX / window.innerWidth) * 2 - 1;
    const ny = (e.clientY / window.innerHeight) * 2 - 1;
    state.targetPointerX = clamp(nx, -1, 1);
    state.targetPointerY = clamp(ny, -1, 1);
    if (state.dragging) {
      const dx = e.clientX - state.lastClientX;
      const dy = e.clientY - state.lastClientY;
      state.dragRotY += dx * 0.0085;
      state.dragRotX = clamp(state.dragRotX + dy * 0.006, -0.65, 0.65);
      state.lastClientX = e.clientX;
      state.lastClientY = e.clientY;
    }
  });

  window.addEventListener('pointerup', () => {
    state.dragging = false;
    document.body.classList.remove('is-dragging-3d');
  });

  // Allow dragging anywhere on open canvas areas without blocking text selection or buttons
  window.addEventListener('pointerdown', (e) => {
    const tag = (e.target && e.target.tagName) || '';
    if (['A', 'BUTTON', 'INPUT', 'CODE', 'PRE'].includes(tag)) return;
    if (e.target && e.target.closest && e.target.closest('a, button, .interactive-panel')) return;
    state.dragging = true;
    state.lastClientX = e.clientX;
    state.lastClientY = e.clientY;
    state.pulse = Math.min(1, state.pulse + 0.55);
    document.body.classList.add('is-dragging-3d');
  });

  function updateRendererSize() {
    const rect = canvas.parentElement ? canvas.parentElement.getBoundingClientRect() : { width: window.innerWidth, height: window.innerHeight };
    const w = Math.max(1, rect.width);
    const h = Math.max(1, rect.height);
    camera.aspect = w / h;
    camera.position.z = isMobile() ? 8.2 : 8.6;
    camera.updateProjectionMatrix();
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(w, h, false);
  }
  updateRendererSize();

  window.addEventListener('resize', updateRendererSize);

  /** Compute target sculptural pose from continuous scroll progress [0..1]. */
  function computeScrollPose(p) {
    const mobile = isMobile();
    // 4 keyframes matching the 4 chapters:
    // 0.00 Hero (What Lucid is)        -> Right side, poised sapphire + nestled glass ribs
    // 0.33 Problem (Why it exists)     -> Right-center, ribs separate to show context fragmentation
    // 0.66 How it works (Wake->Sleep)  -> Left side, ribs orbit & fold around luminous core
    // 1.00 Proof & Install (Worth it)  -> Right side, stabilized crystal with verification halo
    const keyframes = mobile
      ? [
          { t: 0.0,  x: 0.0, y: 0.0,  z: 0.0,   rotY: -0.35, rotX: 0.06, spread: 0.0,  ribTilt: 0.0,   gemScale: 0.92, ring: 0.0,  emissive: 0.42 },
          { t: 0.34, x: 0.0, y: 0.0,  z: -0.4,  rotY: 0.45,  rotX: 0.14, spread: 0.36, ribTilt: 0.16,  gemScale: 0.88, ring: 0.0,  emissive: 0.32 },
          { t: 0.68, x: 0.0, y: 0.0,  z: -0.1,  rotY: 1.25,  rotX: -0.05,spread: -0.06,ribTilt: -0.12, gemScale: 0.96, ring: 0.55, emissive: 0.62 },
          { t: 1.0,  x: 0.0, y: 0.0,  z: 0.0,   rotY: 2.05,  rotX: 0.04, spread: 0.02, ribTilt: 0.0,   gemScale: 0.94, ring: 0.38, emissive: 0.48 },
        ]
      : [
          { t: 0.0,  x: 1.92,  y: 0.02, z: 0.15, rotY: -0.38, rotX: 0.06, spread: 0.0,  ribTilt: 0.0,   gemScale: 1.06, ring: 0.0,  emissive: 0.42 },
          { t: 0.33, x: 2.08,  y: -0.04,z: -0.45,rotY: 0.48,  rotX: 0.15, spread: 0.40, ribTilt: 0.18,  gemScale: 0.98, ring: 0.0,  emissive: 0.30 },
          { t: 0.66, x: -1.86, y: 0.04, z: 0.05, rotY: 1.32,  rotX: -0.06,spread: -0.08,ribTilt: -0.16, gemScale: 1.10, ring: 0.62, emissive: 0.65 },
          { t: 1.0,  x: 1.88,  y: 0.0,  z: 0.1,  rotY: 2.15,  rotX: 0.04, spread: 0.02, ribTilt: 0.0,   gemScale: 1.04, ring: 0.42, emissive: 0.50 },
        ];

    const cp = clamp(p, 0, 1);
    let k0 = keyframes[0];
    let k1 = keyframes[keyframes.length - 1];
    for (let i = 0; i < keyframes.length - 1; i++) {
      if (cp >= keyframes[i].t && cp <= keyframes[i + 1].t) {
        k0 = keyframes[i];
        k1 = keyframes[i + 1];
        break;
      }
    }
    const span = Math.max(1e-5, k1.t - k0.t);
    const u = smoothstep(clamp((cp - k0.t) / span, 0, 1));
    const pose = {};
    for (const key of ['x', 'y', 'z', 'rotY', 'rotX', 'spread', 'ribTilt', 'gemScale', 'ring', 'emissive']) {
      pose[key] = lerp(k0[key], k1[key], u);
    }

    // Override subtle sculpture behavior when user actively explores Wake / Sleep / Recall Gate tabs
    if (state.stageMode === 'wake') {
      pose.spread += 0.22;
      pose.ring = Math.max(pose.ring, 0.25);
    } else if (state.stageMode === 'sleep') {
      pose.spread -= 0.12;
      pose.emissive += 0.28;
      pose.ring = Math.max(pose.ring, 0.45);
    } else if (state.stageMode === 'gate') {
      pose.spread = 0.0;
      pose.ring = 0.85;
      pose.emissive += 0.16;
    }
    return pose;
  }

  // Smoothed runtime values
  const cur = {
    x: 1.88, y: 0, z: 0, rotY: -0.38, rotX: 0.06,
    spread: 0, ribTilt: 0, gemScale: 1.05, ring: 0, emissive: 0.34,
  };

  let startTime = performance.now();
  let rafId = 0;
  let notifiedReady = false;

  function renderFrame(now) {
    rafId = requestAnimationFrame(renderFrame);
    const t = (now - startTime) * 0.001;
    const pose = computeScrollPose(state.scrollProgress);

    const k = reducedMotion ? 0.22 : 0.08;
    for (const prop of Object.keys(cur)) {
      cur[prop] = lerp(cur[prop], pose[prop], k);
    }
    state.pointerX = lerp(state.pointerX, state.targetPointerX, 0.07);
    state.pointerY = lerp(state.pointerY, state.targetPointerY, 0.07);
    if (!state.dragging) {
      state.dragRotY = lerp(state.dragRotY, 0, 0.025);
      state.dragRotX = lerp(state.dragRotX, 0, 0.025);
    }
    state.pulse = Math.max(0, state.pulse - 0.018);

    const idleFloat = reducedMotion ? 0 : Math.sin(t * 0.9) * 0.08;
    const idleSpin = reducedMotion ? 0 : t * (state.stageMode === 'sleep' ? 0.48 : 0.16);

    root.position.set(cur.x, cur.y + idleFloat, cur.z);
    root.scale.setScalar(isMobile() ? 0.86 : 1.0);
    root.rotation.y = cur.rotY + state.pointerX * 0.28 + state.dragRotY;
    root.rotation.x = cur.rotX + state.pointerY * 0.16 + state.dragRotX;

    // Gemstone independent crystalline rotation & optical shimmer
    gemGroup.rotation.y = idleSpin + state.pulse * 0.4;
    gemGroup.rotation.z = reducedMotion ? 0 : Math.sin(t * 0.6) * 0.05;
    gemGroup.scale.setScalar(cur.gemScale + state.pulse * 0.045);
    innerGem.rotation.y = -idleSpin * 1.4;
    sapphireMat.emissiveIntensity = cur.emissive + state.pulse * 0.45;
    corePoint.intensity = 2.8 + cur.emissive * 3.0 + state.pulse * 3.2;

    // Animate the 6 translucent cyan-glass wave ribs
    for (const { mesh, spec } of ribs) {
      const rankFactor = 1 + spec.rank * 0.55;
      const breath = reducedMotion ? 0 : Math.sin(t * 1.15 + spec.rank * 0.7 + spec.side) * 0.028;
      mesh.position.x = spec.baseX + spec.side * cur.spread * rankFactor + spec.side * breath;
      mesh.position.z = spec.baseZ - cur.spread * spec.rank * 0.18;
      mesh.rotation.z = spec.side * (cur.ribTilt * (0.6 + spec.rank * 0.35));
      mesh.rotation.y = spec.side * cur.spread * 0.22;
    }

    // Calibration ring turns emerald during Recall Gate verification, cobalt otherwise
    gateRingMat.opacity = clamp(cur.ring * 0.55 + state.pulse * 0.3, 0, 0.78);
    gateRingMat.color.setHex(state.stageMode === 'gate' ? 0x157a4b : 0x1652f0);
    gateRing.rotation.z = t * 0.35;
    gateRing.scale.setScalar(1.0 + Math.sin(t * 1.6) * 0.025);

    // Subtle orbiting memory/synaptic impulse beads
    const nodeVis = clamp(0.3 + cur.ring * 0.7 + (state.stageMode === 'wake' ? 0.5 : 0), 0.18, 0.9);
    for (let i = 0; i < nodes.length; i++) {
      const n = nodes[i];
      const ang = n.angle + t * (state.stageMode === 'sleep' ? 0.9 : 0.38) * (i % 2 === 0 ? 1 : -1);
      const rad = n.radius + cur.spread * 0.45;
      n.mesh.position.set(
        Math.cos(ang) * rad,
        Math.sin(ang * 1.3 + i) * n.yAmp,
        Math.sin(ang) * rad * 0.55
      );
      n.mesh.material.opacity = nodeVis;
    }

    shadowPlane.position.y = -1.96 - idleFloat * 0.6;
    shadowMat.opacity = clamp(0.82 - cur.spread * 0.25, 0.35, 0.85);

    renderer.render(scene, camera);

    if (!notifiedReady) {
      notifiedReady = true;
      if (onReady) onReady();
    }
  }

  rafId = requestAnimationFrame(renderFrame);

  return {
    setScrollProgress(p) {
      state.scrollProgress = clamp(p, 0, 1);
    },
    setStageMode(mode) {
      state.stageMode = mode;
      state.pulse = 0.75;
    },
    triggerPulse() {
      state.pulse = 0.9;
    },
    dispose() {
      cancelAnimationFrame(rafId);
      renderer.dispose();
    },
  };
}
