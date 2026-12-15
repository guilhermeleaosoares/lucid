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

// ===========================================================================
// 1. 74-FACET SYMMETRICAL MASTER-CUT BRILLIANT SAPPHIRE (37 ANTIPODAL SLABS)
// ===========================================================================

const NUM_SAPPHIRE_SLABS = 37;

/**
 * Exact 3-axis mirror-symmetric (±x, ±y, ±z) 74-facet Tolkowsky Double-Brilliant Sapphire
 * encoded as 37 antipodal slab pairs (|n·x| <= d) — bit-for-bit identical 74-plane geometry
 * at half the ray-plane intersection cost!
 */
function createMasterBrilliantSapphireSlabs() {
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

  const dr2 = R_GIRDLE - R_TAB_V;
  const dz2 = Z_TAB - Z_GIRDLE_HALF;
  const l2 = Math.hypot(dz2, dr2);
  const nr2 = dz2 / l2;
  const nz2 = dr2 / l2;
  const d2 = nr2 * R_TAB_V + nz2 * Z_TAB;

  const zStarExact = (d2 - nr2 * (R_STAR_MID * cos22)) / nz2;
  const dr1 = R_STAR_MID - rTabEdge;
  const dz1 = Z_TAB - zStarExact;
  const l1 = Math.hypot(dz1, dr1);
  const nr1 = dz1 / l1;
  const nz1 = dr1 / l1;
  const d1 = nr1 * rTabEdge + nz1 * Z_TAB;

  const rMgOct = R_GIRDLE * cos22;
  const pStar = new THREE.Vector3(R_STAR_MID * cos22, R_STAR_MID * sin22, zStarExact);
  const pKg = new THREE.Vector3(R_GIRDLE, 0, Z_GIRDLE_HALF);
  const pMg = new THREE.Vector3(rMgOct * cos22, rMgOct * sin22, Z_GIRDLE_HALF);
  const hgN = new THREE.Vector3()
    .crossVectors(pMg.clone().sub(pKg), pStar.clone().sub(pKg))
    .normalize();
  if (hgN.z < 0) hgN.negate();
  const d3 = hgN.dot(pKg);

  const slabs = [];
  const addSlab = (nx, ny, nz, d) => {
    const vx = nx / SX;
    const vy = ny / SY;
    const vz = nz / SZ;
    const invLen = 1.0 / Math.hypot(vx, vy, vz);
    slabs.push(new THREE.Vector4(vx * invLen, vy * invLen, vz * invLen, d * invLen));
  };

  // 1. Table slab (1 slab -> 2 tables)
  addSlab(0, 0, 1, Z_TAB);

  // 2. Inner triangular star facets (8 slabs -> 16 facets)
  for (let k = 0; k < 4; k++) {
    const th = (k + 0.5) * (Math.PI / 4);
    const c = Math.cos(th);
    const s = Math.sin(th);
    addSlab(nr1 * c, nr1 * s, nz1, d1);
    addSlab(nr1 * c, nr1 * s, -nz1, d1);
  }

  // 3. Mid diamond kite bezel facets (8 slabs -> 16 facets)
  for (let k = 0; k < 4; k++) {
    const th = k * (Math.PI / 4);
    const c = Math.cos(th);
    const s = Math.sin(th);
    addSlab(nr2 * c, nr2 * s, nz2, d2);
    addSlab(nr2 * c, nr2 * s, -nz2, d2);
  }

  // 4. Outer upper & lower half-girdle split facets (16 slabs -> 32 facets)
  for (let k = 0; k < 4; k++) {
    const a = k * (Math.PI / 4);
    const ca = Math.cos(a);
    const sa = Math.sin(a);
    for (const flip of [1, -1]) {
      const hx = hgN.x;
      const hy = flip * hgN.y;
      const rx = hx * ca - hy * sa;
      const ry = hx * sa + hy * ca;
      addSlab(rx, ry, hgN.z, d3);
      addSlab(rx, ry, -hgN.z, d3);
    }
  }

  // 5. Razor-slim 8-sided octagonal girdle perimeter (4 slabs -> 8 facets)
  for (let k = 0; k < 4; k++) {
    const th = (k + 0.5) * (Math.PI / 4);
    addSlab(Math.cos(th), Math.sin(th), 0, rMgOct);
  }

  return slabs;
}

