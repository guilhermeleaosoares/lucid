/**
 * Lucid optical studio 3D WebGL scene (Three.js r170).
 * - Monumental standalone 74-facet exact 3-axis symmetrical Tolkowsky double-brilliant royal sapphire
 *   with razor facet-edge glints, pinpoint studio scintillation shimmer, prismatic dispersion, and
 *   ultra-fine 3D volumetric organic neural circuitry pulsing faintly inside the crystal volume
 * - Click directly on the gem to consolidate an episode: brief intense electric-cyan flare + weighted 360° recoil spin
 * - Full-section luminous emerald-crystal morph across #how before fading smoothly back to royal sapphire
 * - Infinite, stationary 45° orthogonal matte-alabaster block-pillar floor (near-orthographic 16° lens,
 *   razor-slim hairline cracks, subtle cyan seam glow, quicker hover lift, gentle slow circular click wave)
 */
import * as THREE from 'three';

const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
const lerp = (a, b, t) => a + (b - a) * t;
const smoothstep = (t) => t * t * (3 - 2 * t);

const FLOOR_Y = -2.38;
const FOG_RGB = [243 / 255, 246 / 255, 250 / 255]; // Exact #F3F6FA sRGB

/** Seamless studio alabaster backdrop matching exact #F3F6FA mist color. */
function buildStudioBackdropTexture() {
  const w = 512;
  const h = 512;
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d');
  const g = ctx.createLinearGradient(0, 0, 0, h);
  g.addColorStop(0.0, '#f6f8fb');
  g.addColorStop(0.38, '#f3f6fa');
  g.addColorStop(1.0, '#f3f6fa');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, w, h);
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

// ===========================================================================
// 1. 74-FACET SYMMETRICAL MASTER-CUT BRILLIANT SAPPHIRE + NEURAL CIRCUITRY
// ===========================================================================

const NUM_SAPPHIRE_PLANES = 74;

/**
 * Exact 3-axis mirror-symmetric (±x, ±y, ±z) 74-facet Tolkowsky Double-Brilliant Sapphire:
 * - 2 octagonal front/back tables
 * - 16 razor-sharp triangular star facets (8 front, 8 back)
 * - 16 symmetrical diamond kite main bezel facets (8 front, 8 back)
 * - 32 crisp triangular upper/lower half-girdle brilliance facets (16 front, 16 back)
 * - 8 razor-slim octagonal perimeter girdle facets
 * Derived analytically from exact 4-way star-kite vertex intersections and gracefully stretched
 * (1 : 1.16 noble sapphire proportion) via inverse-transpose plane mapping so every single edge
 * meets with lapidary precision and zero asymmetry from any angle.
 */
function createMasterBrilliantSapphirePlanes() {
  const Z_TAB = 0.390;
  const R_TAB_V = 0.235;
  const R_STAR_MID = 0.392;
  const R_GIRDLE = 0.535;
  const Z_GIRDLE_HALF = 0.026;
  const SX = 1.0;
  const SY = 1.16;
  const SZ = 1.0;

  const th22 = Math.PI / 8;
  const cos22 = Math.cos(th22);
  const sin22 = Math.sin(th22);
  const rTabEdge = R_TAB_V * cos22;

  // Main kite plane passing cleanly through table vertex (R_TAB_V, Z_TAB) and girdle vertex (R_GIRDLE, Z_GIRDLE_HALF)
  const dr2 = R_GIRDLE - R_TAB_V;
  const dz2 = Z_TAB - Z_GIRDLE_HALF;
  const l2 = Math.hypot(dz2, dr2);
  const nr2 = dz2 / l2;
  const nz2 = dr2 / l2;
  const d2 = nr2 * R_TAB_V + nz2 * Z_TAB;

  // Exact z where star outer tip meets both flanking kite facets (pinpoint 4-way lapidary vertex)
  const zStarExact = (d2 - nr2 * (R_STAR_MID * cos22)) / nz2;
  const dr1 = R_STAR_MID - rTabEdge;
  const dz1 = Z_TAB - zStarExact;
  const l1 = Math.hypot(dz1, dr1);
  const nr1 = dz1 / l1;
  const nz1 = dr1 / l1;
  const d1 = nr1 * rTabEdge + nz1 * Z_TAB;

  // Half-girdle plane spanning (P_star, P_kiteGirdle, P_midGirdleOct)
  const rMgOct = R_GIRDLE * cos22;
  const pStar = new THREE.Vector3(R_STAR_MID * cos22, R_STAR_MID * sin22, zStarExact);
  const pKg = new THREE.Vector3(R_GIRDLE, 0, Z_GIRDLE_HALF);
  const pMg = new THREE.Vector3(rMgOct * cos22, rMgOct * sin22, Z_GIRDLE_HALF);
  const hgN = new THREE.Vector3()
    .crossVectors(pMg.clone().sub(pKg), pStar.clone().sub(pKg))
    .normalize();
  if (hgN.z < 0) hgN.negate();
  const d3 = hgN.dot(pKg);

  const raw = [];
  const addStretched = (nx, ny, nz, d) => {
    const vx = nx / SX;
    const vy = ny / SY;
    const vz = nz / SZ;
    const invLen = 1.0 / Math.hypot(vx, vy, vz);
    raw.push(new THREE.Vector4(vx * invLen, vy * invLen, vz * invLen, d * invLen));
  };

  // 1. Front & back octagonal tables (2 planes)
  addStretched(0, 0, 1, Z_TAB);
  addStretched(0, 0, -1, Z_TAB);

  // 2. Inner triangular star facets (16 planes)
  for (let k = 0; k < 8; k++) {
    const th = (k + 0.5) * (Math.PI / 4);
    const c = Math.cos(th);
    const s = Math.sin(th);
    addStretched(nr1 * c, nr1 * s, nz1, d1);
    addStretched(nr1 * c, nr1 * s, -nz1, d1);
  }

  // 3. Mid diamond kite bezel facets (16 planes)
  for (let k = 0; k < 8; k++) {
    const th = k * (Math.PI / 4);
    const c = Math.cos(th);
    const s = Math.sin(th);
    addStretched(nr2 * c, nr2 * s, nz2, d2);
    addStretched(nr2 * c, nr2 * s, -nz2, d2);
  }

  // 4. Outer upper & lower half-girdle split facets (32 planes)
  for (let k = 0; k < 8; k++) {
    const a = k * (Math.PI / 4);
    const ca = Math.cos(a);
    const sa = Math.sin(a);
    for (const flip of [1, -1]) {
      const hx = hgN.x;
      const hy = flip * hgN.y;
      const rx = hx * ca - hy * sa;
      const ry = hx * sa + hy * ca;
      addStretched(rx, ry, hgN.z, d3);
      addStretched(rx, ry, -hgN.z, d3);
    }
  }

  // 5. Razor-slim 8-sided octagonal girdle perimeter (8 planes)
  for (let k = 0; k < 8; k++) {
    const th = (k + 0.5) * (Math.PI / 4);
    addStretched(Math.cos(th), Math.sin(th), 0, rMgOct);
  }

  return raw;
}

