/**
 * Lucid optical studio 3D WebGL scene (Three.js r170).
 * Studio photography lighting & sculptural geometry faithful to lucid_hero_neural_light.jpg:
 * - Photographic alabaster studio cyclorama backdrop for clean optical refraction
 * - True multi-tier lapidary cushion-cut royal sapphire (zero violet shift, razor-sharp planar facets)
 * - 9 softly beveled, satin-frosted sea-glass wave laminates cradling the sapphire
 * - Grounded directional studio shadow + luminous blue caustic floor pool
 * - Reactive 3D elements: cursor-tracked directional glint, hover aperture breathing,
 *   360° drag with inertia, click consolidation ripple wave, 14 cursor-repelling frosted memory prisms,
 *   animated action-potential neural wave + optical consolidation plates (Sleep), and dual Recall Gate rings.
 */
import * as THREE from 'three';

const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
const lerp = (a, b, t) => a + (b - a) * t;
const smoothstep = (t) => t * t * (3 - 2 * t);

/** Photographic alabaster studio cyclorama backdrop (used as scene.background for authentic glass transmission). */
function buildStudioBackdropTexture() {
  const w = 1024;
  const h = 1024;
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d');

  const base = ctx.createLinearGradient(0, 0, w, h);
  base.addColorStop(0.0, '#f7f9fb');
  base.addColorStop(0.50, '#f3f6f9');
  base.addColorStop(0.84, '#e9eff6');
  base.addColorStop(1.0, '#e2e9f2');
  ctx.fillStyle = base;
  ctx.fillRect(0, 0, w, h);

  const glow = ctx.createRadialGradient(w * 0.5, h * 0.46, 30, w * 0.5, h * 0.46, w * 0.44);
  glow.addColorStop(0.0, 'rgba(220, 242, 253, 0.30)');
  glow.addColorStop(0.55, 'rgba(234, 243, 251, 0.10)');
  glow.addColorStop(1.0, 'rgba(244, 246, 248, 0.0)');
  ctx.fillStyle = glow;
  ctx.fillRect(0, 0, w, h);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

/**
 * Procedural 1024x512 studio photography HDRI softbox environment.
 * Tuned specifically for cool pure royal-sapphire & cyan refraction (no warm/magenta tint)
 * with strong dark-navy optical flags adjacent to crisp white/ice-cyan strips for true lapidary facet contrast.
 */
function buildPhotographicStudioEnv(renderer) {
  const w = 1024;
  const h = 512;
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d');

  const bg = ctx.createLinearGradient(0, 0, 0, h);
  bg.addColorStop(0.0, '#edf5fc');   // Slightly cool zenith avoids chalky white washout on top facets
  bg.addColorStop(0.20, '#d8e9f8');
  bg.addColorStop(0.38, '#7ab8ee');
  bg.addColorStop(0.50, '#04277c');  // Pure deep royal-cobalt horizon absorption band
  bg.addColorStop(0.68, '#02154a');  // Deep midnight sapphire
  bg.addColorStop(0.84, '#499ce0');
  bg.addColorStop(1.0, '#d5e4f2');
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, w, h);

  const drawSoftbox = (cx, cy, rx, ry, inner, outer) => {
    ctx.save();
    ctx.translate(cx, cy);
    ctx.scale(1, ry / rx);
    const g = ctx.createRadialGradient(0, 0, rx * 0.14, 0, 0, rx);
    g.addColorStop(0, inner);
    g.addColorStop(0.52, inner);
    g.addColorStop(1, outer);
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(0, 0, rx, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  };

  drawSoftbox(w * 0.50, h * 0.12, 260, 68, 'rgba(245,252,255,0.98)', 'rgba(245,252,255,0)');
  drawSoftbox(w * 0.18, h * 0.34, 130, 108, 'rgba(102,226,255,0.96)', 'rgba(102,226,255,0)');
  drawSoftbox(w * 0.78, h * 0.30, 124, 92, 'rgba(240,250,255,0.96)', 'rgba(240,250,255,0)');
  drawSoftbox(w * 0.85, h * 0.56, 125, 92, 'rgba(14,132,255,0.94)', 'rgba(14,132,255,0)');
  drawSoftbox(w * 0.30, h * 0.62, 115, 82, 'rgba(56,216,255,0.90)', 'rgba(56,216,255,0)');

  // Sharp vertical reflector strips & dark optical flags (produces clean planar gem flash)
  const strips = [
    { x: 90,  y: 55,  sw: 26, sh: 270, color: 'rgba(245,252,255,0.98)' },
    { x: 132, y: 80,  sw: 52, sh: 305, color: 'rgba(1,12,48,0.98)' },
    { x: 344, y: 98,  sw: 62, sh: 278, color: 'rgba(1,16,66,0.96)' },
    { x: 422, y: 68,  sw: 22, sh: 252, color: 'rgba(162,242,255,1.0)' },
    { x: 472, y: 120, sw: 96, sh: 220, color: 'rgba(2,38,162,0.92)' },
    { x: 604, y: 94,  sw: 66, sh: 280, color: 'rgba(1,12,48,0.97)' },
    { x: 688, y: 58,  sw: 26, sh: 260, color: 'rgba(240,250,255,0.98)' },
    { x: 868, y: 102, sw: 36, sh: 242, color: 'rgba(36,212,255,0.96)' },
  ];
  for (const s of strips) {
    ctx.fillStyle = s.color;
    ctx.fillRect(s.x, s.y, s.sw, s.sh);
  }

  const equirect = new THREE.CanvasTexture(canvas);
  equirect.mapping = THREE.EquirectangularReflectionMapping;
  equirect.colorSpace = THREE.SRGBColorSpace;
  equirect.needsUpdate = true;

  const pmrem = new THREE.PMREMGenerator(renderer);
  pmrem.compileEquirectangularShader();
  const envRT = pmrem.fromEquirectangular(equirect);
  equirect.dispose();
  pmrem.dispose();
  return envRT.texture;
}

/**
 * Multi-tier lapidary cushion-lozenge royal sapphire geometry (100% planar split-vertex facets).
 * Proportions match the bold jewel-cut royal sapphire cradled inside lucid_hero_neural_light.jpg.
 */
function createLapidarySapphireGeometry(scale = 1.0) {
  const N = 8;
  const rings = [
    { z: -0.94, rx: 0.0,  ry: 0.0,  rot: 0 },
    { z: -0.70, rx: 0.34, ry: 0.41, rot: Math.PI / 8 },
    { z: -0.42, rx: 0.72, ry: 0.85, rot: 0 },
    { z: -0.10, rx: 1.02, ry: 1.20, rot: Math.PI / 8 }, // Back girdle
    { z:  0.08, rx: 1.02, ry: 1.20, rot: Math.PI / 8 }, // Front girdle
    { z:  0.29, rx: 0.85, ry: 1.00, rot: 0 },           // Crown star tier
    { z:  0.46, rx: 0.64, ry: 0.76, rot: Math.PI / 8 }, // Upper crown bezel tier
    { z:  0.57, rx: 0.42, ry: 0.50, rot: Math.PI / 8 }, // Table rim
    { z:  0.57, rx: 0.0,  ry: 0.0,  rot: 0 },           // Flat table center
  ];

  function ringPoint(ring, idx) {
    if (ring.rx === 0 && ring.ry === 0) return [0, 0, ring.z * scale];
    const a = (idx / N) * Math.PI * 2 + ring.rot;
    const ca = Math.cos(a);
    const sa = Math.sin(a);
    const p = 2.35; // Refined cushion-lozenge jewel silhouette
    const denom = Math.pow(Math.pow(Math.abs(ca), p) + Math.pow(Math.abs(sa), p), 1 / p);
    return [
      (ca / denom) * ring.rx * scale,
      (sa / denom) * ring.ry * scale,
      ring.z * scale,
    ];
  }

  const positions = [];
  const pushTri = (a, b, c) => {
    positions.push(a[0], a[1], a[2], b[0], b[1], b[2], c[0], c[1], c[2]);
  };

  for (let r = 0; r < rings.length - 1; r++) {
    const r0 = rings[r];
    const r1 = rings[r + 1];
    const p0Zero = r0.rx === 0 && r0.ry === 0;
    const p1Zero = r1.rx === 0 && r1.ry === 0;
    for (let i = 0; i < N; i++) {
      const next = (i + 1) % N;
      if (p0Zero) {
        pushTri(ringPoint(r0, 0), ringPoint(r1, next), ringPoint(r1, i));
      } else if (p1Zero) {
        pushTri(ringPoint(r0, i), ringPoint(r0, next), ringPoint(r1, 0));
      } else {
        const a0 = ringPoint(r0, i);
        const b0 = ringPoint(r0, next);
        const a1 = ringPoint(r1, i);
        const b1 = ringPoint(r1, next);
        pushTri(a0, b0, b1);
        pushTri(a0, b1, a1);
      }
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geo.computeVertexNormals();
  return geo;
}

/**
 * Sculpted frosted cyan-glass wave laminate matching lucid_hero_neural_light.jpg.
 * Smooth 112-step double-S architectural contour with lushly rounded frosted optical bevels.
 */
function createSculptedGlassFinGeometry({ side = -1, height = 3.72, depth = 0.90, thickness = 0.070, bow = 0.52, rank = 0 }) {
  const steps = 112;
  const halfH = height * 0.5;
  const leftPts = [];
  const rightPts = [];

  for (let i = 0; i <= steps; i++) {
    const u = i / steps;
    const y = -halfH + u * height;

    // Graceful double-S wave sweep
    const sharedS =
      Math.sin(u * Math.PI * 2.05 - 0.32) * 0.23 -
      Math.sin(u * Math.PI) * 0.12;

    // Smooth vesica cradle hugging the upper-mid sapphire cavity (u ≈ 0.60)
    const dGem = (u - 0.60) / 0.24;
    const gemCradle = Math.exp(-dGem * dGem) * bow * side;

    // Grounded architectural base flare
    const dFoot = (u - 0.12) / 0.19;
    const footSplay = Math.exp(-dFoot * dFoot) * 0.18 * side;

    const spineX = sharedS + gemCradle + footSplay;
    const w = thickness * (0.88 + 0.20 * Math.exp(-dGem * dGem));

    leftPts.push([spineX - w * 0.5, y]);
    rightPts.push([spineX + w * 0.5, y]);
  }

  const shape = new THREE.Shape();
  shape.moveTo(leftPts[0][0], leftPts[0][1]);
  for (let i = 1; i <= steps; i++) shape.lineTo(leftPts[i][0], leftPts[i][1]);
  shape.lineTo(rightPts[steps][0], rightPts[steps][1]);
  for (let i = steps - 1; i >= 0; i--) shape.lineTo(rightPts[i][0], rightPts[i][1]);
  shape.closePath();

  const geo = new THREE.ExtrudeGeometry(shape, {
    depth,
    bevelEnabled: true,
    bevelThickness: 0.034,
    bevelSize: 0.026,
    bevelSegments: 10,
    curveSegments: 28,
  });
  geo.translate(0, 0, -depth * 0.5);

  // Silky satin ice-white crown fading to sea-glass aqua near the lower curves & inner sapphire cavity
  const pos = geo.attributes.position;
  const colors = new Float32Array(pos.count * 3);
  const cTop = new THREE.Color(rank === 0 ? 0xa4daf6 : rank <= 2 ? 0xc8e7f8 : 0xe4f3fb);
  const cMid = new THREE.Color(rank === 0 ? 0x1688ee : rank === 1 ? 0x4bc0f2 : rank === 2 ? 0x7fd8f6 : 0xb2e6fa);
  const cBot = new THREE.Color(rank === 0 ? 0x26b6ea : rank <= 2 ? 0x54cce9 : 0x8cdcf4);
  const tmp = new THREE.Color();

  for (let i = 0; i < pos.count; i++) {
    const py = pos.getY(i);
    const v = clamp((py + halfH) / height, 0, 1);
    if (v < 0.58) {
      tmp.copy(cBot).lerp(cMid, smoothstep(v / 0.58));
    } else {
      tmp.copy(cMid).lerp(cTop, smoothstep((v - 0.58) / 0.42));
    }
    colors[i * 3] = tmp.r;
    colors[i * 3 + 1] = tmp.g;
    colors[i * 3 + 2] = tmp.b;
  }
  geo.setAttribute('color', new THREE.BufferAttribute(colors, 3));
  geo.computeVertexNormals();
  return geo;
}

/** Studio floor contact occlusion shadow + soft blue-cyan caustic pool. */
function createCausticShadowTexture() {
  const size = 512;
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');

  const occ = ctx.createRadialGradient(size * 0.54, size * 0.52, 22, size * 0.54, size * 0.52, size * 0.46);
  occ.addColorStop(0.0, 'rgba(18, 42, 86, 0.20)');
  occ.addColorStop(0.36, 'rgba(24, 54, 104, 0.10)');
  occ.addColorStop(0.72, 'rgba(30, 68, 122, 0.03)');
  occ.addColorStop(1.0, 'rgba(30, 68, 122, 0.0)');
  ctx.fillStyle = occ;
  ctx.fillRect(0, 0, size, size);

  ctx.globalCompositeOperation = 'lighter';
  const caustic = ctx.createRadialGradient(size * 0.48, size * 0.50, 8, size * 0.48, size * 0.50, size * 0.28);
  caustic.addColorStop(0.0, 'rgba(28, 168, 255, 0.28)');
  caustic.addColorStop(0.45, 'rgba(0, 202, 240, 0.14)');
  caustic.addColorStop(1.0, 'rgba(0, 202, 240, 0.0)');
  ctx.fillStyle = caustic;
  ctx.fillRect(0, 0, size, size);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

/** Beveled frosted-glass memory shard prism (reactive floating context elements). */
function createMemoryPrismGeometry() {
  const shape = new THREE.Shape();
  const w = 0.27;
  const h = 0.16;
  const r = 0.038;
  shape.moveTo(-w / 2 + r, -h / 2);
  shape.lineTo(w / 2 - r, -h / 2);
  shape.quadraticCurveTo(w / 2, -h / 2, w / 2, -h / 2 + r);
  shape.lineTo(w / 2, h / 2 - r);
  shape.quadraticCurveTo(w / 2, h / 2, w / 2 - r, h / 2);
  shape.lineTo(-w / 2 + r, h / 2);
  shape.quadraticCurveTo(-w / 2, h / 2, -w / 2, h / 2 - r);
  shape.lineTo(-w / 2, -h / 2 + r);
  shape.quadraticCurveTo(-w / 2, -h / 2, -w / 2 + r, -h / 2);

  const geo = new THREE.ExtrudeGeometry(shape, {
    depth: 0.072,
    bevelEnabled: true,
    bevelThickness: 0.018,
    bevelSize: 0.016,
    bevelSegments: 5,
  });
  geo.translate(0, 0, -0.036);
  geo.computeVertexNormals();
  return geo;
}

export function initLucidScene(canvas, { onReady, onInteract } = {}) {
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  let renderer;
  try {
    renderer = new THREE.WebGLRenderer({
      canvas,
      antialias: true,
      alpha: false,
      powerPreference: 'high-performance',
    });
  } catch {
    return null;
  }

  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.08;
  renderer.outputColorSpace = THREE.SRGBColorSpace;

  const scene = new THREE.Scene();
  scene.background = buildStudioBackdropTexture();
  scene.environment = buildPhotographicStudioEnv(renderer);

  const camera = new THREE.PerspectiveCamera(29, window.innerWidth / window.innerHeight, 0.1, 80);
  camera.position.set(0, 0.10, 9.8);

  // Studio optical lighting rig (cool pure cobalt & cyan wavelengths — prevents ACES violet shift!)
  const hemi = new THREE.HemisphereLight(0xf6fbff, 0x0b42a8, 0.88);
  scene.add(hemi);

  const keyLight = new THREE.DirectionalLight(0xf8fcff, 2.35);
  keyLight.position.set(-4.8, 7.6, 6.4);
  scene.add(keyLight);

  const cyanRim = new THREE.DirectionalLight(0x40e6ff, 2.25);
  cyanRim.position.set(6.4, 2.0, 4.8);
  scene.add(cyanRim);

  const deepSapphireBack = new THREE.DirectionalLight(0x0066eb, 2.1);
  deepSapphireBack.position.set(1.5, -3.5, -5.5);
  scene.add(deepSapphireBack);

  // Cursor-tracked directional specular glint light (broad & crisp across planar facets, never a round hot blob)
  const cursorDirLight = new THREE.DirectionalLight(0x8cecff, 1.55);
  cursorDirLight.position.set(3.2, 2.4, 5.5);
  scene.add(cursorDirLight);

  // Cool blue-cyan internal core radiance spilling onto inner frosted glass laminates (green channel avoids purple!)
  const coreGlow = new THREE.PointLight(0x0088ff, 4.2, 6.2, 1.6);
  coreGlow.position.set(0, 0.36, 0.45);
  scene.add(coreGlow);

  const root = new THREE.Group();
  scene.add(root);

  // =========================================================================
  // 1. HIGH-RES DUAL-LAYER LAPIDARY ROYAL SAPPHIRE (pure royal cobalt + cyan fire)
  // =========================================================================
  const gemGroup = new THREE.Group();
  gemGroup.position.set(0.02, 0.38, 0.06);
  gemGroup.rotation.z = 0.24; // Subtle sculptural diamond-lozenge tilt matching hero still
  root.add(gemGroup);

  // Opaque deep-cobalt crystal heart (refracted physically through outer sapphire shell)
  const innerSapphireGeo = createLapidarySapphireGeometry(0.75);
  const innerSapphireMat = new THREE.MeshPhysicalMaterial({
    color: new THREE.Color(0x0036b8),
    emissive: new THREE.Color(0x001f73),
    emissiveIntensity: 0.42,
    metalness: 0.46,
    roughness: 0.075,
    clearcoat: 1.0,
    clearcoatRoughness: 0.03,
    envMapIntensity: 2.2,
    flatShading: true,
  });
  const innerSapphire = new THREE.Mesh(innerSapphireGeo, innerSapphireMat);
  gemGroup.add(innerSapphire);

  // Outer crystal-clear refractive sapphire shell (IOR 1.77 + dispersion + razor planar facets)
  const outerSapphireGeo = createLapidarySapphireGeometry(0.91);
  const outerSapphireMat = new THREE.MeshPhysicalMaterial({
    color: new THREE.Color(0x005df2),
    emissive: new THREE.Color(0x00195c),
    emissiveIntensity: 0.14,
    metalness: 0.04,
    roughness: 0.022,
    ior: 1.77,
    reflectivity: 1.0,
    transmission: 0.78,
    thickness: 2.7,
    attenuationColor: new THREE.Color(0x002d9e),
    attenuationDistance: 0.72,
    clearcoat: 1.0,
    clearcoatRoughness: 0.022,
    specularIntensity: 1.0,
    specularColor: new THREE.Color(0xc2f5ff),
    envMapIntensity: 2.45,
    flatShading: true,
  });
  if ('dispersion' in outerSapphireMat) {
    outerSapphireMat.dispersion = 0.14;
  }
  const outerSapphire = new THREE.Mesh(outerSapphireGeo, outerSapphireMat);
  gemGroup.add(outerSapphire);

  // =========================================================================
  // 2. NINE SCULPTED FROSTED CYAN-GLASS WAVE LAMINATES
  // =========================================================================
  const finsGroup = new THREE.Group();
  root.add(finsGroup);

  const finSpecs = [
    // Left stack (5 tightly laminated frosted sea-glass ribbons)
    { side: -1, rank: 0, baseX: -0.44, baseZ:  0.16, bow: 0.46, height: 3.70, depth: 0.90, rough: 0.24, trans: 0.72, atten: 0x0668e0 },
    { side: -1, rank: 1, baseX: -0.58, baseZ:  0.07, bow: 0.50, height: 3.64, depth: 0.85, rough: 0.30, trans: 0.78, atten: 0x22a2e8 },
    { side: -1, rank: 2, baseX: -0.72, baseZ: -0.02, bow: 0.54, height: 3.58, depth: 0.80, rough: 0.36, trans: 0.82, atten: 0x52c2ec },
    { side: -1, rank: 3, baseX: -0.86, baseZ: -0.11, bow: 0.58, height: 3.50, depth: 0.74, rough: 0.42, trans: 0.86, atten: 0x80d7f2 },
    { side: -1, rank: 4, baseX: -1.00, baseZ: -0.20, bow: 0.62, height: 3.42, depth: 0.68, rough: 0.47, trans: 0.89, atten: 0xace4f7 },
    // Right stack (4 tightly laminated frosted sea-glass ribbons)
    { side:  1, rank: 0, baseX:  0.46, baseZ:  0.12, bow: 0.46, height: 3.66, depth: 0.88, rough: 0.26, trans: 0.74, atten: 0x107ee8 },
    { side:  1, rank: 1, baseX:  0.60, baseZ:  0.02, bow: 0.50, height: 3.58, depth: 0.82, rough: 0.33, trans: 0.80, atten: 0x42b8ec },
    { side:  1, rank: 2, baseX:  0.74, baseZ: -0.08, bow: 0.55, height: 3.50, depth: 0.75, rough: 0.40, trans: 0.85, atten: 0x76d2f2 },
    { side:  1, rank: 3, baseX:  0.88, baseZ: -0.18, bow: 0.59, height: 3.40, depth: 0.68, rough: 0.46, trans: 0.89, atten: 0xa6e2f7 },
  ];

  const fins = finSpecs.map((spec) => {
    const geo = createSculptedGlassFinGeometry({
      side: spec.side,
      height: spec.height,
      depth: spec.depth,
      thickness: 0.070,
      bow: spec.bow,
      rank: spec.rank,
    });
    const mat = new THREE.MeshPhysicalMaterial({
      color: new THREE.Color(0xffffff),
      vertexColors: true,
      roughness: spec.rough,
      metalness: 0.0,
      ior: 1.47,
      transmission: spec.trans,
      thickness: 0.88,
      attenuationColor: new THREE.Color(spec.atten),
      attenuationDistance: 1.3,
      clearcoat: 0.32,
      clearcoatRoughness: 0.38,
      sheen: 0.55,
      sheenRoughness: 0.62,
      sheenColor: new THREE.Color(0xeaf8ff),
      envMapIntensity: 1.22,
    });
    const mesh = new THREE.Mesh(geo, mat);
    mesh.position.set(spec.baseX, 0, spec.baseZ);
    finsGroup.add(mesh);
    return { mesh, mat, spec };
  });

  // =========================================================================
  // 3. 14 REACTIVE 3D FROSTED-GLASS MEMORY PRISMS (repel cursor / orbit / absorb)
  // =========================================================================
  const prismsGroup = new THREE.Group();
  root.add(prismsGroup);

  const prismGeo = createMemoryPrismGeometry();
  const prismMatBase = new THREE.MeshPhysicalMaterial({
    color: new THREE.Color(0x6bd8f8),
    emissive: new THREE.Color(0x0052d4),
    emissiveIntensity: 0.14,
    roughness: 0.24,
    metalness: 0.04,
    ior: 1.5,
    transmission: 0.74,
    thickness: 0.42,
    attenuationColor: new THREE.Color(0x0e7cf0),
    attenuationDistance: 0.9,
    transparent: true,
    opacity: 0.9,
    clearcoat: 0.75,
    clearcoatRoughness: 0.2,
  });

  const prisms = [];
  const PRISM_COUNT = 14;
  for (let i = 0; i < PRISM_COUNT; i++) {
    const mat = prismMatBase.clone();
    const mesh = new THREE.Mesh(prismGeo, mat);
    const angle = (i / PRISM_COUNT) * Math.PI * 2;
    const radius = 1.66 + (i % 3) * 0.34;
    const yBase = ((i % 5) - 2) * 0.48 + 0.14;
    prismsGroup.add(mesh);
    prisms.push({
      mesh,
      mat,
      angle,
      radius,
      yBase,
      speed: (0.24 + (i % 3) * 0.10) * (i % 2 === 0 ? 1 : -1),
      pushX: 0,
      pushY: 0,
      pushZ: 0,
    });
  }

  // =========================================================================
  // 4. OPTICAL CONSOLIDATION PLATES + ANIMATED ACTION-POTENTIAL WAVE (Ch. 3 Sleep)
  // =========================================================================
  const stackGroup = new THREE.Group();
  stackGroup.position.set(0.05, -1.38, 0.72); // Cleanly visible in front-foreground during Sleep!
  root.add(stackGroup);

  const plateMat = new THREE.MeshPhysicalMaterial({
    color: new THREE.Color(0x88d4f6),
    emissive: new THREE.Color(0x0048c8),
    emissiveIntensity: 0.12,
    roughness: 0.18,
    metalness: 0.04,
    ior: 1.48,
    transmission: 0.62,
    thickness: 0.3,
    transparent: true,
    opacity: 0.0,
    clearcoat: 0.9,
  });
  const plates = [];
  for (let i = 0; i < 6; i++) {
    const ph = 0.46 + i * 0.14;
    const pGeo = new THREE.BoxGeometry(0.042, ph, 0.68);
    const pMesh = new THREE.Mesh(pGeo, plateMat);
    pMesh.position.set((i - 2.5) * 0.36, ph * 0.5, 0);
    stackGroup.add(pMesh);
    plates.push(pMesh);
  }

  const waveCurve = new THREE.CatmullRomCurve3([
    new THREE.Vector3(-1.08, 0.24, 0.12),
    new THREE.Vector3(-0.62, 0.46, 0.18),
    new THREE.Vector3(-0.18, 0.34, 0.12),
    new THREE.Vector3(0.28, 0.84, 0.18),
    new THREE.Vector3(0.74, 1.12, 0.12),
    new THREE.Vector3(1.10, 0.96, 0.12),
  ]);
  const waveTubeGeo = new THREE.TubeGeometry(waveCurve, 64, 0.028, 12, false);
  const waveTubeMat = new THREE.MeshBasicMaterial({
    color: 0x00b8f5,
    transparent: true,
    opacity: 0.0,
  });
  const waveTube = new THREE.Mesh(waveTubeGeo, waveTubeMat);
  stackGroup.add(waveTube);

  const wavePulseMat = new THREE.MeshBasicMaterial({
    color: 0xffffff,
    transparent: true,
    opacity: 0.0,
  });
  const wavePulse = new THREE.Mesh(new THREE.SphereGeometry(0.068, 16, 16), wavePulseMat);
  stackGroup.add(wavePulse);

  // =========================================================================
  // 5. DUAL GYROSCOPIC OPTICAL RECALL GATE CALIBRATION RINGS
  // =========================================================================
  const ringOuterMat = new THREE.MeshBasicMaterial({ color: 0x0c5cf2, transparent: true, opacity: 0.0 });
  const ringOuter = new THREE.Mesh(new THREE.TorusGeometry(1.56, 0.012, 12, 144), ringOuterMat);
  ringOuter.position.set(0, 0.38, 0);
  ringOuter.rotation.x = Math.PI * 0.44;
  root.add(ringOuter);

  const ringInnerMat = new THREE.MeshBasicMaterial({ color: 0x00c2f0, transparent: true, opacity: 0.0 });
  const ringInner = new THREE.Mesh(new THREE.TorusGeometry(1.30, 0.0085, 12, 144), ringInnerMat);
  ringInner.position.set(0, 0.38, 0);
  ringInner.rotation.x = Math.PI * 0.52;
  ringInner.rotation.y = 0.32;
  root.add(ringInner);

  // Grounded studio floor shadow + sapphire-cyan caustic pool
  const floorMat = new THREE.MeshBasicMaterial({
    map: createCausticShadowTexture(),
    transparent: true,
    depthWrite: false,
    opacity: 0.90,
  });
  const floorPlane = new THREE.Mesh(new THREE.PlaneGeometry(5.6, 2.9), floorMat);
  floorPlane.rotation.x = -Math.PI / 2;
  floorPlane.position.set(0.14, -1.90, 0);
  root.add(floorPlane);

  // =========================================================================
  // REACTIVE POINTER, RAYCAST HOVER APERTURE, DRAG INERTIA & SCROLL STATE
  // =========================================================================
  const raycaster = new THREE.Raycaster();
  const pointerNDC = new THREE.Vector2(99, 99);
  const state = {
    scrollProgress: 0,
    stageMode: 'auto',
    pointerX: 0,
    pointerY: 0,
    targetPointerX: 0,
    targetPointerY: 0,
    dragRotY: 0,
    dragRotX: 0,
    velY: 0,
    velX: 0,
    dragging: false,
    lastClientX: 0,
    lastClientY: 0,
    hoveringGem: false,
    hoverBlend: 0,
    pulse: 0,
    rippleTime: -10,
  };

  function isMobile() {
    return window.innerWidth < 960;
  }

  function updateRendererSize() {
    const rect = canvas.parentElement
      ? canvas.parentElement.getBoundingClientRect()
      : { width: window.innerWidth, height: window.innerHeight };
    const w = Math.max(1, rect.width);
    const h = Math.max(1, rect.height);
    camera.aspect = w / h;
    camera.position.z = isMobile() ? 8.8 : 9.8;
    camera.updateProjectionMatrix();
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(w, h, false);
  }
  updateRendererSize();
  window.addEventListener('resize', updateRendererSize);

  window.addEventListener('pointermove', (e) => {
    const nx = (e.clientX / window.innerWidth) * 2 - 1;
    const ny = (e.clientY / window.innerHeight) * 2 - 1;
    state.targetPointerX = clamp(nx, -1, 1);
    state.targetPointerY = clamp(ny, -1, 1);
    pointerNDC.set(nx, -ny);

    if (state.dragging) {
      const dx = e.clientX - state.lastClientX;
      const dy = e.clientY - state.lastClientY;
      state.velY = dx * 0.0085;
      state.velX = dy * 0.0055;
      state.dragRotY += state.velY;
      state.dragRotX = clamp(state.dragRotX + state.velX, -0.75, 0.75);
      state.lastClientX = e.clientX;
      state.lastClientY = e.clientY;
    }
  });

  window.addEventListener('pointerup', () => {
    state.dragging = false;
    document.body.classList.remove('is-dragging-3d');
  });

  window.addEventListener('pointerdown', (e) => {
    const tag = (e.target && e.target.tagName) || '';
    if (['A', 'BUTTON', 'INPUT', 'CODE', 'PRE'].includes(tag)) return;
    if (e.target && e.target.closest && e.target.closest('a, button, .interactive-panel, .chapter-rail')) return;
    state.dragging = true;
    state.lastClientX = e.clientX;
    state.lastClientY = e.clientY;
    state.pulse = 1.0;
    state.rippleTime = (performance.now() - startTime) * 0.001;
    document.body.classList.add('is-dragging-3d');
    if (onInteract) onInteract();
  });

  /** Continuous 4-chapter scroll keyframes (strictly zero text overlap on desktop & mobile!) */
  function computeScrollPose(p) {
    const mobile = isMobile();
    const keyframes = mobile
      ? [
          { t: 0.0,  x: 0.0, y: 0.0,  z: 0.20,  rotY: -0.34, rotX: 0.04, spread: 0.0,  ribTilt: 0.0,   gemScale: 0.94, prismVis: 0.30, prismRadius: 1.05, stackVis: 0.0, ring: 0.0,  emissive: 0.42 },
          { t: 0.34, x: 0.0, y: 0.0,  z: -0.25, rotY: 0.32,  rotX: 0.12, spread: 0.28, ribTilt: 0.10,  gemScale: 0.88, prismVis: 0.95, prismRadius: 1.22, stackVis: 0.0, ring: 0.0,  emissive: 0.36 },
          { t: 0.68, x: 0.0, y: 0.0,  z: 0.0,   rotY: 0.42,  rotX: -0.02,spread: -0.02,ribTilt: -0.06, gemScale: 0.98, prismVis: 0.72, prismRadius: 0.86, stackVis: 0.55,ring: 0.62, emissive: 0.62 },
          { t: 1.0,  x: 0.0, y: 0.0,  z: 0.10,  rotY: -0.28, rotX: 0.04, spread: 0.02, ribTilt: 0.0,   gemScale: 0.94, prismVis: 0.36, prismRadius: 1.08, stackVis: 0.0, ring: 0.38, emissive: 0.48 },
        ]
      : [
          // 0.00 Hero: cleanly scaled and centered inside the clear gallery stage between top wordmark & bottom CTAs
          { t: 0.0,  x: 0.0,   y: 0.06,  z: -0.75, rotY: -0.34, rotX: 0.04, spread: 0.0,  ribTilt: 0.0,   gemScale: 1.02, prismVis: 0.38, prismRadius: 1.24, stackVis: 0.0,  ring: 0.0,  emissive: 0.44 },
          // 0.33 Why it exists: generous right column clearance, floating frosted shards repel cursor
          { t: 0.33, x: 2.52,  y: -0.02, z: -1.05, rotY: 0.24,  rotX: 0.10, spread: 0.26, ribTilt: 0.10,  gemScale: 0.98, prismVis: 0.98, prismRadius: 1.32, stackVis: 0.0,  ring: 0.0,  emissive: 0.38 },
          // 0.66 How it works: sweeps cleanly left while facing forward-right so sapphire + consolidation plates shine!
          { t: 0.66, x: -2.28, y: 0.04,  z: -0.65, rotY: 0.38,  rotX: -0.03,spread: -0.02,ribTilt: -0.06, gemScale: 1.06, prismVis: 0.82, prismRadius: 0.92, stackVis: 0.65, ring: 0.64, emissive: 0.66 },
          // 1.00 Why it's worth it: poised on the right beside measured hardware proof
          { t: 1.0,  x: 2.38,  y: -0.02, z: -0.55, rotY: -0.30, rotX: 0.04, spread: 0.02, ribTilt: 0.0,   gemScale: 1.04, prismVis: 0.42, prismRadius: 1.18, stackVis: 0.0,  ring: 0.42, emissive: 0.50 },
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
    for (const key of Object.keys(k0)) {
      if (key === 't') continue;
      pose[key] = lerp(k0[key], k1[key], u);
    }

    if (state.stageMode === 'wake') {
      pose.spread += 0.18;
      pose.prismVis = 1.0;
      pose.prismRadius = 1.24;
      pose.stackVis = 0.0;
      pose.ring = 0.26;
    } else if (state.stageMode === 'sleep') {
      pose.spread = -0.06;
      pose.prismVis = 0.76;
      pose.prismRadius = 0.38;
      pose.stackVis = 1.0;
      pose.emissive += 0.28;
      pose.ring = 0.46;
      pose.rotY = 0.24; // Open front angle so sapphire & glowing neural consolidation plates are crystal clear!
    } else if (state.stageMode === 'gate') {
      pose.spread = 0.0;
      pose.prismVis = 0.14;
      pose.prismRadius = 1.38;
      pose.stackVis = 0.25;
      pose.ring = 0.96;
      pose.emissive += 0.14;
      pose.rotY = 0.34;
    }
    return pose;
  }

  const cur = {
    x: 0, y: 0.06, z: -0.75, rotY: -0.34, rotX: 0.04,
    spread: 0, ribTilt: 0, gemScale: 1.02, prismVis: 0.38,
    prismRadius: 1.24, stackVis: 0, ring: 0, emissive: 0.44,
  };

  const startTime = performance.now();
  let rafId = 0;
  let notifiedReady = false;
  let frameCount = 0;

  function renderFrame(now) {
    rafId = requestAnimationFrame(renderFrame);
    const t = (now - startTime) * 0.001;
    const pose = computeScrollPose(state.scrollProgress);

    const k = reducedMotion ? 0.24 : 0.085;
    for (const prop of Object.keys(cur)) {
      cur[prop] = lerp(cur[prop], pose[prop], k);
    }
    state.pointerX = lerp(state.pointerX, state.targetPointerX, 0.085);
    state.pointerY = lerp(state.pointerY, state.targetPointerY, 0.085);

    if (!state.dragging) {
      state.velY *= 0.92;
      state.velX *= 0.92;
      state.dragRotY += state.velY;
      state.dragRotX = clamp(state.dragRotX + state.velX, -0.75, 0.75);
      state.dragRotY = lerp(state.dragRotY, 0, 0.014);
      state.dragRotX = lerp(state.dragRotX, 0, 0.014);
    }
    state.pulse = Math.max(0, state.pulse - 0.016);

    frameCount++;
    if (frameCount % 4 === 0 && !isMobile()) {
      raycaster.setFromCamera(pointerNDC, camera);
      const hits = raycaster.intersectObject(outerSapphire, false);
      state.hoveringGem = hits.length > 0;
      document.body.classList.toggle('is-hovering-gem', state.hoveringGem);
    }
    state.hoverBlend = lerp(state.hoverBlend, state.hoveringGem ? 1 : 0, 0.1);

    // Cursor-tracked directional glint sweeps crisp flat specular flash across sapphire facets
    cursorDirLight.position.set(
      state.pointerX * 6.0 + 1.5,
      -state.pointerY * 4.5 + 3.2,
      6.0
    );
    cursorDirLight.intensity = 1.45 + state.hoverBlend * 0.85 + state.pulse * 1.1;

    const idleFloat = reducedMotion ? 0 : Math.sin(t * 0.85) * 0.048;
    const heroTight = 1 - smoothstep(clamp(state.scrollProgress / 0.22, 0, 1));
    // Hero scale (0.64) frames the full sculpture + floor caustic cleanly inside the open gallery window!
    const baseScale = isMobile() ? 0.86 : lerp(0.88, 0.64, heroTight);

    root.position.set(cur.x, cur.y + idleFloat, cur.z);
    root.scale.setScalar(baseScale);
    root.rotation.y = cur.rotY + state.pointerX * 0.34 + state.dragRotY;
    root.rotation.x = cur.rotX + state.pointerY * 0.16 + state.dragRotX;

    // Sapphire gemstone independent lapidary spin & internal fire
    const gemSpin = reducedMotion ? 0 : t * (state.stageMode === 'sleep' ? 0.56 : 0.16);
    gemGroup.rotation.y = gemSpin + state.pulse * 0.36;
    gemGroup.rotation.z = 0.24 + (reducedMotion ? 0 : Math.sin(t * 0.5) * 0.03);
    gemGroup.scale.setScalar(cur.gemScale + state.hoverBlend * 0.05 + state.pulse * 0.04);

    innerSapphireMat.emissiveIntensity = cur.emissive + state.hoverBlend * 0.22 + state.pulse * 0.38;
    outerSapphireMat.emissiveIntensity = 0.12 + cur.emissive * 0.18 + state.pulse * 0.20;
    // Place internal core light inside/behind the gem so it backlights the frosted glass ribs without putting a round dot on the front facet
    coreGlow.position.set(cur.x, cur.y + 0.38 * baseScale + idleFloat, cur.z - 0.25);
    coreGlow.intensity = 4.2 + cur.emissive * 2.8 + state.hoverBlend * 1.4 + state.pulse * 3.0;

    // 9 sculpted frosted glass laminates: hover optical aperture + click ripple wave
    const rippleAge = t - state.rippleTime;
    for (const { mesh, spec } of fins) {
      const rankFactor = 1 + spec.rank * 0.40;
      const breath = reducedMotion ? 0 : Math.sin(t * 1.05 + spec.rank * 0.55 + spec.side) * 0.014;
      const hoverAperture = state.hoverBlend * 0.06 * (1 + spec.rank * 0.22);
      const rippleDelay = spec.rank * 0.085;
      const rippleEnv =
        rippleAge > rippleDelay && rippleAge < rippleDelay + 0.85
          ? Math.sin(((rippleAge - rippleDelay) / 0.85) * Math.PI)
          : 0;

      mesh.position.x =
        spec.baseX +
        spec.side * (cur.spread * rankFactor + hoverAperture + breath + rippleEnv * 0.11);
      mesh.position.z = spec.baseZ - cur.spread * spec.rank * 0.10 + rippleEnv * 0.08;
      mesh.rotation.z = spec.side * (cur.ribTilt * (0.5 + spec.rank * 0.26));
      mesh.rotation.y = spec.side * (cur.spread * 0.12 + state.hoverBlend * 0.04);
    }

    // 14 reactive 3D frosted-glass memory prisms
    const pVis = cur.prismVis;
    prismsGroup.visible = pVis > 0.02;
    if (prismsGroup.visible) {
      const worldCursorX = (state.pointerX * 3.9 - cur.x) / baseScale;
      const worldCursorY = (-state.pointerY * 2.3 - cur.y) / baseScale;
      for (let i = 0; i < prisms.length; i++) {
        const pr = prisms[i];
        const ang = pr.angle + (reducedMotion ? 0 : t * pr.speed * (state.stageMode === 'sleep' ? 2.2 : 1.0));
        const rad = pr.radius * cur.prismRadius;
        const tx = Math.cos(ang) * rad;
        const ty = pr.yBase * (state.stageMode === 'sleep' ? 0.30 : 1.0) + Math.sin(t * 1.15 + i) * 0.07 + 0.26;
        const tz = Math.sin(ang) * rad * 0.48;

        const dx = tx - worldCursorX;
        const dy = ty - worldCursorY;
        const dist = Math.hypot(dx, dy);
        if (dist < 1.85 && dist > 0.01 && state.stageMode !== 'sleep') {
          const force = (1 - dist / 1.85) * 0.75;
          pr.pushX = lerp(pr.pushX, (dx / dist) * force, 0.18);
          pr.pushY = lerp(pr.pushY, (dy / dist) * force, 0.18);
          pr.pushZ = lerp(pr.pushZ, force * 0.5, 0.18);
        } else {
          pr.pushX = lerp(pr.pushX, 0, 0.07);
          pr.pushY = lerp(pr.pushY, 0, 0.07);
          pr.pushZ = lerp(pr.pushZ, 0, 0.07);
        }

        pr.mesh.position.set(tx + pr.pushX, ty + pr.pushY, tz + pr.pushZ);
        pr.mesh.rotation.set(
          ang * 0.45 + state.pointerY * 0.25,
          ang + t * 0.28 + state.pointerX * 0.35,
          Math.sin(ang) * 0.35
        );
        const s = clamp(pVis * (state.stageMode === 'sleep' ? 0.60 : 1.0), 0.01, 1.0);
        pr.mesh.scale.setScalar(s);
        pr.mat.opacity = clamp(pVis * 0.88, 0, 0.92);
      }
    }

    // Stacked consolidation glass plates + glowing neural pulse (Chapter 3 Sleep)
    stackGroup.visible = cur.stackVis > 0.02;
    if (stackGroup.visible) {
      plateMat.opacity = cur.stackVis * 0.72;
      waveTubeMat.opacity = cur.stackVis * 0.98;
      wavePulseMat.opacity = cur.stackVis * 1.0;
      const pulseU = reducedMotion ? 0.65 : (t * 0.45) % 1;
      wavePulse.position.copy(waveCurve.getPointAt(pulseU));
      stackGroup.rotation.y = -0.18 + state.pointerX * 0.18;
      stackGroup.position.y = lerp(-1.95, -1.36, cur.stackVis);
    }

    // Dual gyroscopic Recall Gate calibration rings
    const ringAlpha = clamp(cur.ring * 0.72 + state.pulse * 0.24, 0, 0.90);
    const gateColor = state.stageMode === 'gate' ? 0x157a4b : 0x0c5cf2;
    ringOuterMat.opacity = ringAlpha;
    ringOuterMat.color.setHex(gateColor);
    ringOuter.rotation.z = t * 0.26;
    ringOuter.rotation.y = state.pointerX * 0.24;
    ringOuter.scale.setScalar(1.0 + Math.sin(t * 1.4) * 0.02);

    ringInnerMat.opacity = ringAlpha * 0.74;
    ringInnerMat.color.setHex(state.stageMode === 'gate' ? 0x22c58b : 0x00c2f0);
    ringInner.rotation.z = -t * 0.40;
    ringInner.rotation.x = Math.PI * 0.52 + state.pointerY * 0.22;

    floorPlane.position.y = -1.90 - idleFloat * 0.55;
    floorMat.opacity = clamp(0.90 - cur.spread * 0.22 + state.pulse * 0.14, 0.42, 0.96);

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
      state.pulse = 0.85;
      state.rippleTime = (performance.now() - startTime) * 0.001;
    },
    triggerPulse() {
      state.pulse = 1.0;
      state.rippleTime = (performance.now() - startTime) * 0.001;
    },
    dispose() {
      cancelAnimationFrame(rafId);
      renderer.dispose();
    },
  };
}