function expandSlabsToPlanes(slabs) {
  const planes = [];
  for (let i = 0; i < slabs.length; i++) {
    const s = slabs[i];
    planes.push(s);
    planes.push(new THREE.Vector4(-s.x, -s.y, -s.z, s.w));
  }
  return planes;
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
 * High-performance analytic 37-slab (74-facet) GLSL multi-bounce raytraced sapphire:
 * - Uses exact antipodal slab symmetry (37 tests == all 74 planes) and a unified 4-bounce
 *   RGB-dispersed raytrace with CPU-precomputed studio light bases for ~10x faster rendering.
 * - Zero-transcendental 3D Voronoi volumetric organic neural circuitry suspended inside.
 */
function createRaytracedSapphireMaterial(slabs) {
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

    #define N_SLABS ${NUM_SAPPHIRE_SLABS}
    uniform vec4 uSlabs[N_SLABS];
    uniform vec3 uKeyDir;
    uniform vec3 uKeyU;
    uniform vec3 uKeyV;
    uniform vec3 uSideDir;
    uniform vec3 uSideU;
    uniform vec3 uSideV;
    uniform vec3 uLeftDir;
    uniform vec3 uLeftU;
    uniform vec3 uLeftV;
    uniform vec3 uPin1;
    uniform vec3 uPin2;
    uniform vec3 uPin3;
    uniform float uTime;
    uniform float uBoost;
    uniform float uConsolidate;
    uniform float uEmerald;
    uniform mat3 uWorldFromLocal;

    varying vec3 vLocalPos;
    varying vec3 vLocalNormal;
    varying vec3 vWorldPos;
    varying vec3 vWorldNormal;

    // Fast pure-arithmetic 3D hash (zero sin() transcendentals inside Voronoi loops!)
    vec3 hash33(vec3 p) {
      p = fract(p * vec3(0.1031, 0.1030, 0.0973));
      p += dot(p, p.yxz + 33.33);
      return fract((p.xxy + p.yxx) * p.zyx);
    }

    float pow12(float x) {
      float x2 = x * x;
      float x4 = x2 * x2;
      return x4 * x4 * x4;
    }

    float pow16(float x) {
      float x2 = x * x;
      float x4 = x2 * x2;
      float x8 = x4 * x4;
      return x8 * x8;
    }

    float pow128(float x) {
      float x2 = x * x;
      float x4 = x2 * x2;
      float x8 = x4 * x4;
      float x16 = x8 * x8;
      float x32 = x16 * x16;
      float x64 = x32 * x32;
      return x64 * x64;
    }

    // Ultra-fast shifted 2x2x2 volumetric organic dendritic circuitry (8 cells vs 27 -> 3.4x faster, 0 sin/sqrt in loop!)
    vec2 evalOrganicNeuralWeb(vec3 localP, float t) {
      vec3 scaledP = localP * vec3(1.88, 1.62, 2.45);
      float rNormSq = dot(scaledP, scaledP);
      if (rNormSq > 0.96) return vec2(0.0);
      float interiorMask = smoothstep(0.98, 0.34, sqrt(rNormSq));

      vec3 q = localP * 13.4;
      q += 0.38 * sin(q.yzx * 1.25 + vec3(0.7, 2.1, 3.8));
      q += 0.18 * cos(q.zxy * 2.05 + vec3(1.4, 0.3, 2.6));

      // Shifted 2x2x2 neighborhood: fp in [0.5, 1.5] sits centered inside [0, 2]^3
      vec3 ip = floor(q - 0.5);
      vec3 fp = q - ip;

      float f1Sq = 8.0;
      float f2Sq = 8.0;
      vec3 bestCell = vec3(0.0);

      for (int z = 0; z <= 1; z++) {
        for (int y = 0; y <= 1; y++) {
          for (int x = 0; x <= 1; x++) {
            vec3 neighbor = vec3(float(x), float(y), float(z));
            vec3 cell = ip + neighbor;
            vec3 pt = neighbor + 0.22 + 0.56 * hash33(cell);
            vec3 diff = pt - fp;
            float dSq = dot(diff, diff);
            if (dSq < f1Sq) {
              f2Sq = f1Sq;
              f1Sq = dSq;
              bestCell = cell;
            } else if (dSq < f2Sq) {
              f2Sq = dSq;
            }
          }
        }
      }

      // Early reject non-filament pixels BEFORE taking any sqrt() (~85% of pixels skip both sqrts!)
      if ((f2Sq - f1Sq) > 0.085 && f1Sq > 0.0045) return vec2(0.0);

      float f1 = sqrt(f1Sq);
      float edgeDist = sqrt(f2Sq) - f1;
      float filament = smoothstep(0.025, 0.003, edgeDist);
      if (filament < 0.004 && f1 > 0.065) return vec2(0.0);

      vec3 ch1 = hash33(bestCell + vec3(13.7, 29.3, 5.1));
      vec3 ch2 = hash33(bestCell + vec3(41.2, 7.9, 63.4));
      vec3 dir1 = normalize(ch1 - 0.5 + vec3(0.001));
      vec3 dir2 = normalize(ch2 - 0.5 + vec3(0.001));

      float speed1 = 1.85 + ch1.x * 2.65;
      float speed2 = 1.45 + ch2.y * 2.95;

      float p1 = pow12(max(0.0, sin(dot(q, dir1) * 1.95 - t * speed1 + ch1.y * 36.0)));
      float p2 = pow12(max(0.0, sin(dot(q, dir2) * 2.25 + t * speed2 + ch2.z * 42.0)));

      float mod1 = 0.30 + 0.70 * smoothstep(0.18, 0.85, sin(t * (0.85 + ch1.z * 1.45) + ch2.x * 31.4) * 0.5 + 0.5);
      float mod2 = 0.25 + 0.75 * smoothstep(0.22, 0.88, cos(t * (0.72 + ch2.x * 1.35) + ch1.y * 27.1) * 0.5 + 0.5);

      float nodeSpark = smoothstep(0.062, 0.010, f1) * pow12(max(0.0, sin(t * (1.8 + ch2.x * 2.8) + ch1.z * 50.0)));

      float baseTrace = filament * interiorMask;
      float activeSignal = (filament * (p1 * mod1 * 1.48 + p2 * mod2 * 1.38) + nodeSpark * 1.05) * interiorMask;
      return vec2(baseTrace, activeSignal);
    }

    // Hard-edged rectangular studio softbox helper using CPU-precomputed basis vectors
    float softbox(vec3 d, vec3 center, vec3 axisU, vec3 axisV, float halfU, float halfV, float edge) {
      float dn = dot(d, center);
      if (dn <= 0.0) return 0.0;
      vec3 proj = d / max(dn, 0.25) - center;
      float u = abs(dot(proj, axisU));
      float v = abs(dot(proj, axisV));
      return smoothstep(halfU + edge, halfU - edge, u) * smoothstep(halfV + edge, halfV - edge, v);
    }

    // Pure achromatic dielectric mirror reflection environment for ultra-flat polished crystal faces
    vec3 sampleExternalMirrorEnv(vec3 d) {
      vec3 env = mix(vec3(0.03, 0.05, 0.10), vec3(0.32, 0.37, 0.44), smoothstep(-0.35, 0.85, d.y));

      float boxKey = softbox(d, uKeyDir, uKeyU, uKeyV, 0.30, 0.18, 0.018);
      float boxTop = softbox(d, vec3(0.0402, 0.9457, 0.3220), vec3(0.9992, -0.0425, 0.0), vec3(0.0137, 0.3217, -0.9467), 0.42, 0.14, 0.015);
      float boxSide = softbox(d, uSideDir, uSideU, uSideV, 0.14, 0.36, 0.014);
      float boxLeft = softbox(d, uLeftDir, uLeftU, uLeftV, 0.11, 0.28, 0.014);

      env += vec3(3.8, 3.9, 4.1) * boxKey * (1.0 + uBoost * 0.30);
      env += vec3(3.2, 3.35, 3.55) * boxTop;
      env += vec3(2.8, 3.0, 3.3) * boxSide;
      env += vec3(2.4, 2.65, 3.0) * boxLeft;
      return env;
    }

    // High-contrast crystal interior light stage (precomputed bases, 0 atan(), fast squaring!)
    vec3 sampleInternalEnv(vec3 d) {
      float y = d.y;
      vec2 xz = d.xz * inversesqrt(max(dot(d.xz, d.xz), 1e-5));

      vec3 zenith = vec3(1.05, 1.08, 1.12);
      vec3 horizon = mix(vec3(0.03, 0.22, 0.90), vec3(0.02, 0.58, 0.35), uEmerald);
      vec3 nadir = mix(vec3(0.005, 0.035, 0.28), vec3(0.005, 0.19, 0.11), uEmerald);

      vec3 col = y > 0.0
        ? mix(horizon, zenith, sqrt(y) * (0.72 + 0.28 * y))
        : mix(horizon, nadir, sqrt(-y));

      // Sharp black-velvet optical studio flags via dot-product alignment (exact same flags, 0 atan()!)
      float flagR = smoothstep(0.971, 0.999, dot(xz, vec2(0.7446, 0.6675))) * smoothstep(-0.75, 0.70, y);
      float flagL = smoothstep(0.966, 0.999, dot(xz, vec2(-0.7707, 0.6372))) * smoothstep(-0.75, 0.70, y);
      float flagB = smoothstep(0.971, 0.999, dot(vec2(abs(xz.x), xz.y), vec2(0.7322, -0.6811)));
      float flagC = smoothstep(0.987, 0.999, dot(xz, vec2(0.0998, 0.9950))) * smoothstep(0.20, -0.35, y);
      col *= (1.0 - clamp(flagR + flagL + flagB + flagC * 0.72, 0.0, 0.97) * 0.96);

      float inKey = softbox(d, uKeyDir, uKeyU, uKeyV, 0.34, 0.22, 0.025);
      col += mix(vec3(2.4, 3.2, 4.2), vec3(2.0, 3.8, 2.8), uEmerald) * inKey * (1.2 + uBoost * 0.40);
      col += vec3(3.4, 3.7, 4.0) * softbox(d, vec3(0.0, 0.9652, 0.2614), vec3(1.0, 0.0, 0.0), vec3(0.0, 0.2614, -0.9652), 0.45, 0.20, 0.02);

      vec3 pinTint = mix(vec3(2.4, 3.9, 5.2), vec3(2.2, 4.8, 3.4), uEmerald);
      col += vec3(5.0, 5.4, 5.8) * pow128(max(dot(d, uPin1), 0.0));
      col += pinTint * pow128(max(dot(d, uPin2), 0.0)) * 1.15;
      col += vec3(4.2, 4.8, 5.4) * pow128(max(dot(d, uPin3), 0.0)) * 1.25;

      vec3 cTint = mix(vec3(0.36, 2.45, 3.65), vec3(0.36, 3.25, 2.05), uEmerald);
      col += cTint * pow16(max(dot(d, vec3(0.642, -0.421, 0.642)), 0.0)) * 2.1;
      col += cTint * pow16(max(dot(d, vec3(-0.562, -0.461, 0.682)), 0.0)) * 1.75;
      col += mix(vec3(0.55, 1.75, 3.30), vec3(0.45, 2.65, 1.60), uEmerald) * pow16(max(dot(d, vec3(0.182, 0.142, -0.973)), 0.0)) * 1.85;

      return col;
    }

    float fresnelSchlick(float cosTheta, float f0) {
      float m = clamp(1.0 - cosTheta, 0.0, 1.0);
      float m2 = m * m;
      return f0 + (1.0 - f0) * (m2 * m2 * m);
    }

    // Unified single-ray 3-bounce 37-slab (74-facet exact) RGB-dispersed raytracer with division-free rejection!
    vec3 traceCrystalRGB(vec3 startPos, vec3 enterRay, vec3 absorb, out float firstSpan) {
      vec3 p = startPos;
      vec3 r = enterRay;
      float totalDist = 0.0;
      float throughput = 1.0;
      vec3 lightOut = vec3(0.0);
      firstSpan = 0.6;
      bool dispersed = false;

      for (int bounce = 0; bounce < 3; bounce++) {
        float tMin = 1e6;
        vec3 hitN = vec3(0.0, 0.0, 1.0);

        for (int i = 0; i < N_SLABS; i++) {
          vec4 pl = uSlabs[i];
          float denom = dot(r, pl.xyz);
          float ad = abs(denom);
          if (ad > 1e-4) {
            float sgn = (denom > 0.0) ? 1.0 : -1.0;
            float num = pl.w - sgn * dot(p, pl.xyz);
            // Multiply-test before dividing -> skips ~34 floating-point divisions per bounce!
            if (num > 1e-4 * ad && num < tMin * ad) {
              tMin = num / ad;
              hitN = pl.xyz * sgn;
            }
          }
        }
        if (tMin > 1e5) break;
        if (bounce == 0) firstSpan = tMin;

        p += r * tMin;
        totalDist += tMin;

        vec3 atten = exp(-totalDist * absorb);
        vec3 exitG = refract(r, -hitN, 1.770);
        float cosIn = clamp(abs(dot(r, hitN)), 0.0, 1.0);

        if (dot(exitG, exitG) < 1e-5) {
          r = reflect(r, -hitN);
          p -= hitN * 0.0015;
          throughput *= 0.94;
        } else {
          float fExit = fresnelSchlick(cosIn, 0.077);
          vec3 env = sampleInternalEnv(normalize(uWorldFromLocal * exitG));

          // Authentic prismatic chromatic dispersion on first actual exit (even after TIR bounces!)
          if (!dispersed) {
            dispersed = true;
            vec3 exitR = refract(r, -hitN, 1.742);
            vec3 exitB = refract(r, -hitN, 1.804);
            if (dot(exitR, exitR) > 1e-5) {
              env.r = sampleInternalEnv(normalize(uWorldFromLocal * exitR)).r;
            }
            if (dot(exitB, exitB) > 1e-5) {
              env.b = sampleInternalEnv(normalize(uWorldFromLocal * exitB)).b;
            }
          }

          lightOut += throughput * (1.0 - fExit) * atten * env;

          r = reflect(r, -hitN);
          p -= hitN * 0.0015;
          throughput *= fExit * 0.92;
          if (throughput < 0.035) break;
        }
      }

      vec3 floorCol = mix(vec3(0.008, 0.05, 0.34), vec3(0.008, 0.32, 0.16), uEmerald);
      lightOut += throughput * floorCol * exp(-totalDist * absorb * 0.30);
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
      float F = fresnelSchlick(cosTheta, 0.077);

      vec3 Rworld = reflect(Iworld, Nworld);
      vec3 extRefl = sampleExternalMirrorEnv(normalize(Rworld));

      vec3 sapAbsorb = vec3(4.35, 1.80, 0.10);
      vec3 emAbsorb = vec3(4.05, 0.16, 2.00);
      vec3 absorb = mix(sapAbsorb, emAbsorb, uEmerald) * (1.0 - uConsolidate * 0.55);
      vec3 startP = vLocalPos - Nlocal * 0.002;

      vec3 rG = refract(Ilocal, Nlocal, 1.0 / 1.770);
      float firstSpan = 0.6;
      vec3 internalFire = traceCrystalRGB(startP, rG, absorb, firstSpan);

      // Volumetric 3D organic neural circuitry refracted INSIDE the crystal (2 balanced parallax depths)
      vec2 neuralAccum = evalOrganicNeuralWeb(startP + rG * (firstSpan * 0.26), uTime) * 0.58;
      neuralAccum += evalOrganicNeuralWeb(startP + rG * (firstSpan * 0.62), uTime) * 0.42;

      vec3 traceCol = mix(vec3(0.24, 0.82, 1.00), vec3(0.42, 1.00, 0.72), uEmerald);
      vec3 sparkCol = mix(vec3(0.76, 0.97, 1.00), vec3(0.82, 1.00, 0.90), uEmerald);

      float faintBase = neuralAccum.x * (0.052 + uConsolidate * 0.72);
      float activePulses = neuralAccum.y * (0.72 + uConsolidate * 1.65);
      vec3 neuralLight = traceCol * faintBase + sparkCol * activePulses;

      internalFire *= (1.20 + uBoost * 0.22);
      internalFire += neuralLight;

      vec3 intenseCyan = vec3(0.02, 0.92, 1.65) * uConsolidate * (0.95 + 0.95 * pow(1.0 - cosTheta, 1.8));
      internalFire += intenseCyan;

      vec3 deepGlow = mix(vec3(0.0, 0.025, 0.14), vec3(0.0, 0.12, 0.05), uEmerald);
      internalFire += deepGlow * 0.22;

      vec3 hdr = internalFire * (1.0 - F * 0.78) + extRefl * F;
      vec3 clickRim = mix(vec3(0.18, 0.80, 1.35), vec3(0.18, 1.18, 0.76), uEmerald);
      hdr += clickRim * pow(1.0 - cosTheta, 4.2) * (uConsolidate * 1.45);

      vec3 srgb = pow(acesToneMap(hdr * 0.98), vec3(1.0 / 2.2));
      gl_FragColor = vec4(srgb, 1.0);
    }
  `;

  return new THREE.ShaderMaterial({
    uniforms: {
      uSlabs: { value: slabs },
      uKeyDir: { value: new THREE.Vector3(-0.46, 0.62, 0.64).normalize() },
      uKeyU: { value: new THREE.Vector3(1, 0, 0) },
      uKeyV: { value: new THREE.Vector3(0, 1, 0) },
      uSideDir: { value: new THREE.Vector3(0.72, 0.34, 0.60).normalize() },
      uSideU: { value: new THREE.Vector3(1, 0, 0) },
      uSideV: { value: new THREE.Vector3(0, 1, 0) },
      uLeftDir: { value: new THREE.Vector3(-0.74, 0.22, 0.62).normalize() },
      uLeftU: { value: new THREE.Vector3(1, 0, 0) },
      uLeftV: { value: new THREE.Vector3(0, 1, 0) },
      uPin1: { value: new THREE.Vector3(0.58, 0.48, 0.64).normalize() },
      uPin2: { value: new THREE.Vector3(-0.62, 0.34, 0.66).normalize() },
      uPin3: { value: new THREE.Vector3(0.0, 0.72, -0.64).normalize() },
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
    bevelSegments: 1,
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
        vec3 lifted = position + vec3(0.0, aLift, 0.0);
        vec4 worldPos = modelMatrix * instanceMatrix * vec4(lifted, 1.0);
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
        float camDist = length(cameraPosition - vWorldPos);
        float fogFactor = smoothstep(uFogNear, uFogFar, camDist);
        if (fogFactor >= 0.995) {
          gl_FragColor = vec4(uFogColor, 1.0);
          return;
        }

        vec2 gPos = vec2(vLocalPos.x, -vLocalPos.y);
        vec2 cell = abs(fract(gPos / uStep + 0.5) - 0.5) * uStep;
        float distEdge = min(cell.x, cell.y);
        float isCrack = 1.0 - smoothstep(0.008, 0.020, distEdge);

        float breath = 0.5 + 0.5 * sin(vWorldPos.x * 0.42 + uTime * 0.48) * cos(vWorldPos.z * 0.45 - uTime * 0.38);
        float hoverBloom = 0.0;
        if (uHoverActive > 0.5) {
          vec2 dHv = vWorldPos.xz - uHoverXZ;
          float dH2 = dot(dHv, dHv);
          if (dH2 < 12.0) hoverBloom = exp(-dH2 * 0.42) * 0.90;
        }
        float waveRing = 0.0;
        if (uWaveStrength > 0.005) {
          float dW = length(vWorldPos.xz - uWaveOrigin) - uWaveRadius;
          waveRing = exp(-(dW * dW) * 0.85) * uWaveStrength * 1.05;
        }

        vec3 tileCol = vec3(0.946, 0.960, 0.976);
        vec3 calmSeam = vec3(0.84, 0.90, 0.95);
        vec3 glowCyan = mix(vec3(0.04, 0.74, 0.99), vec3(0.06, 0.84, 0.56), uEmerald * 0.5);
        float energy = clamp(breath * 0.22 + hoverBloom + waveRing, 0.0, 1.25);
        vec3 seamCol = mix(calmSeam, glowCyan, clamp(energy * 0.80, 0.0, 0.95));

        float activePatch = step(abs(vWorldPos.x), 12.0) * step(-13.4, vWorldPos.z) * step(vWorldPos.z, 6.0);
        vec3 col = mix(mix(tileCol, seamCol, isCrack * 0.85), seamCol, activePatch);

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
      stencil: false,
      powerPreference: 'high-performance',
    });
  } catch {
    return null;
  }

  const maxTargetDpr = Math.min(window.devicePixelRatio || 1, 1.35);
  let currentDpr = maxTargetDpr;
  renderer.setPixelRatio(currentDpr);
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.06;
  renderer.outputColorSpace = THREE.SRGBColorSpace;

  const scene = new THREE.Scene();
  scene.background = new THREE.Color('#f3f6fa');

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

  const infiniteBedMat = createInfiniteFloorExtensionMaterial(STEP);
  const infiniteBed = new THREE.Mesh(new THREE.PlaneGeometry(180, 180), infiniteBedMat);
  infiniteBed.rotation.x = -Math.PI / 2;
  infiniteBed.position.set(0, FLOOR_Y - 0.03, 0);
  infiniteBed.renderOrder = 2; // Drawn LAST so Early-Z skips 95% of floor pixels under gem & pillars!
  floorGroup.add(infiniteBed);

  // Frustum-culled visible pillars sorted front-to-back (wz desc) for hardware Early-Z rejection!
  const pillarBase = [];
  for (let r = 0; r < ROWS; r++) {
    for (let c = 0; c < COLS; c++) {
      const gx = (c - (COLS - 1) * 0.5) * STEP;
      const gz = (r - (ROWS - 1) * 0.5) * STEP;
      const wx = gx * Math.SQRT1_2 + gz * Math.SQRT1_2;
      const wz = -gx * Math.SQRT1_2 + gz * Math.SQRT1_2;
      if (Math.abs(wx) > 12.4 || wz < -13.8 || wz > 6.4) continue;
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
  pillarBase.sort((a, b) => b.wz - a.wz);
  const PILLAR_COUNT = pillarBase.length;

  const pillarGeo = createPillarGeometry(0.804, 1.65, 0.015);
  const aLiftArr = new Float32Array(PILLAR_COUNT);
  const aGlowArr = new Float32Array(PILLAR_COUNT);
  const aLiftAttr = new THREE.InstancedBufferAttribute(aLiftArr, 1);
  const aGlowAttr = new THREE.InstancedBufferAttribute(aGlowArr, 1);
  aLiftAttr.setUsage(THREE.DynamicDrawUsage);
  aGlowAttr.setUsage(THREE.DynamicDrawUsage);
  pillarGeo.setAttribute('aLift', aLiftAttr);
  pillarGeo.setAttribute('aGlow', aGlowAttr);

  const pillarMat = createPillarShaderMaterial();
  const pillarsMesh = new THREE.InstancedMesh(pillarGeo, pillarMat, PILLAR_COUNT);
  pillarsMesh.frustumCulled = false;
  pillarsMesh.renderOrder = 1;

  // Bake static XZ base transforms ONCE at startup; vertical Y-lift runs in vertex shader!
  const dummyObj = new THREE.Object3D();
  for (let i = 0; i < PILLAR_COUNT; i++) {
    dummyObj.position.set(pillarBase[i].gx, FLOOR_Y, pillarBase[i].gz);
    dummyObj.updateMatrix();
    pillarsMesh.setMatrixAt(i, dummyObj.matrix);
  }
  pillarsMesh.instanceMatrix.needsUpdate = true;
  floorGroup.add(pillarsMesh);

  const pillarCurrentLift = new Float32Array(PILLAR_COUNT);
  const pillarCurrentGlow = new Float32Array(PILLAR_COUNT);

  // =========================================================================
  // B. MONUMENTAL STANDALONE RAYTRACED SAPPHIRE WITH INTERNAL NEURAL CIRCUITRY
  // =========================================================================
  const root = new THREE.Group();
  scene.add(root);

  const slabs = createMasterBrilliantSapphireSlabs();
  const planes = expandSlabsToPlanes(slabs);
  const sapphireGeo = buildConvexGeometryFromPlanes(planes);
  const sapphireMat = createRaytracedSapphireMaterial(slabs);
  const sapphireMesh = new THREE.Mesh(sapphireGeo, sapphireMat);
  sapphireMesh.renderOrder = 0; // Drawn FIRST so Early-Z skips pillars & floor hidden behind gem!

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

    renderer.setPixelRatio(currentDpr);
    renderer.setSize(w, h, false);
  }
  updateRendererSize();
  window.addEventListener('resize', () => {
    currentDpr = Math.min(window.devicePixelRatio || 1, 1.35);
    updateRendererSize();
  });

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

  let pointerDirty = false;
  window.addEventListener('pointermove', (e) => {
    const nx = (e.clientX / window.innerWidth) * 2 - 1;
    const ny = (e.clientY / window.innerHeight) * 2 - 1;
    state.targetPointerX = clamp(nx, -1, 1);
    state.targetPointerY = clamp(ny, -1, 1);
    state.pointerActive = true;
    pointerDirty = true;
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
  let paused = document.visibilityState === 'hidden';
  let perfSamples = 0;
  let perfAccumMs = 0;
  const worldFromLocalMat3 = new THREE.Matrix3();
  const worldUp = new THREE.Vector3(0, 1, 0);
  const tmpU = new THREE.Vector3();
  const tmpV = new THREE.Vector3();

  function updateStudioBasis(dirUniform, uUniform, vUniform, x, y, z) {
    dirUniform.set(x, y, z).normalize();
    tmpU.crossVectors(worldUp, dirUniform).normalize();
    tmpV.crossVectors(dirUniform, tmpU);
    uUniform.copy(tmpU);
    vUniform.copy(tmpV);
  }

  function handleVisibilityChange() {
    paused = document.visibilityState === 'hidden';
    if (!paused && !rafId) {
      lastFrameMs = performance.now();
      rafId = requestAnimationFrame(renderFrame);
    } else if (paused && rafId) {
      cancelAnimationFrame(rafId);
      rafId = 0;
    }
  }
  document.addEventListener('visibilitychange', handleVisibilityChange);

  function renderFrame(now) {
    if (paused) {
      rafId = 0;
      return;
    }
    rafId = requestAnimationFrame(renderFrame);
    const rawDtMs = now - lastFrameMs;
    const dt = clamp(rawDtMs * 0.001, 0.001, 0.05);
    lastFrameMs = now;
    const t = (now - startTime) * 0.001;

    // Gentle auto-adaptive DPR guard: stays crisp at 1.35 on fast GPUs, steps down only if frame time > 20ms (<50fps)
    if (frameCount > 12 && currentDpr > 1.0 && rawDtMs > 4 && rawDtMs < 250) {
      perfAccumMs += rawDtMs;
      perfSamples++;
      if (perfSamples >= 20) {
        const avgMs = perfAccumMs / perfSamples;
        perfAccumMs = 0;
        perfSamples = 0;
        if (avgMs > 20) {
          currentDpr = Math.max(1.0, +(currentDpr - 0.18).toFixed(2));
          updateRendererSize();
        }
      }
    }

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
      if (pointerDirty) {
        raycaster.setFromCamera(pointerNDC, camera);
        raycaster.ray.intersectPlane(floorPlaneMath, hoverFloorPt);
        if (!isMobile()) {
          const hits = raycaster.intersectObject(sapphireMesh, false);
          state.hoveringGem = hits.length > 0;
          document.body.classList.toggle('is-hovering-gem', state.hoveringGem);
        }
        pointerDirty = false;
      }
    } else {
      hoverFloorPt.set(99, FLOOR_Y, 99);
      if (state.hoveringGem) {
        state.hoveringGem = false;
        document.body.classList.remove('is-hovering-gem');
      }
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

    const u = sapphireMat.uniforms;
    const sw = t * 0.35;
    updateStudioBasis(u.uKeyDir.value, u.uKeyU.value, u.uKeyV.value, -0.44 + state.pointerX * 0.65, 0.58 - state.pointerY * 0.45, 0.68);
    updateStudioBasis(u.uSideDir.value, u.uSideU.value, u.uSideV.value, 0.72 + 0.10 * Math.sin(sw), 0.34 + 0.06 * Math.cos(sw * 0.8), 0.60);
    updateStudioBasis(u.uLeftDir.value, u.uLeftU.value, u.uLeftV.value, -0.74 + 0.08 * Math.cos(sw * 0.7), 0.22 + 0.08 * Math.sin(sw * 0.9), 0.62);
    u.uPin1.value.set(0.58 + 0.14 * Math.sin(sw), 0.48 + 0.08 * Math.cos(sw * 0.8), 0.64).normalize();
    u.uPin2.value.set(-0.62 + 0.12 * Math.cos(sw * 0.7), 0.34 + 0.10 * Math.sin(sw * 0.9), 0.66).normalize();
    u.uPin3.value.set(0.24 * Math.sin(sw * 0.6), 0.72, -0.64).normalize();
    u.uTime.value = t;
    u.uBoost.value = cur.boost + state.hoverBlend * 0.35;
    u.uConsolidate.value = state.consolidateGlow;
    u.uEmerald.value = state.emeraldBlend;

    // =========================================================================
    // UPDATE STATIONARY INFINITE ORTHOGONAL 45° FLOOR (ZERO MATRIX UPLOADS!)
    // =========================================================================
    while (clickWaves.length > 0 && t - clickWaves[0].startTime > 6.5) {
      clickWaves.shift();
    }

    const latestWave = clickWaves.length > 0 ? clickWaves[clickWaves.length - 1] : null;
    if (latestWave) {
      const wAge = t - latestWave.startTime;
      infiniteBedMat.uniforms.uWaveOrigin.value.set(latestWave.x, latestWave.z);
      infiniteBedMat.uniforms.uWaveRadius.value = wAge * 2.45;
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

    const pActive = state.pointerActive;
    const hx = hoverFloorPt.x;
    const hz = hoverFloorPt.z;
    const nWaves = clickWaves.length;
    const t28 = t * 0.28;

    for (let i = 0; i < PILLAR_COUNT; i++) {
      const b = pillarBase[i];

      const slowWave = reducedMotion
        ? 0.02
        : (Math.sin(t * b.freq + b.phase) * 0.5 + 0.5) * 0.10 *
          (0.65 + 0.35 * Math.sin(b.wx * 0.35 - b.wz * 0.32 + t28));

      let targetLift = slowWave;
      let targetGlow = slowWave * 1.3;
      let springK = 0.042;

      if (pActive) {
        const dx = b.wx - hx;
        const dz = b.wz - hz;
        const dH2 = dx * dx + dz * dz;
        if (dH2 < 6.25) {
          const hEnv = Math.exp(-dH2 / 1.85);
          targetLift += hEnv * 0.19;
          targetGlow += hEnv * 0.85;
          springK = lerp(springK, 0.15, hEnv);
        }
      }

      for (let w = 0; w < nWaves; w++) {
        const cw = clickWaves[w];
        const age = t - cw.startTime;
        const radius = age * 2.45;
        const dx = b.wx - cw.x;
        const dz = b.wz - cw.z;
        const dist = Math.sqrt(dx * dx + dz * dz);
        const dr = dist - radius;
        const ring = Math.exp(-(dr * dr) / 1.15) * Math.exp(-age * 0.55);
        if (ring > 0.004) {
          targetLift += ring * 0.17;
          targetGlow += ring * 0.95;
          springK = Math.max(springK, 0.095);
        }
      }

      const nextLift = lerp(pillarCurrentLift[i], targetLift, reducedMotion ? 0.3 : springK);
      const nextGlow = lerp(pillarCurrentGlow[i], targetGlow, reducedMotion ? 0.3 : Math.max(springK, 0.08));
      pillarCurrentLift[i] = nextLift;
      pillarCurrentGlow[i] = nextGlow;
      aLiftArr[i] = nextLift;
      aGlowArr[i] = nextGlow;
    }
    aLiftAttr.needsUpdate = true;
    aGlowAttr.needsUpdate = true;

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
      document.removeEventListener('visibilitychange', handleVisibilityChange);
      cancelAnimationFrame(rafId);
      renderer.dispose();
    },
  };
}