function buildConvexGeometryFromPlanes(planes) {
  const positions = [];
  const normals = [];
  const EPS = 1e-5;

  for (let i = 0; i < planes.length; i++) {
    const pi = planes[i];
    const n = new THREE.Vector3(pi.x, pi.y, pi.z);
    const ref = Math.abs(n.y) < 0.9 ? new THREE.Vector3(0, 1, 0) : new THREE.Vector3(1, 0, 0);
    const u = new THREE.Vector3().crossVectors(ref, n).normalize();
    const v = new THREE.Vector3().crossVectors(n, u).normalize();
    const center = n.clone().multiplyScalar(pi.w);
    const R = 4.0;

    let poly = [
      center.clone().addScaledVector(u, -R).addScaledVector(v, -R),
      center.clone().addScaledVector(u, R).addScaledVector(v, -R),
      center.clone().addScaledVector(u, R).addScaledVector(v, R),
      center.clone().addScaledVector(u, -R).addScaledVector(v, R),
    ];

    for (let j = 0; j < planes.length; j++) {
      if (i === j || poly.length < 3) continue;
      const pj = planes[j];
      const nj = new THREE.Vector3(pj.x, pj.y, pj.z);
      const dj = pj.w;
      const nextPoly = [];
      for (let k = 0; k < poly.length; k++) {
        const a = poly[k];
        const b = poly[(k + 1) % poly.length];
        const da = a.dot(nj) - dj;
        const db = b.dot(nj) - dj;
        const aIn = da <= EPS;
        const bIn = db <= EPS;
        if (aIn) nextPoly.push(a);
        if (aIn !== bIn) {
          nextPoly.push(a.clone().lerp(b, clamp(da / (da - db), 0, 1)));
        }
      }
      poly = nextPoly;
    }

    if (poly.length < 3) continue;
    const e1 = poly[1].clone().sub(poly[0]);
    const e2 = poly[2].clone().sub(poly[0]);
    if (new THREE.Vector3().crossVectors(e1, e2).dot(n) < 0) poly.reverse();

    for (let k = 1; k < poly.length - 1; k++) {
      const a = poly[0];
      const b = poly[k];
      const c = poly[k + 1];
      positions.push(a.x, a.y, a.z, b.x, b.y, b.z, c.x, c.y, c.z);
      normals.push(n.x, n.y, n.z, n.x, n.y, n.z, n.x, n.y, n.z);
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geo.setAttribute('normal', new THREE.Float32BufferAttribute(normals, 3));
  return geo;
}

/**
 * Analytic 5-bounce GLSL internal raytraced sapphire WITH volumetric internal organic neural circuitry:
 * - Evaluates a warped 3D cellular dendritic filament web along the real Snell-refracted internal ray
 *   so tiny organic circuits & faint random firing signals live physically INSIDE the crystal with
 *   authentic facet refraction and depth parallax!
 * - Brief intense electric-cyan consolidation glow (`uConsolidate`) when clicked!
 * - Smooth temporary emerald-crystal optical morph (`uEmerald`) during Recall Gate verification!
 */
function createRaytracedSapphireMaterial(planes) {
  const vertexShader = /* glsl */ `
    varying vec3 vLocalPos;
    varying vec3 vLocalNormal;
    varying vec3 vWorldPos;
    varying vec3 vWorldNormal;

    void main() {
      vLocalPos = position;
      vLocalNormal = normalize(normal);
      vec4 wp = modelMatrix * vec4(position, 1.0);
      vWorldPos = wp.xyz;
      vWorldNormal = normalize(mat3(modelMatrix) * normal);
      gl_Position = projectionMatrix * viewMatrix * wp;
    }
  `;

  const fragmentShader = /* glsl */ `
    precision highp float;

    #define N_PLANES ${NUM_SAPPHIRE_PLANES}
    uniform vec4 uPlanes[N_PLANES];
    uniform vec3 uKeyDir;
    uniform float uTime;
    uniform float uBoost;
    uniform float uConsolidate;
    uniform float uEmerald;
    uniform mat3 uWorldFromLocal;

    varying vec3 vLocalPos;
    varying vec3 vLocalNormal;
    varying vec3 vWorldPos;
    varying vec3 vWorldNormal;

    // Fast deterministic 3D hash for organic Voronoi neural nodes & random signal timing
    vec3 hash33(vec3 p) {
      p = vec3(
        dot(p, vec3(127.1, 311.7, 74.7)),
        dot(p, vec3(269.5, 183.3, 246.1)),
        dot(p, vec3(113.5, 271.9, 124.6))
      );
      return fract(sin(p) * 43758.5453123);
    }

    // Evaluates razor-thin, finely detailed organic dendritic circuitry & many simultaneous
    // traveling synaptic light pulses suspended inside the crystal interior volume.
    vec2 evalOrganicNeuralWeb(vec3 localP, float t) {
      float rNorm = length(localP * vec3(1.88, 1.62, 2.45));
      float interiorMask = smoothstep(0.98, 0.34, rNorm);
      if (interiorMask < 0.01) return vec2(0.0);

      // High-density fine spatial scale + organic curved warp -> intricate microscopic neural web
      vec3 q = localP * 13.4;
      q += 0.38 * sin(q.yzx * 1.25 + vec3(0.7, 2.1, 3.8));
      q += 0.18 * cos(q.zxy * 2.05 + vec3(1.4, 0.3, 2.6));

      vec3 ip = floor(q);
      vec3 fp = fract(q);

      float f1 = 8.0;
      float f2 = 8.0;
      vec3 bestCell = vec3(0.0);

      for (int z = -1; z <= 1; z++) {
        for (int y = -1; y <= 1; y++) {
          for (int x = -1; x <= 1; x++) {
            vec3 neighbor = vec3(float(x), float(y), float(z));
            vec3 cell = ip + neighbor;
            vec3 rnd = hash33(cell);
            vec3 pt = neighbor + 0.14 + 0.72 * (0.5 + 0.5 * sin(rnd * 6.2831 + t * 0.22));
            float d = length(pt - fp);
            if (d < f1) {
              f2 = f1;
              f1 = d;
              bestCell = cell;
            } else if (d < f2) {
              f2 = d;
            }
          }
        }
      }

      // Ultra-thin hairline dendritic filaments along Voronoi edges
      float edgeDist = f2 - f1;
      float filament = smoothstep(0.025, 0.003, edgeDist);

      // Dual counter-propagating randomized pulse streams -> many simultaneous light signals travelling through neurons!
      vec3 ch1 = hash33(bestCell + vec3(13.7, 29.3, 5.1));
      vec3 ch2 = hash33(bestCell + vec3(41.2, 7.9, 63.4));
      vec3 dir1 = normalize(ch1 - 0.5 + vec3(0.001));
      vec3 dir2 = normalize(ch2 - 0.5 + vec3(0.001));

      float speed1 = 1.85 + ch1.x * 2.65;
      float speed2 = 1.45 + ch2.y * 2.95;

      // Crisp travelling signal packets gliding continuously along neural branches
      float p1 = pow(max(0.0, sin(dot(q, dir1) * 1.95 - t * speed1 + ch1.y * 36.0)), 11.0);
      float p2 = pow(max(0.0, sin(dot(q, dir2) * 2.25 + t * speed2 + ch2.z * 42.0)), 12.0);

      // Organic asynchronous firing modulation (keeps many pathways alive simultaneously, never static)
      float mod1 = 0.30 + 0.70 * smoothstep(0.18, 0.85, sin(t * (0.85 + ch1.z * 1.45) + ch2.x * 31.4) * 0.5 + 0.5);
      float mod2 = 0.25 + 0.75 * smoothstep(0.22, 0.88, cos(t * (0.72 + ch2.x * 1.35) + ch1.y * 27.1) * 0.5 + 0.5);

      // Fine synaptic micro-sparks flashing at active junctions
      float nodeSpark = smoothstep(0.062, 0.010, f1) * pow(max(0.0, sin(t * (1.8 + ch2.x * 2.8) + ch1.z * 50.0)), 12.0);

      float baseTrace = filament * interiorMask;
      float activeSignal = (filament * (p1 * mod1 * 1.45 + p2 * mod2 * 1.35) + nodeSpark * 1.05) * interiorMask;
      return vec2(baseTrace, activeSignal);
    }

    // Crisp hard-edged studio softbox helper: sharp glossy glass reflections (zero fuzzy satin blur!)
    float softbox(vec3 d, vec3 center, vec3 axisU, vec3 axisV, float halfU, float halfV, float edge) {
      float dn = dot(d, center);
      if (dn <= 0.0) return 0.0;
      vec3 proj = d / max(dn, 0.25) - center;
      float u = abs(dot(proj, axisU));
      float v = abs(dot(proj, axisV));
      return smoothstep(halfU + edge, halfU - edge, u) * smoothstep(halfV + edge, halfV - edge, v);
    }

    // Pure achromatic dielectric mirror reflection environment for ultra-flat polished crystal faces:
    // crisp hard-edged studio softbox windows against clean dark contrast flags (glass polish, NOT metallic!)
    vec3 sampleExternalMirrorEnv(vec3 dir) {
      vec3 d = normalize(dir);
      float sw = uTime * 0.35;

      // Clean cool studio dome base (high-contrast dark-to-bright so glass facets pop sharply)
      vec3 env = mix(vec3(0.03, 0.05, 0.10), vec3(0.32, 0.37, 0.44), smoothstep(-0.35, 0.85, d.y));

      // 1. Primary overhead crisp rectangular studio softbox (pure glossy white glass reflection!)
      vec3 kDir = normalize(uKeyDir);
      vec3 kU = normalize(cross(vec3(0.0, 1.0, 0.0), kDir));
      vec3 kV = cross(kDir, kU);
      float boxKey = softbox(d, kDir, kU, kV, 0.30, 0.18, 0.018);

      // 2. Overhead sky strip light
      vec3 topDir = normalize(vec3(0.04, 0.94, 0.32));
      vec3 topU = normalize(cross(vec3(0.0, 0.0, 1.0), topDir));
      vec3 topV = cross(topDir, topU);
      float boxTop = softbox(d, topDir, topU, topV, 0.42, 0.14, 0.015);

      // 3. Crisp side accent rim-strip (gently breathes for living flat-mirror shimmer!)
      vec3 sideDir = normalize(vec3(0.72 + 0.10 * sin(sw), 0.34 + 0.06 * cos(sw * 0.8), 0.60));
      vec3 sideU = normalize(cross(vec3(0.0, 1.0, 0.0), sideDir));
      vec3 sideV = cross(sideDir, sideU);
      float boxSide = softbox(d, sideDir, sideU, sideV, 0.14, 0.36, 0.014);

      // 4. Crisp secondary pinpoint flash strip on left flank
      vec3 leftDir = normalize(vec3(-0.74 + 0.08 * cos(sw * 0.7), 0.22 + 0.08 * sin(sw * 0.9), 0.62));
      vec3 leftU = normalize(cross(vec3(0.0, 1.0, 0.0), leftDir));
      vec3 leftV = cross(leftDir, leftU);
      float boxLeft = softbox(d, leftDir, leftU, leftV, 0.11, 0.28, 0.014);

      // Pure achromatic white-ice specular polish (true dielectric crystal reflection!)
      env += vec3(3.8, 3.9, 4.1) * boxKey * (1.0 + uBoost * 0.30);
      env += vec3(3.2, 3.35, 3.55) * boxTop;
      env += vec3(2.8, 3.0, 3.3) * boxSide;
      env += vec3(2.4, 2.65, 3.0) * boxLeft;
      return env;
    }

    // High-contrast crystal interior light stage (refracted & TIR-bounced through all 74 flat planes)
    vec3 sampleInternalEnv(vec3 dir) {
      vec3 d = normalize(dir);
      float y = d.y;
      float az = atan(d.x, d.z);
      float sw = uTime * 0.35;

      vec3 zenith = vec3(1.05, 1.08, 1.12);
      vec3 horizon = mix(vec3(0.03, 0.22, 0.90), vec3(0.02, 0.58, 0.35), uEmerald);
      vec3 nadir = mix(vec3(0.005, 0.035, 0.28), vec3(0.005, 0.19, 0.11), uEmerald);

      vec3 col = y > 0.0
        ? mix(horizon, zenith, pow(y, 0.62))
        : mix(horizon, nadir, pow(-y, 0.50));

      // Sharp black-velvet optical studio flags -> dramatic dark/bright checkerboard facet scintillation
      float flagR = smoothstep(0.24, 0.02, abs(az - 0.84)) * smoothstep(-0.75, 0.70, y);
      float flagL = smoothstep(0.26, 0.02, abs(az + 0.88)) * smoothstep(-0.75, 0.70, y);
      float flagB = smoothstep(0.24, 0.02, abs(abs(az) - 2.32));
      float flagC = smoothstep(0.16, 0.015, abs(az - 0.10)) * smoothstep(0.20, -0.35, y);
      col *= (1.0 - clamp(flagR + flagL + flagB + flagC * 0.72, 0.0, 0.97) * 0.96);

      // Razor-crisp internal softbox & scintillation flashes (sharp-edged jewel fire, not muddy haze!)
      vec3 kDir = normalize(uKeyDir);
      vec3 kU = normalize(cross(vec3(0.0, 1.0, 0.0), kDir));
      vec3 kV = cross(kDir, kU);
      float inKey = softbox(d, kDir, kU, kV, 0.34, 0.22, 0.025);
      col += mix(vec3(2.4, 3.2, 4.2), vec3(2.0, 3.8, 2.8), uEmerald) * inKey * (1.2 + uBoost * 0.40);

      vec3 topDir = normalize(vec3(0.0, 0.96, 0.26));
      vec3 topU = normalize(cross(vec3(0.0, 0.0, 1.0), topDir));
      vec3 topV = cross(topDir, topU);
      col += vec3(3.4, 3.7, 4.0) * softbox(d, topDir, topU, topV, 0.45, 0.20, 0.02);

      // Sharp pinpoint scintillation diamonds inside the studio hemisphere
      vec3 pin1 = normalize(vec3(0.58 + 0.14 * sin(sw), 0.48 + 0.08 * cos(sw * 0.8), 0.64));
      vec3 pin2 = normalize(vec3(-0.62 + 0.12 * cos(sw * 0.7), 0.34 + 0.10 * sin(sw * 0.9), 0.66));
      vec3 pin3 = normalize(vec3(0.24 * sin(sw * 0.6), 0.72, -0.64));
      vec3 pinTint = mix(vec3(2.4, 3.9, 5.2), vec3(2.2, 4.8, 3.4), uEmerald);
      col += vec3(5.0, 5.4, 5.8) * pow(max(dot(d, pin1), 0.0), 160.0);
      col += pinTint * pow(max(dot(d, pin2), 0.0), 120.0);
      col += vec3(4.2, 4.8, 5.4) * pow(max(dot(d, pin3), 0.0), 100.0);

      // Luminous internal ice-cyan / mint-emerald caustic bounce reflectors
      vec3 c1 = normalize(vec3(0.64, -0.42, 0.64));
      vec3 c2 = normalize(vec3(-0.56, -0.46, 0.68));
      vec3 cTint = mix(vec3(0.36, 2.45, 3.65), vec3(0.36, 3.25, 2.05), uEmerald);
      col += cTint * pow(max(dot(d, c1), 0.0), 16.0) * 2.1;
      col += cTint * pow(max(dot(d, c2), 0.0), 18.0) * 1.8;

      // Crisp rear pavilion backlight strip -> makes the flat back facets flash bright blue/emerald!
      vec3 strip = normalize(vec3(0.18, 0.14, -0.96));
      col += mix(vec3(0.55, 1.75, 3.30), vec3(0.45, 2.65, 1.60), uEmerald) * pow(max(dot(d, strip), 0.0), 14.0) * 1.85;

      return col;
    }

    float fresnelSchlick(float cosTheta, float f0) {
      return f0 + (1.0 - f0) * pow(clamp(1.0 - cosTheta, 0.0, 1.0), 5.0);
    }

    // Intersect convex crystal exit distance for a single ray
    float findExitDistance(vec3 p, vec3 r) {
      float tMin = 1e6;
      for (int i = 0; i < N_PLANES; i++) {
        vec4 pl = uPlanes[i];
        float denom = dot(r, pl.xyz);
        if (denom > 1e-4) {
          float t = (pl.w - dot(p, pl.xyz)) / denom;
          if (t > 1e-4 && t < tMin) tMin = t;
        }
      }
      return (tMin > 1e5) ? 0.6 : tMin;
    }

    float traceChannel(vec3 startPos, vec3 enterRay, float ior, float absorbCoeff, int ch) {
      vec3 p = startPos;
      vec3 r = enterRay;
      float totalDist = 0.0;
      float throughput = 1.0;
      float lightOut = 0.0;

      for (int bounce = 0; bounce < 5; bounce++) {
        float tMin = 1e6;
        vec3 hitN = vec3(0.0, 0.0, 1.0);

        for (int i = 0; i < N_PLANES; i++) {
          vec4 pl = uPlanes[i];
          float denom = dot(r, pl.xyz);
          if (denom > 1e-4) {
            float t = (pl.w - dot(p, pl.xyz)) / denom;
            if (t > 1e-4 && t < tMin) {
              tMin = t;
              hitN = pl.xyz;
            }
          }
        }
        if (tMin > 1e5) break;

        p += r * tMin;
        totalDist += tMin;

        float atten = exp(-totalDist * absorbCoeff);
        vec3 exitRay = refract(r, -hitN, ior);
        float cosIn = clamp(abs(dot(r, hitN)), 0.0, 1.0);

        if (dot(exitRay, exitRay) < 1e-5) {
          r = reflect(r, -hitN);
          p -= hitN * 0.0015;
          throughput *= 0.94;
        } else {
          float fExit = fresnelSchlick(cosIn, 0.077);
          vec3 env = sampleInternalEnv(normalize(uWorldFromLocal * exitRay));
          float envCh = (ch == 0) ? env.r : ((ch == 1) ? env.g : env.b);
          lightOut += throughput * (1.0 - fExit) * atten * envCh;

          r = reflect(r, -hitN);
          p -= hitN * 0.0015;
          throughput *= fExit * 0.92;
          if (throughput < 0.03) break;
        }
      }

      vec3 floorCol = mix(vec3(0.008, 0.05, 0.34), vec3(0.008, 0.32, 0.16), uEmerald);
      float coreFloor = (ch == 0) ? floorCol.r : ((ch == 1) ? floorCol.g : floorCol.b);
      lightOut += throughput * coreFloor * exp(-totalDist * absorbCoeff * 0.30);
      return lightOut;
    }

    vec3 acesToneMap(vec3 x) {
      const float a = 2.51;
      const float b = 0.03;
      const float c = 2.43;
      const float d = 0.59;
      const float e = 0.14;
      return clamp((x * (a * x + b)) / (x * (c * x + d) + e), 0.0, 1.0);
    }

    void main() {
      vec3 Nworld = normalize(vWorldNormal);
      vec3 Nlocal = normalize(vLocalNormal);
      vec3 Vworld = normalize(cameraPosition - vWorldPos);
      vec3 Iworld = -Vworld;

      mat3 localFromWorld = transpose(uWorldFromLocal);
      vec3 Ilocal = normalize(localFromWorld * Iworld);

      if (dot(Nlocal, -Ilocal) < 0.0) {
        Nlocal = -Nlocal;
        Nworld = -Nworld;
      }

      float cosTheta = clamp(dot(Nworld, Vworld), 0.0, 1.0);
      // True dielectric corundum Fresnel (IOR 1.77 -> F0 = 0.077): glassy mirror polish, zero metallic haze!
      float F = fresnelSchlick(cosTheta, 0.077);

      vec3 Rworld = reflect(Iworld, Nworld);
      vec3 extRefl = sampleExternalMirrorEnv(Rworld);

      // Beer-Lambert mineral absorption: crystal-clear royal sapphire -> pure vivid emerald on #how
      vec3 sapAbsorb = vec3(4.35, 1.80, 0.10);
      vec3 emAbsorb = vec3(4.05, 0.16, 2.00);
      vec3 absorb = mix(sapAbsorb, emAbsorb, uEmerald) * (1.0 - uConsolidate * 0.55);
      vec3 startP = vLocalPos - Nlocal * 0.002;

      // Authentic prismatic RGB dispersion through flat crystal planes -> crisp internal fire!
      vec3 rR = refract(Ilocal, Nlocal, 1.0 / 1.742);
      vec3 rG = refract(Ilocal, Nlocal, 1.0 / 1.770);
      vec3 rB = refract(Ilocal, Nlocal, 1.0 / 1.804);

      vec3 internalFire = vec3(
        traceChannel(startP, rR, 1.742, absorb.r, 0),
        traceChannel(startP, rG, 1.770, absorb.g, 1),
        traceChannel(startP, rB, 1.804, absorb.b, 2)
      );

      // Volumetric 3D organic neural circuitry refracted INSIDE the crystal (4 interior parallax depths)
      float firstSpan = findExitDistance(startP, rG);
      vec2 neuralAccum = vec2(0.0);
      neuralAccum += evalOrganicNeuralWeb(startP + rG * (firstSpan * 0.18), uTime) * 0.34;
      neuralAccum += evalOrganicNeuralWeb(startP + rG * (firstSpan * 0.40), uTime) * 0.30;
      neuralAccum += evalOrganicNeuralWeb(startP + rG * (firstSpan * 0.62), uTime) * 0.22;
      neuralAccum += evalOrganicNeuralWeb(startP + rG * (firstSpan * 0.84), uTime) * 0.14;

      // Whisper-faint resting dendritic mesh + lively simultaneous traveling cyan-white neural pulses
      vec3 traceCol = mix(vec3(0.24, 0.82, 1.00), vec3(0.42, 1.00, 0.72), uEmerald);
      vec3 sparkCol = mix(vec3(0.76, 0.97, 1.00), vec3(0.82, 1.00, 0.90), uEmerald);

      float faintBase = neuralAccum.x * (0.048 + uConsolidate * 0.72);
      float activePulses = neuralAccum.y * (0.68 + uConsolidate * 1.65);
      vec3 neuralLight = traceCol * faintBase + sparkCol * activePulses;

      // Combine razor-flat internal optics + neural signals + click consolidation cyan flare
      internalFire *= (1.20 + uBoost * 0.22);
      internalFire += neuralLight;

      // Brief, intense electric cyan consolidation glow radiating from the crystal core on click ONLY
      vec3 intenseCyan = vec3(0.02, 0.92, 1.65) * uConsolidate * (0.95 + 0.95 * pow(1.0 - cosTheta, 1.8));
      internalFire += intenseCyan;

      vec3 deepGlow = mix(vec3(0.0, 0.025, 0.14), vec3(0.0, 0.12, 0.05), uEmerald);
      internalFire += deepGlow * 0.22;

      // Physical dielectric energy conservation: crisp flat mirror reflection layered cleanly over clear crystal!
      // Zero rounded bevel glow, zero resting rim aura!
      vec3 hdr = internalFire * (1.0 - F * 0.78) + extRefl * F;
      vec3 clickRim = mix(vec3(0.18, 0.80, 1.35), vec3(0.18, 1.18, 0.76), uEmerald);
      hdr += clickRim * pow(1.0 - cosTheta, 4.2) * (uConsolidate * 1.45);

      vec3 srgb = pow(acesToneMap(hdr * 0.98), vec3(1.0 / 2.2));
      gl_FragColor = vec4(srgb, 1.0);
    }
  `;

  return new THREE.ShaderMaterial({
    uniforms: {
      uPlanes: { value: planes },
      uKeyDir: { value: new THREE.Vector3(-0.46, 0.62, 0.64).normalize() },
      uTime: { value: 0.0 },
      uBoost: { value: 0.0 },
      uConsolidate: { value: 0.0 },
      uEmerald: { value: 0.0 },
      uWorldFromLocal: { value: new THREE.Matrix3() },
    },
    vertexShader,
    fragmentShader,
    side: THREE.FrontSide,
    transparent: false,
  });
}

// ===========================================================================
// 2. INFINITE, STATIONARY 45° ORTHOGONAL BLOCK-PILLAR FLOOR (SLIMMER CRACKS)
// ===========================================================================

function createPillarGeometry(size = 0.804, height = 1.65, bevel = 0.015) {
  const half = size * 0.5 - bevel;
  const shape = new THREE.Shape();
  shape.moveTo(-half, -half);
  shape.lineTo(half, -half);
  shape.lineTo(half, half);
  shape.lineTo(-half, half);
  shape.closePath();

  const geo = new THREE.ExtrudeGeometry(shape, {
    depth: height,
    bevelEnabled: true,
    bevelThickness: bevel,
    bevelSize: bevel,
    bevelSegments: 2,
  });
  geo.rotateX(Math.PI * 0.5);
  geo.translate(0, -bevel, 0);
  geo.computeVertexNormals();
  return geo;
}

function createPillarShaderMaterial() {
  return new THREE.ShaderMaterial({
    uniforms: {
      uFogColor: { value: new THREE.Vector3(...FOG_RGB) },
      uFogNear: { value: 21.5 },
      uFogFar: { value: 36.5 },
      uFloorY: { value: FLOOR_Y },
      uSculpturePos: { value: new THREE.Vector3(0, 0, 0) },
      uConsolidate: { value: 0.0 },
      uEmerald: { value: 0.0 },
    },
    vertexShader: /* glsl */ `
      attribute float aLift;
      attribute float aGlow;

      varying vec3 vWorldPos;
      varying vec3 vWorldNormal;
      varying float vLift;
      varying float vGlow;

      void main() {
        vLift = aLift;
        vGlow = aGlow;
        vec4 worldPos = modelMatrix * instanceMatrix * vec4(position, 1.0);
        vWorldPos = worldPos.xyz;
        vWorldNormal = normalize(mat3(modelMatrix) * mat3(instanceMatrix) * normal);
        gl_Position = projectionMatrix * viewMatrix * worldPos;
      }
    `,
    fragmentShader: /* glsl */ `
      precision mediump float;

      uniform vec3 uFogColor;
      uniform float uFogNear;
      uniform float uFogFar;
      uniform float uFloorY;
      uniform vec3 uSculpturePos;
      uniform float uConsolidate;
      uniform float uEmerald;

      varying vec3 vWorldPos;
      varying vec3 vWorldNormal;
      varying float vLift;
      varying float vGlow;

      void main() {
        vec3 N = normalize(vWorldNormal);
        vec3 keyDir = normalize(vec3(-0.55, 0.82, 0.45));
        float ndl = max(dot(N, keyDir), 0.0);

        vec3 topCol = vec3(0.958, 0.970, 0.984);
        vec3 sideCol = vec3(0.884, 0.912, 0.946);
        float isTop = smoothstep(0.68, 0.96, N.y);
        vec3 base = mix(sideCol, topCol, isTop);
        base *= (0.87 + 0.14 * ndl);

        float bevelMask = smoothstep(0.16, 0.72, N.y) * (1.0 - smoothstep(0.88, 0.98, N.y));
        base += vec3(0.045, 0.06, 0.075) * bevelMask;

        // Soft studio occlusion shadow + blue/cyan/emerald caustic pool directly under the monumental gem
        vec2 dSh = vWorldPos.xz - (uSculpturePos.xz + vec2(0.46, -0.24));
        float sculpShadow = exp(-dot(dSh, dSh) * 0.46) * 0.12 * isTop;
        base -= vec3(0.08, 0.055, 0.02) * sculpShadow;

        vec2 dCa = vWorldPos.xz - uSculpturePos.xz;
        vec3 causticTint = mix(vec3(0.04, 0.58, 0.98), vec3(0.04, 0.84, 0.52), uEmerald);
        causticTint = mix(causticTint, vec3(0.06, 0.92, 1.00), uConsolidate * 0.85);
        float causticSpread = 0.55 - uConsolidate * 0.22;
        float sculpCaustic = exp(-dot(dCa, dCa) * causticSpread) * (0.15 + uConsolidate * 0.42) * isTop;
        base += causticTint * sculpCaustic;

        // Subtle cyan-blue light leaking upward out of the slim vertical cracks when blocks lift
        float sideFactor = 1.0 - smoothstep(0.32, 0.72, N.y);
        float seamProximity = exp(-max(0.0, vWorldPos.y - (uFloorY - 0.03)) * 6.5);
        float crackStrength = clamp(0.06 + vLift * 2.4 + vGlow * 1.4, 0.04, 1.25);
        vec3 cyanGlow = mix(vec3(0.02, 0.76, 1.00), vec3(0.06, 0.88, 0.58), uEmerald * 0.55);
        vec3 cobaltGlow = mix(vec3(0.08, 0.46, 0.96), vec3(0.04, 0.64, 0.44), uEmerald * 0.55);
        base += mix(cobaltGlow, cyanGlow, seamProximity) * sideFactor * seamProximity * crackStrength * 0.58;

        base += cyanGlow * bevelMask * clamp(vLift * 0.55 + vGlow * 0.45, 0.0, 0.30) * 0.38;

        float camDist = length(cameraPosition - vWorldPos);
        float fogFactor = smoothstep(uFogNear, uFogFar, camDist);
        gl_FragColor = vec4(mix(base, uFogColor, fogFactor), 1.0);
      }
    `,
  });
}

function createInfiniteFloorExtensionMaterial(step) {
  return new THREE.ShaderMaterial({
    uniforms: {
      uFogColor: { value: new THREE.Vector3(...FOG_RGB) },
      uFogNear: { value: 21.0 },
      uFogFar: { value: 36.0 },
      uStep: { value: step },
      uHoverXZ: { value: new THREE.Vector2(99, 99) },
      uHoverActive: { value: 0.0 },
      uWaveOrigin: { value: new THREE.Vector2(0, 0) },
      uWaveRadius: { value: -10.0 },
      uWaveStrength: { value: 0.0 },
      uEmerald: { value: 0.0 },
      uTime: { value: 0.0 },
    },
    vertexShader: /* glsl */ `
      varying vec3 vWorldPos;
      varying vec3 vLocalPos;
      void main() {
        vLocalPos = position;
        vec4 wp = modelMatrix * vec4(position, 1.0);
        vWorldPos = wp.xyz;
        gl_Position = projectionMatrix * viewMatrix * wp;
      }
    `,
    fragmentShader: /* glsl */ `
      precision mediump float;

      uniform vec3 uFogColor;
      uniform float uFogNear;
      uniform float uFogFar;
      uniform float uStep;
      uniform vec2 uHoverXZ;
      uniform float uHoverActive;
      uniform vec2 uWaveOrigin;
      uniform float uWaveRadius;
      uniform float uWaveStrength;
      uniform float uEmerald;
      uniform float uTime;

      varying vec3 vWorldPos;
      varying vec3 vLocalPos;

      void main() {
        vec2 gPos = vec2(vLocalPos.x, -vLocalPos.y);
        vec2 cell = abs(fract(gPos / uStep + 0.5) - 0.5) * uStep;
        float distEdge = min(cell.x, cell.y);
        float isCrack = 1.0 - smoothstep(0.008, 0.020, distEdge);

        float breath = 0.5 + 0.5 * sin(vWorldPos.x * 0.42 + uTime * 0.48) * cos(vWorldPos.z * 0.45 - uTime * 0.38);
        float dH = length(vWorldPos.xz - uHoverXZ);
        float hoverBloom = exp(-dH * dH * 0.42) * uHoverActive * 0.90;
        float dW = length(vWorldPos.xz - uWaveOrigin);
        float waveRing = exp(-pow(dW - uWaveRadius, 2.0) * 0.85) * uWaveStrength * 1.05;

        vec3 tileCol = vec3(0.946, 0.960, 0.976);
        vec3 calmSeam = vec3(0.84, 0.90, 0.95);
        vec3 glowCyan = mix(vec3(0.04, 0.74, 0.99), vec3(0.06, 0.84, 0.56), uEmerald * 0.5);
        float energy = clamp(breath * 0.22 + hoverBloom + waveRing, 0.0, 1.25);
        vec3 seamCol = mix(calmSeam, glowCyan, clamp(energy * 0.80, 0.0, 0.95));

        float activePatch = step(abs(vLocalPos.x), 13.5) * step(abs(vLocalPos.y), 13.5);
        vec3 col = mix(mix(tileCol, seamCol, isCrack * 0.85), seamCol, activePatch);

        float camDist = length(cameraPosition - vWorldPos);
        float fogFactor = smoothstep(uFogNear, uFogFar, camDist);
        gl_FragColor = vec4(mix(col, uFogColor, fogFactor), 1.0);
      }
    `,
  });
}

// ===========================================================================
// 3. MAIN SCENE ORCHESTRATOR
// ===========================================================================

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
  renderer.toneMappingExposure = 1.06;
  renderer.outputColorSpace = THREE.SRGBColorSpace;

  const scene = new THREE.Scene();
  scene.background = buildStudioBackdropTexture();

  // Near-orthographic 16° telephoto lens: crisp parallel orthogonal blocks & zero gem distortion
  const camera = new THREE.PerspectiveCamera(16, window.innerWidth / window.innerHeight, 0.5, 160);
  camera.position.set(0, 4.35, 23.2);
  camera.lookAt(0, -0.34, 0);

  // =========================================================================
  // A. INFINITE, STATIONARY 45° ORTHOGONAL ARCHITECTURAL BLOCK-PILLAR FLOOR
  // =========================================================================
  const floorGroup = new THREE.Group();
  floorGroup.rotation.y = Math.PI * 0.25;
  scene.add(floorGroup);

  const COLS = 32;
  const ROWS = 32;
  const STEP = 0.82;
  const PILLAR_COUNT = COLS * ROWS;

  const infiniteBedMat = createInfiniteFloorExtensionMaterial(STEP);
  const infiniteBed = new THREE.Mesh(new THREE.PlaneGeometry(180, 180), infiniteBedMat);
  infiniteBed.rotation.x = -Math.PI / 2;
  infiniteBed.position.set(0, FLOOR_Y - 0.03, 0);
  floorGroup.add(infiniteBed);

  // 1,024 beveled matte alabaster pillars with razor-slim 0.016 hairline cracks
  const pillarGeo = createPillarGeometry(0.804, 1.65, 0.015);
  const aLiftArr = new Float32Array(PILLAR_COUNT);
  const aGlowArr = new Float32Array(PILLAR_COUNT);
  pillarGeo.setAttribute('aLift', new THREE.InstancedBufferAttribute(aLiftArr, 1));
  pillarGeo.setAttribute('aGlow', new THREE.InstancedBufferAttribute(aGlowArr, 1));

  const pillarMat = createPillarShaderMaterial();
  const pillarsMesh = new THREE.InstancedMesh(pillarGeo, pillarMat, PILLAR_COUNT);
  pillarsMesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
  floorGroup.add(pillarsMesh);

  const pillarBase = [];
  const pillarCurrentLift = new Float32Array(PILLAR_COUNT);
  const pillarCurrentGlow = new Float32Array(PILLAR_COUNT);
  for (let r = 0; r < ROWS; r++) {
    for (let c = 0; c < COLS; c++) {
      const gx = (c - (COLS - 1) * 0.5) * STEP;
      const gz = (r - (ROWS - 1) * 0.5) * STEP;
      const wx = gx * Math.SQRT1_2 + gz * Math.SQRT1_2;
      const wz = -gx * Math.SQRT1_2 + gz * Math.SQRT1_2;
      pillarBase.push({
        gx,
        gz,
        wx,
        wz,
        phase: (c * 0.57 + r * 0.73) + Math.sin(c * 1.1 + r * 0.85) * 0.65,
        freq: 0.44 + ((c * 7 + r * 11) % 5) * 0.06,
      });
    }
  }
  const dummyObj = new THREE.Object3D();

  // =========================================================================
  // B. MONUMENTAL STANDALONE RAYTRACED SAPPHIRE WITH INTERNAL NEURAL CIRCUITRY
  // =========================================================================
  const root = new THREE.Group();
  scene.add(root);

  const planes = createMasterBrilliantSapphirePlanes();
  const sapphireGeo = buildConvexGeometryFromPlanes(planes);
  const sapphireMat = createRaytracedSapphireMaterial(planes);
  const sapphireMesh = new THREE.Mesh(sapphireGeo, sapphireMat);

  const gemGroup = new THREE.Group();
  gemGroup.rotation.z = 0.0;
  gemGroup.add(sapphireMesh);
  root.add(gemGroup);

  // =========================================================================
  // REACTIVE STATE: GEM CLICK CONSOLIDATION SPIN + FLOOR HOVER & CALM RIPPLES
  // =========================================================================
  const raycaster = new THREE.Raycaster();
  const pointerNDC = new THREE.Vector2(99, 99);
  const floorPlaneMath = new THREE.Plane(new THREE.Vector3(0, 1, 0), -FLOOR_Y);
  const hoverFloorPt = new THREE.Vector3(99, FLOOR_Y, 99);
  const frustum = { halfW: 5.0, halfH: 3.1 };
  const clickWaves = [];

  const state = {
    scrollProgress: 0,
    heroExit: 0,
    stageMode: 'auto',
    pointerX: 0,
    pointerY: 0,
    targetPointerX: 0,
    targetPointerY: 0,
    pointerActive: false,
    dragRotY: 0,
    dragRotX: 0,
    velY: 0,
    velX: 0,
    dragging: false,
    downX: 0,
    downY: 0,
    downHitGem: false,
    lastClientX: 0,
    lastClientY: 0,
    hoveringGem: false,
    hoverBlend: 0,
    // Click-to-consolidate episode burst: intense cyan glow + slow underdamped 360° spin with physical recoil!
    consolidateFlashStart: -100,
    consolidateGlow: 0,
    consolidateSpin: 0,
    consolidateSpinVel: 0,
    consolidateSpinTarget: 0,
    recoilTilt: 0,
    recoilTiltVel: 0,
    // Scroll-driven emerald crystal state across the entire #how section (fades smoothly back to sapphire on exit)
    howEmerald: 0,
    emeraldBlend: 0,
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
    const dist = isMobile() ? 21.0 : 23.2;
    camera.position.set(0, isMobile() ? 3.5 : 4.35, dist);
    camera.lookAt(0, isMobile() ? -0.24 : -0.34, 0);
    camera.updateProjectionMatrix();

    frustum.halfH = Math.tan(THREE.MathUtils.degToRad(camera.fov * 0.5)) * dist;
    frustum.halfW = frustum.halfH * camera.aspect;

    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(w, h, false);
  }
  updateRendererSize();
  window.addEventListener('resize', updateRendererSize);

  function spawnFloorClickWave(clientX, clientY) {
    const nowSec = (performance.now() - startTime) * 0.001;
    let ox = cur.x;
    let oz = 0.0;
    if (typeof clientX === 'number' && typeof clientY === 'number') {
      const ndc = new THREE.Vector2(
        (clientX / window.innerWidth) * 2 - 1,
        -((clientY / window.innerHeight) * 2 - 1)
      );
      raycaster.setFromCamera(ndc, camera);
      const hit = new THREE.Vector3();
      if (raycaster.ray.intersectPlane(floorPlaneMath, hit)) {
        ox = clamp(hit.x, -12.0, 12.0);
        oz = clamp(hit.z, -12.0, 12.0);
      }
    }
    clickWaves.push({ x: ox, z: oz, startTime: nowSec });
    if (clickWaves.length > 4) clickWaves.shift();
  }

  function triggerGemConsolidation() {
    const nowSec = (performance.now() - startTime) * 0.001;
    state.consolidateFlashStart = nowSec;
    if (!reducedMotion) {
      state.consolidateSpinTarget += Math.PI * 2;
      // Subtle counter-kick & axial recoil impulse for heavy weighted crystal feel
      state.consolidateSpinVel -= 0.55;
      state.recoilTiltVel += 1.15;
    }
    spawnFloorClickWave(null, null);
    if (onInteract) onInteract();
  }

  window.addEventListener('pointermove', (e) => {
    const nx = (e.clientX / window.innerWidth) * 2 - 1;
    const ny = (e.clientY / window.innerHeight) * 2 - 1;
    state.targetPointerX = clamp(nx, -1, 1);
    state.targetPointerY = clamp(ny, -1, 1);
    state.pointerActive = true;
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

  window.addEventListener('pointerleave', () => {
    state.pointerActive = false;
  });

  window.addEventListener('pointerdown', (e) => {
    const tag = (e.target && e.target.tagName) || '';
    if (['A', 'BUTTON', 'INPUT', 'CODE', 'PRE'].includes(tag)) return;
    if (e.target && e.target.closest && e.target.closest('a, button, .interactive-panel, .chapter-rail')) return;

    const ndc = new THREE.Vector2(
      (e.clientX / window.innerWidth) * 2 - 1,
      -((e.clientY / window.innerHeight) * 2 - 1)
    );
    raycaster.setFromCamera(ndc, camera);
    const hitGem = raycaster.intersectObject(sapphireMesh, false).length > 0;

    state.downX = e.clientX;
    state.downY = e.clientY;
    state.downHitGem = hitGem;
    state.dragging = true;
    state.lastClientX = e.clientX;
    state.lastClientY = e.clientY;
    document.body.classList.add('is-dragging-3d');

    // If clicking the floor (not the gem), send a calm outward circular floor wave immediately
    if (!hitGem) {
      spawnFloorClickWave(e.clientX, e.clientY);
    }
  });

  window.addEventListener('pointerup', (e) => {
    if (state.dragging) {
      const moved = Math.hypot(e.clientX - state.downX, e.clientY - state.downY);
      // Clean click on the gemstone (not a drag) -> consolidate episode: intense cyan glow + smooth 360° spin!
      if (state.downHitGem && moved < 8) {
        triggerGemConsolidation();
      }
    }
    state.dragging = false;
    state.downHitGem = false;
    document.body.classList.remove('is-dragging-3d');
  });

  /** Monumental standalone gem poses (way bigger & proudly framed, frustum-locked to avoid text overlaps) */
  function computePose() {
    const mobile = isMobile();
    const hw = frustum.halfW;
    const colX = mobile ? 0 : hw * 0.50;
    // Monumental standalone scale (way bigger than before!) clamped safely inside each 48% column
    const maxColScale = mobile ? 1.85 : clamp((hw * 0.36) / 0.56, 1.85, 2.48);
    const heroScale = mobile ? 1.92 : clamp((frustum.halfH * 0.56) / 0.62, 1.82, 2.22);

    const p = clamp(state.scrollProgress, 0, 1);
    const hOut = smoothstep(state.heroExit);

    let x = 0;
    let rotY = 0.32;
    let rotX = 0.06;
    let scale = heroScale;
    let boost = 0.0;

    if (p < 0.36) {
      const u = smoothstep(clamp(p / 0.36, 0, 1));
      x = lerp(0, colX, hOut);
      scale = lerp(heroScale, maxColScale, hOut);
      rotY = lerp(0.32, -0.34, u);
      rotX = lerp(0.06, 0.12, u);
    } else if (p < 0.72) {
      const u = smoothstep(clamp((p - 0.36) / 0.24, 0, 1));
      x = lerp(colX, -colX, u);
      scale = maxColScale * 1.04;
      rotY = lerp(-0.34, 0.42, u);
      rotX = lerp(0.12, -0.04, u);
      boost = lerp(0.0, 0.24, u);
    } else {
      const u = smoothstep(clamp((p - 0.72) / 0.22, 0, 1));
      x = lerp(-colX, colX, u);
      scale = maxColScale;
      rotY = lerp(0.42, -0.28, u);
      rotX = lerp(-0.04, 0.05, u);
      boost = lerp(0.24, 0.14, u);
    }

    if (state.stageMode === 'sleep') {
      boost = 0.52;
    } else if (state.stageMode === 'gate') {
      boost = 0.42;
    }

    return { x, scale, rotY, rotX, boost };
  }

  const cur = {
    x: 0, scale: 2.25, rotY: 0.32, rotX: 0.06, boost: 0,
  };

  const startTime = performance.now();
  let lastFrameMs = startTime;
  let rafId = 0;
  let notifiedReady = false;
  let frameCount = 0;
  const worldFromLocalMat3 = new THREE.Matrix3();
  const keyDirVec = new THREE.Vector3();

  function renderFrame(now) {
    rafId = requestAnimationFrame(renderFrame);
    const dt = clamp((now - lastFrameMs) * 0.001, 0.001, 0.05);
    lastFrameMs = now;
    const t = (now - startTime) * 0.001;
    const pose = computePose();

    const posK = reducedMotion ? 0.45 : 0.20;
    const k = reducedMotion ? 0.28 : 0.10;
    cur.x = lerp(cur.x, pose.x, posK);
    cur.scale = lerp(cur.scale, pose.scale, posK);
    cur.rotY = lerp(cur.rotY, pose.rotY, k);
    cur.rotX = lerp(cur.rotX, pose.rotX, k);
    cur.boost = lerp(cur.boost, pose.boost, k);

    state.pointerX = lerp(state.pointerX, state.targetPointerX, 0.09);
    state.pointerY = lerp(state.pointerY, state.targetPointerY, 0.09);

    if (!state.dragging) {
      // Weighted, softly damped rotational coast & gentle magnetic return
      state.velY *= Math.pow(0.94, dt * 60);
      state.velX *= Math.pow(0.94, dt * 60);
      state.dragRotY += state.velY;
      state.dragRotX = clamp(state.dragRotX + state.velX, -0.75, 0.75);
      state.dragRotY = lerp(state.dragRotY, 0, 1 - Math.pow(0.988, dt * 60));
      state.dragRotX = lerp(state.dragRotX, 0, 1 - Math.pow(0.988, dt * 60));
    }

    // Slower, weighted 2nd-order underdamped torsional spring (ζ ≈ 0.54) for graceful spin + mechanical recoil!
    if (reducedMotion) {
      state.consolidateSpin = state.consolidateSpinTarget;
      state.consolidateSpinVel = 0;
      state.recoilTilt = 0;
      state.recoilTiltVel = 0;
    } else {
      const spinStiff = 10.8;
      const spinDamp = 3.55;
      const spinAcc = (state.consolidateSpinTarget - state.consolidateSpin) * spinStiff - state.consolidateSpinVel * spinDamp;
      state.consolidateSpinVel += spinAcc * dt;
      state.consolidateSpin += state.consolidateSpinVel * dt;

      const tiltAcc = -state.recoilTilt * 22.0 - state.recoilTiltVel * 4.4;
      state.recoilTiltVel += tiltAcc * dt;
      state.recoilTilt += state.recoilTiltVel * dt;
    }

    // Brief, intense electric-cyan consolidation glow envelope (0.09s flash up -> 0.95s smooth decay)
    const cAge = t - state.consolidateFlashStart;
    let cTarget = 0.0;
    if (cAge >= 0 && cAge < 1.15) {
      if (cAge < 0.09) {
        cTarget = smoothstep(cAge / 0.09);
      } else {
        cTarget = Math.pow(1.0 - clamp((cAge - 0.09) / 1.06, 0, 1), 2.1);
      }
    }
    state.consolidateGlow = lerp(state.consolidateGlow, cTarget, 0.35);

    // Smooth emerald transition across all of #how, fading gracefully back to royal sapphire during exit transition
    state.emeraldBlend = lerp(state.emeraldBlend, state.howEmerald, 1 - Math.pow(0.90, dt * 60));

    frameCount++;
    if (state.pointerActive) {
      raycaster.setFromCamera(pointerNDC, camera);
      raycaster.ray.intersectPlane(floorPlaneMath, hoverFloorPt);
      if (frameCount % 3 === 0 && !isMobile()) {
        const hits = raycaster.intersectObject(sapphireMesh, false);
        state.hoveringGem = hits.length > 0;
        document.body.classList.toggle('is-hovering-gem', state.hoveringGem);
      }
    } else {
      hoverFloorPt.set(99, FLOOR_Y, 99);
      state.hoveringGem = false;
    }
    state.hoverBlend = lerp(state.hoverBlend, state.hoveringGem ? 1 : 0, 0.10);

    // Float the monumental sapphire cleanly high above the lowered floor (guaranteed >= 0.45 unit clearance at all rotations!)
    const floatBob = reducedMotion ? 0 : Math.sin(t * 0.85) * 0.065;
    const minSafeCenterY = FLOOR_Y + 0.76 * cur.scale + 0.52;
    const centerY = Math.max(minSafeCenterY, 0.04) + floatBob;
    root.position.set(cur.x, centerY, 0);
    root.scale.setScalar(cur.scale * (1.0 + state.hoverBlend * 0.03 + state.consolidateGlow * 0.045));

    // Gentle living idle rotation + interactive pointer parallax + drag + weighted spring-damped recoil spin!
    const idleSpin = reducedMotion ? 0 : t * (state.stageMode === 'sleep' ? 0.28 : 0.10);
    root.rotation.y = cur.rotY + idleSpin + state.pointerX * 0.28 + state.dragRotY + state.consolidateSpin;
    root.rotation.x = cur.rotX + state.pointerY * 0.14 + state.dragRotX + state.recoilTilt * 0.14;
    gemGroup.rotation.z = state.recoilTilt * 0.08 + (reducedMotion ? 0 : Math.sin(t * 0.45) * 0.012);

    root.updateMatrixWorld(true);
    worldFromLocalMat3.setFromMatrix4(sapphireMesh.matrixWorld);
    const e = worldFromLocalMat3.elements;
    const invS = 1 / Math.max(1e-4, Math.hypot(e[0], e[1], e[2]));
    worldFromLocalMat3.multiplyScalar(invS);
    sapphireMat.uniforms.uWorldFromLocal.value.copy(worldFromLocalMat3);

    keyDirVec.set(-0.44 + state.pointerX * 0.65, 0.58 - state.pointerY * 0.45, 0.68).normalize();
    sapphireMat.uniforms.uKeyDir.value.copy(keyDirVec);
    sapphireMat.uniforms.uTime.value = t;
    sapphireMat.uniforms.uBoost.value = cur.boost + state.hoverBlend * 0.35;
    sapphireMat.uniforms.uConsolidate.value = state.consolidateGlow;
    sapphireMat.uniforms.uEmerald.value = state.emeraldBlend;

    // =========================================================================
    // UPDATE STATIONARY INFINITE ORTHOGONAL 45° FLOOR (NO SCROLL SHIFT!)
    // =========================================================================
    while (clickWaves.length > 0 && t - clickWaves[0].startTime > 6.5) {
      clickWaves.shift();
    }

    const latestWave = clickWaves.length > 0 ? clickWaves[clickWaves.length - 1] : null;
    if (latestWave) {
      const wAge = t - latestWave.startTime;
      infiniteBedMat.uniforms.uWaveOrigin.value.set(latestWave.x, latestWave.z);
      infiniteBedMat.uniforms.uWaveRadius.value = wAge * 2.45; // Calm, weighted wave speed
      infiniteBedMat.uniforms.uWaveStrength.value = Math.exp(-wAge * 0.58);
    } else {
      infiniteBedMat.uniforms.uWaveStrength.value = 0.0;
    }
    infiniteBedMat.uniforms.uHoverXZ.value.set(hoverFloorPt.x, hoverFloorPt.z);
    infiniteBedMat.uniforms.uHoverActive.value = state.pointerActive ? 1.0 : 0.0;
    infiniteBedMat.uniforms.uEmerald.value = state.emeraldBlend;
    infiniteBedMat.uniforms.uTime.value = t;

    pillarMat.uniforms.uSculpturePos.value.set(cur.x, FLOOR_Y, 0);
    pillarMat.uniforms.uConsolidate.value = state.consolidateGlow;
    pillarMat.uniforms.uEmerald.value = state.emeraldBlend;

    const liftAttr = pillarGeo.attributes.aLift;
    const glowAttr = pillarGeo.attributes.aGlow;

    for (let i = 0; i < PILLAR_COUNT; i++) {
      const b = pillarBase[i];

      // Slow organic architectural breathing pulse
      const slowWave = reducedMotion
        ? 0.02
        : (Math.sin(t * b.freq + b.phase) * 0.5 + 0.5) * 0.10 *
          (0.65 + 0.35 * Math.sin(b.wx * 0.35 - b.wz * 0.32 + t * 0.28));

      let targetLift = slowWave;
      let targetGlow = slowWave * 1.3;
      let springK = 0.042; // Calm slow ambient drift

      // Lift slightly more quickly when cursor hovers above pillars
      if (state.pointerActive) {
        const dH = Math.hypot(b.wx - hoverFloorPt.x, b.wz - hoverFloorPt.z);
        if (dH < 2.5) {
          const hEnv = Math.exp(-(dH * dH) / 1.85);
          targetLift += hEnv * 0.19;
          targetGlow += hEnv * 0.85;
          springK = lerp(springK, 0.15, hEnv);
        }
      }

      // Gentle, slow, weighted circular outward ripple wave on click
      for (let w = 0; w < clickWaves.length; w++) {
        const cw = clickWaves[w];
        const age = t - cw.startTime;
        const radius = age * 2.45;
        const dist = Math.hypot(b.wx - cw.x, b.wz - cw.z);
        const ring = Math.exp(-Math.pow(dist - radius, 2.0) / 1.15) * Math.exp(-age * 0.55);
        if (ring > 0.004) {
          targetLift += ring * 0.17; // Subtle restrained architectural lift (never too high!)
          targetGlow += ring * 0.95;
          springK = Math.max(springK, 0.095); // Smooth, slow, graceful rise
        }
      }

      pillarCurrentLift[i] = lerp(pillarCurrentLift[i], targetLift, reducedMotion ? 0.3 : springK);
      pillarCurrentGlow[i] = lerp(pillarCurrentGlow[i], targetGlow, reducedMotion ? 0.3 : Math.max(springK, 0.08));

      const lift = pillarCurrentLift[i];
      dummyObj.position.set(b.gx, FLOOR_Y + lift, b.gz);
      dummyObj.scale.set(1, 1, 1);
      dummyObj.updateMatrix();
      pillarsMesh.setMatrixAt(i, dummyObj.matrix);

      aLiftArr[i] = lift;
      aGlowArr[i] = pillarCurrentGlow[i];
    }
    pillarsMesh.instanceMatrix.needsUpdate = true;
    liftAttr.needsUpdate = true;
    glowAttr.needsUpdate = true;

    renderer.render(scene, camera);

    if (!notifiedReady) {
      notifiedReady = true;
      if (onReady) onReady();
    }
  }

  rafId = requestAnimationFrame(renderFrame);

  return {
    setScrollState({ progress, heroExit, howEmerald }) {
      state.scrollProgress = clamp(progress, 0, 1);
      state.heroExit = clamp(heroExit, 0, 1);
      if (typeof howEmerald === 'number') {
        state.howEmerald = clamp(howEmerald, 0, 1);
      }
    },
    setStageMode(mode) {
      state.stageMode = mode;
      if (mode === 'sleep') {
        triggerGemConsolidation();
      } else if (mode === 'gate') {
        spawnFloorClickWave(null, null);
      }
    },
    triggerPulse() {
      triggerGemConsolidation();
    },
    dispose() {
      cancelAnimationFrame(rafId);
      renderer.dispose();
    },
  };
}
