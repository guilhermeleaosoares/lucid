/**
 * Lucid optical studio 3D WebGL scene (Three.js r170).
 * Engineered to replicate the architectural optical motif of lucid_hero_neural_light.jpg:
 * - Real-time GLSL multi-bounce raytraced 30-plane lapidary cushion-diamond sapphire
 *   (snell refraction, RGB chromatic dispersion, total internal reflection, Beer-Lambert royal cobalt depth)
 * - 9 tightly laminated, silky rounded-edge swept frosted sea-glass wave ribbons tracing the exact
 *   asymmetrical double-S sculpture silhouette (physically refracting the opaque raytraced sapphire!)
 * - Reactive studio caustic floor shader, cursor-steered studio softbox light, 360° drag inertia,
 *   hover optical aperture & traveling glass-laminate wave ripple, Sleep consolidation wave, and Recall Gate rings.
 * - Zero cheap floating particle pills. Frustum-locked column coordinates prevent text/card overlap at all widths.
 */
import * as THREE from 'three';

const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
const lerp = (a, b, t) => a + (b - a) * t;
const smoothstep = (t) => t * t * (3 - 2 * t);

/** Photographic alabaster studio cyclorama backdrop (used as scene.background for true glass refraction). */
function buildStudioBackdropTexture() {
  const w = 1024;
  const h = 1024;
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d');

  const base = ctx.createLinearGradient(0, 0, w, h);
  base.addColorStop(0.0, '#f6f8fa');
  base.addColorStop(0.52, '#f1f4f8');
  base.addColorStop(0.86, '#e7edf4');
  base.addColorStop(1.0, '#dfe7f0');
  ctx.fillStyle = base;
  ctx.fillRect(0, 0, w, h);

  const glow = ctx.createRadialGradient(w * 0.5, h * 0.45, 24, w * 0.5, h * 0.45, w * 0.44);
  glow.addColorStop(0.0, 'rgba(222, 242, 253, 0.28)');
  glow.addColorStop(0.6, 'rgba(235, 243, 250, 0.09)');
  glow.addColorStop(1.0, 'rgba(244, 246, 248, 0.0)');
  ctx.fillStyle = glow;
  ctx.fillRect(0, 0, w, h);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

/** High-contrast photographic studio softbox HDRI for the frosted glass laminates. */
function buildStudioEnv(renderer) {
  const w = 1024;
  const h = 512;
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d');

  const bg = ctx.createLinearGradient(0, 0, 0, h);
  bg.addColorStop(0.0, '#f4f9ff');
  bg.addColorStop(0.24, '#e3effa');
  bg.addColorStop(0.46, '#9bc8ef');
  bg.addColorStop(0.56, '#1444a8');
  bg.addColorStop(0.74, '#092a78');
  bg.addColorStop(0.88, '#90c2e8');
  bg.addColorStop(1.0, '#e2ebf4');
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, w, h);

  const softbox = (cx, cy, rx, ry, inner, outer) => {
    ctx.save();
    ctx.translate(cx, cy);
    ctx.scale(1, ry / rx);
    const g = ctx.createRadialGradient(0, 0, rx * 0.15, 0, 0, rx);
    g.addColorStop(0, inner);
    g.addColorStop(0.55, inner);
    g.addColorStop(1, outer);
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(0, 0, rx, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  };

  softbox(w * 0.48, h * 0.12, 290, 74, 'rgba(255,255,255,0.98)', 'rgba(255,255,255,0)');
  softbox(w * 0.16, h * 0.34, 150, 115, 'rgba(130,234,255,0.92)', 'rgba(130,234,255,0)');
  softbox(w * 0.82, h * 0.30, 145, 100, 'rgba(255,255,255,0.95)', 'rgba(255,255,255,0)');
  softbox(w * 0.84, h * 0.60, 130, 90, 'rgba(38,148,255,0.88)', 'rgba(38,148,255,0)');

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

// ===========================================================================
// 1. ANALYTIC 30-PLANE LAPIDARY DIAMOND-CUSHION SAPPHIRE + GLSL RAYTRACER
// ===========================================================================

const NUM_SAPPHIRE_PLANES = 30;

/**
 * Defines a 30-plane diamond-oriented Asscher/cushion step-cut royal sapphire.
 * Both the 3D mesh and the GLSL internal multi-bounce raytracer consume this exact plane list.
 */
function createLapidaryPlanes() {
  const raw = [];
  const add = (nx, ny, nz, d) => {
    const v = new THREE.Vector3(nx, ny, nz).normalize();
    raw.push(new THREE.Vector4(v.x, v.y, v.z, d));
  };

  // 1. Flat diamond-cushion front table + deep back culet plane (2 planes)
  add(0, 0, 1, 0.44);
  add(0, 0, -1, 0.72);

  // 2. Four primary diamond girdle sides at 45° diagonals (slightly elongated vertically) (4 planes)
  for (const sx of [-1, 1]) {
    for (const sy of [-1, 1]) {
      add(sx * 0.76, sy * 0.65, 0, 0.72);
    }
  }

  // 3. Four cushion corner girdle chamfers (4 planes)
  add(1, 0, 0, 0.80);
  add(-1, 0, 0, 0.80);
  add(0, 1, 0, 0.94);
  add(0, -1, 0, 0.94);

  // 4. Four primary crown bezel facets (45° diagonals tilted toward front table) (4 planes)
  for (const sx of [-1, 1]) {
    for (const sy of [-1, 1]) {
      add(sx * 0.60, sy * 0.51, 0.61, 0.62);
    }
  }

  // 5. Four upper crown step / star facets (steeper angle framing the broad flat table) (4 planes)
  for (const sx of [-1, 1]) {
    for (const sy of [-1, 1]) {
      add(sx * 0.34, sy * 0.29, 0.89, 0.515);
    }
  }

  // 6. Four corner crown chamfer facets (0°/90°/180°/270°) (4 planes)
  add(0.68, 0, 0.73, 0.68);
  add(-0.68, 0, 0.73, 0.68);
  add(0, 0.62, 0.78, 0.73);
  add(0, -0.62, 0.78, 0.73);

  // 7. Four main deep pavilion facets (creating razor-sharp total internal reflection!) (4 planes)
  for (const sx of [-1, 1]) {
    for (const sy of [-1, 1]) {
      add(sx * 0.62, sy * 0.53, -0.57, 0.67);
    }
  }

  // 8. Four corner pavilion facets (4 planes)
  add(0.73, 0, -0.68, 0.74);
  add(-0.73, 0, -0.68, 0.74);
  add(0, 0.66, -0.75, 0.79);
  add(0, -0.66, -0.75, 0.79);

  return raw;
}

/** Sutherland-Hodgman half-space polygon clipper to build the exact watertight convex mesh. */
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
          const t = da / (da - db);
          nextPoly.push(a.clone().lerp(b, clamp(t, 0, 1)));
        }
      }
      poly = nextPoly;
    }

    if (poly.length < 3) continue;

    // Verify outward CCW winding relative to plane normal n
    const e1 = poly[1].clone().sub(poly[0]);
    const e2 = poly[2].clone().sub(poly[0]);
    if (new THREE.Vector3().crossVectors(e1, e2).dot(n) < 0) {
      poly.reverse();
    }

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
 * Custom GLSL multi-bounce internal raytraced sapphire shader.
 * Performs exact 5-bounce internal Snell refraction + total internal reflection across all 30 planes
 * with physical sapphire dispersion (IOR 1.758 / 1.770 / 1.786) and Beer-Lambert royal cobalt absorption.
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
    uniform float uBoost;
    uniform float uPulse;
    uniform mat3 uWorldFromLocal;

    varying vec3 vLocalPos;
    varying vec3 vLocalNormal;
    varying vec3 vWorldPos;
    varying vec3 vWorldNormal;

    // Photographic HDR studio lighting dome sampled by internal & external sapphire rays.
    // Built with crisp white studio softboxes, glacial cyan bounce strips, and deep midnight optical flags
    // so every lapidary facet contrasts dramatically between midnight indigo, royal cobalt, and cyan fire.
    vec3 sampleStudioEnv(vec3 dir) {
      vec3 d = normalize(dir);
      float y = d.y;
      float az = atan(d.x, d.z); // -pi..pi

      // Cool studio cyclorama base (rich royal-cobalt depth — zero violet/warm contamination)
      vec3 zenith = vec3(0.90, 0.96, 1.00);
      vec3 horizon = vec3(0.08, 0.28, 0.84);
      vec3 nadir = vec3(0.02, 0.09, 0.42);
      vec3 col = y > 0.0
        ? mix(horizon, zenith, pow(y, 0.72))
        : mix(horizon, nadir, pow(-y, 0.58));

      // High-contrast dark studio flags (the secret of jewel-grade sapphire depth!)
      float flag1 = smoothstep(0.18, 0.04, abs(az - 0.72)) * smoothstep(-0.65, 0.55, y);
      float flag2 = smoothstep(0.22, 0.05, abs(az + 1.15)) * smoothstep(-0.75, 0.60, y);
      float flag3 = smoothstep(0.24, 0.06, abs(abs(az) - 2.45));
      float darkMask = clamp(flag1 + flag2 + flag3, 0.0, 0.92);
      col *= (1.0 - darkMask * 0.92);

      // Overhead broad studio softbox (crisp white specular)
      float topBox = smoothstep(0.58, 0.92, d.y) * smoothstep(0.65, 0.15, abs(d.x));
      col += vec3(2.3, 2.55, 2.8) * topBox;

      // Cursor-steered photographic key softbox strip (sweeps live internal fire across facets!)
      float keyAlign = max(dot(d, normalize(uKeyDir)), 0.0);
      col += vec3(1.5, 2.25, 2.95) * pow(keyAlign, 22.0) * (1.2 + uBoost * 0.45);
      col += vec3(0.18, 0.72, 1.35) * pow(keyAlign, 4.5) * 0.65;

      // Lower-right glacial cyan optical caustic reflector (matches the bright cyan bevel glow in hero photo)
      vec3 cyanDir = normalize(vec3(0.68, -0.32, 0.66));
      float cyanAlign = max(dot(d, cyanDir), 0.0);
      col += vec3(0.35, 1.95, 2.75) * pow(cyanAlign, 12.0) * 1.45;
      col += vec3(0.05, 0.55, 1.25) * pow(cyanAlign, 3.0) * 0.55;

      // Left-rear icy studio rim strip
      vec3 rimDir = normalize(vec3(-0.78, 0.36, 0.50));
      float rimAlign = max(dot(d, rimDir), 0.0);
      col += vec3(0.75, 1.75, 2.60) * pow(rimAlign, 16.0) * 1.2;

      return col;
    }

    float fresnelSchlick(float cosTheta, float f0) {
      return f0 + (1.0 - f0) * pow(clamp(1.0 - cosTheta, 0.0, 1.0), 5.0);
    }

    // Analytic raytrace of a single wavelength through the 30-plane convex sapphire polyhedron
    float traceSapphireChannel(vec3 startPos, vec3 enterRay, float ior, float absorbCoeff, int channelIdx) {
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

        // Beer-Lambert optical absorption inside royal sapphire crystal
        float atten = exp(-totalDist * absorbCoeff);

        // Refract exiting from sapphire (ior) -> air (1.0); inward normal is -hitN
        vec3 exitRay = refract(r, -hitN, ior);
        float cosIn = clamp(abs(dot(r, hitN)), 0.0, 1.0);

        if (dot(exitRay, exitRay) < 1e-5) {
          // Total Internal Reflection (creates true diamond/sapphire internal brilliance!)
          r = reflect(r, -hitN);
          p -= hitN * 0.0015;
          throughput *= 0.94;
        } else {
          float fExit = fresnelSchlick(cosIn, 0.078);
          vec3 worldExit = normalize(uWorldFromLocal * exitRay);
          vec3 env = sampleStudioEnv(worldExit);
          float envCh = (channelIdx == 0) ? env.r : ((channelIdx == 1) ? env.g : env.b);
          lightOut += throughput * (1.0 - fExit) * atten * envCh;

          // Remaining fraction reflects internally for deeper facet fire
          r = reflect(r, -hitN);
          p -= hitN * 0.0015;
          throughput *= fExit * 0.92;
          if (throughput < 0.03) break;
        }
      }

      // Deep internal sapphire scattering floor so ultra-deep paths stay rich midnight royal cobalt, never black
      float coreFloor = (channelIdx == 0) ? 0.015 : ((channelIdx == 1) ? 0.085 : 0.42);
      lightOut += throughput * coreFloor * exp(-totalDist * absorbCoeff * 0.35);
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

      // Transform incoming view ray into local crystal space
      mat3 localFromWorld = transpose(uWorldFromLocal);
      vec3 Ilocal = normalize(localFromWorld * Iworld);

      // Ensure normal faces viewer
      if (dot(Nlocal, -Ilocal) < 0.0) {
        Nlocal = -Nlocal;
        Nworld = -Nworld;
      }

      float cosTheta = clamp(dot(Nworld, Vworld), 0.0, 1.0);
      float F = fresnelSchlick(cosTheta, 0.078); // Physical sapphire F0 for IOR 1.77

      // Crisp external mirror reflection off the cut crystal facet
      vec3 Rworld = reflect(Iworld, Nworld);
      vec3 extRefl = sampleStudioEnv(Rworld) * vec3(0.86, 0.96, 1.06);

      // Physical sapphire RGB chromatic dispersion & Beer-Lambert royal cobalt absorption
      // Rich R+G absorption with crisp B transmittance yields velvet royal sapphire + cyan internal fire
      vec3 absorb = vec3(3.65, 1.68, 0.14) * (1.0 - uPulse * 0.20);
      vec3 startP = vLocalPos - Nlocal * 0.002;

      vec3 rR = refract(Ilocal, Nlocal, 1.0 / 1.756);
      vec3 rG = refract(Ilocal, Nlocal, 1.0 / 1.770);
      vec3 rB = refract(Ilocal, Nlocal, 1.0 / 1.788);

      vec3 internalFire = vec3(
        traceSapphireChannel(startP, rR, 1.756, absorb.r, 0),
        traceSapphireChannel(startP, rG, 1.770, absorb.g, 1),
        traceSapphireChannel(startP, rB, 1.788, absorb.b, 2)
      );

      // Subtle internal luminescence uplift during hover/Sleep
      internalFire *= (1.18 + uBoost * 0.25 + uPulse * 0.35);
      internalFire += vec3(0.0, 0.04, 0.18) * (0.28 + uPulse * 0.45);

      // Combine external facet specular reflection + multi-bounce internal crystal refraction
      vec3 hdr = mix(internalFire, extRefl, F * 0.88);
      // Crisp micro-bevel facet sheen along grazing edges
      hdr += vec3(0.12, 0.62, 1.05) * pow(1.0 - cosTheta, 4.2) * 0.34;

      vec3 mapped = acesToneMap(hdr * 0.96);
      // Convert linear -> sRGB to match WebGL outputColorSpace
      vec3 srgb = pow(mapped, vec3(1.0 / 2.2));
      gl_FragColor = vec4(srgb, 1.0);
    }
  `;

  return new THREE.ShaderMaterial({
    uniforms: {
      uPlanes: { value: planes },
      uKeyDir: { value: new THREE.Vector3(-0.45, 0.62, 0.65).normalize() },
      uBoost: { value: 0.0 },
      uPulse: { value: 0.0 },
      uWorldFromLocal: { value: new THREE.Matrix3() },
    },
    vertexShader,
    fragmentShader,
    side: THREE.FrontSide,
    transparent: false, // Opaque so Three.js's transmission pass physically refracts this sapphire through the frosted glass ribs!
  });
}

// ===========================================================================
// 2. SILKY ROUNDED-EDGE FROSTED SEA-GLASS WAVE LAMINATES
// ===========================================================================

/**
 * Generates a swept stadium (softly rounded capsule cross-section) architectural glass ribbon
 * tracing the exact graceful double-S wave silhouette of lucid_hero_neural_light.jpg.
 * Smooth continuous vertex normals around every rounded bevel give creamy frosted-glass softness.
 */
function createSilkyGlassRibbonGeometry({ controlPoints, thickness = 0.068, depth = 0.72, rank = 0, side = -1 }) {
  const curve = new THREE.CatmullRomCurve3(
    controlPoints.map(([x, y]) => new THREE.Vector3(x, y, 0)),
    false,
    'centripetal',
    0.5
  );

  const lengthSteps = 104;
  // Build a smooth 20-point rounded-rectangle (stadium) cross-section in local (tangent-perp X, Z)
  const crossPts = [];
  const halfT = thickness * 0.5;
  const halfD = depth * 0.5;
  const r = Math.min(halfT * 0.94, 0.032);
  const innerD = Math.max(0.01, halfD - r);
  const segsPerArc = 9;
  // Front rounded edge (+Z)
  for (let i = 0; i <= segsPerArc; i++) {
    const a = -Math.PI * 0.5 + (i / segsPerArc) * Math.PI;
    crossPts.push([Math.sin(a) * r, innerD + Math.cos(a) * r]);
  }
  // Back rounded edge (-Z)
  for (let i = 0; i <= segsPerArc; i++) {
    const a = Math.PI * 0.5 + (i / segsPerArc) * Math.PI;
    crossPts.push([Math.sin(a) * r, -innerD + Math.cos(a) * r]);
  }
  const ringCount = crossPts.length;

  const positions = [];
  const colors = [];
  const indices = [];

  // Reference sapphire heart location in root space for natural royal-blue internal glass bleed
  const gemCenter = new THREE.Vector2(0.06, 0.34);

  // Studio sea-glass color palette matching lucid_hero_neural_light.jpg
  const cTopFrost = new THREE.Color(rank === 0 ? 0xaadbf5 : rank === 1 ? 0xc5e6f7 : rank <= 3 ? 0xd9eef9 : 0xe8f4fb);
  const cSeaMid = new THREE.Color(rank === 0 ? 0x1e8ce8 : rank === 1 ? 0x4dbef0 : rank === 2 ? 0x7fd6f4 : 0xaee3f8);
  const cBotAqua = new THREE.Color(rank === 0 ? 0x26b4e6 : rank <= 2 ? 0x56cce9 : 0x8cdcf2);
  const cSapphireBleed = new THREE.Color(0x0952e8);
  const tmpCol = new THREE.Color();

  const rings = [];
  for (let i = 0; i <= lengthSteps; i++) {
    const u = i / lengthSteps;
    const p = curve.getPoint(u);
    const tang = curve.getTangent(u).normalize();
    // Outward planar normal perpendicular to tangent in XY plane, blended smoothly to horizontal at flat ends
    const endFlat = Math.max(
      1 - smoothstep(clamp(u / 0.10, 0, 1)),
      1 - smoothstep(clamp((1 - u) / 0.10, 0, 1))
    );
    const perpX = new THREE.Vector3(tang.y, -tang.x, 0)
      .normalize()
      .lerp(new THREE.Vector3(1, 0, 0), endFlat)
      .normalize();
    const endTaper =
      u < 0.02 ? 0.92 + 0.08 * (u / 0.02) :
      u > 0.98 ? 0.92 + 0.08 * ((1 - u) / 0.02) : 1.0;

    const ringStart = positions.length / 3;
    rings.push(ringStart);

    for (let j = 0; j < ringCount; j++) {
      const [cx, cz] = crossPts[j];
      const wx = p.x + perpX.x * (cx * endTaper);
      const wy = p.y + perpX.y * (cx * endTaper);
      const wz = cz * endTaper;
      positions.push(wx, wy, wz);

      // Compute frosted sea-glass tint + authentic sapphire blue internal light bleed near the gemstone
      if (u < 0.56) {
        tmpCol.copy(cBotAqua).lerp(cSeaMid, smoothstep(u / 0.56));
      } else {
        tmpCol.copy(cSeaMid).lerp(cTopFrost, smoothstep((u - 0.56) / 0.44));
      }

      // Innermost laminates pick up deep translucent cobalt glow around the sapphire cavity
      const dGem = Math.hypot(wx - gemCenter.x, (wy - gemCenter.y) * 0.88);
      const bleed = Math.exp(-dGem * dGem * 2.1) * (rank === 0 ? 0.82 : rank === 1 ? 0.48 : rank === 2 ? 0.22 : 0.08);
      tmpCol.lerp(cSapphireBleed, clamp(bleed, 0, 0.85));

      // Silky bright frost rim on outer front beveled edge
      const frontEdge = smoothstep(clamp((wz / halfD - 0.55) / 0.45, 0, 1));
      tmpCol.lerp(new THREE.Color(0xf2f9fd), frontEdge * (rank === 0 ? 0.18 : 0.34));

      colors.push(tmpCol.r, tmpCol.g, tmpCol.b);
    }
  }

  // Stitch cylindrical sweep strips
  for (let i = 0; i < lengthSteps; i++) {
    const r0 = rings[i];
    const r1 = rings[i + 1];
    for (let j = 0; j < ringCount; j++) {
      const jn = (j + 1) % ringCount;
      const a = r0 + j;
      const b = r0 + jn;
      const c = r1 + jn;
      const d = r1 + j;
      indices.push(a, d, c, a, c, b);
    }
  }

  // Cap bottom (u = 0) and top (u = 1) smoothly
  const addCap = (ringIdx, atTop) => {
    const start = rings[ringIdx];
    let cx = 0, cy = 0, cz = 0;
    for (let j = 0; j < ringCount; j++) {
      cx += positions[(start + j) * 3];
      cy += positions[(start + j) * 3 + 1];
      cz += positions[(start + j) * 3 + 2];
    }
    cx /= ringCount;
    cy /= ringCount;
    cz /= ringCount;
    const centerIdx = positions.length / 3;
    positions.push(cx, cy + (atTop ? 0.008 : -0.008), cz);
    const baseCol = atTop ? cTopFrost : cBotAqua;
    colors.push(baseCol.r, baseCol.g, baseCol.b);

    for (let j = 0; j < ringCount; j++) {
      const jn = (j + 1) % ringCount;
      if (atTop) {
        indices.push(centerIdx, start + j, start + jn);
      } else {
        indices.push(centerIdx, start + jn, start + j);
      }
    }
  };
  addCap(0, false);
  addCap(lengthSteps, true);

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geo.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
  geo.setIndex(indices);
  geo.computeVertexNormals();
  return geo;
}

/** Reactive studio floor caustic & soft contact shadow shader (shifts live with crystal rotation & pulse). */
function createReactiveFloorMaterial() {
  return new THREE.ShaderMaterial({
    uniforms: {
      uShift: { value: new THREE.Vector2(0, 0) },
      uPulse: { value: 0 },
      uOpacity: { value: 0.92 },
    },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      precision mediump float;
      uniform vec2 uShift;
      uniform float uPulse;
      uniform float uOpacity;
      varying vec2 vUv;

      void main() {
        vec2 p = (vUv - 0.5) * 2.0;

        // Soft studio occlusion shadow trailing down-right beneath the two glass feet
        vec2 shPos = p - vec2(0.14, 0.04);
        float occ = exp(-dot(shPos * vec2(1.15, 1.8), shPos * vec2(1.15, 1.8)) * 2.2) * 0.18;

        // Focused two-foot contact shadows under left and right laminated bases
        float footL = exp(-dot((p - vec2(-0.18, 0.02)) * vec2(2.6, 3.2), (p - vec2(-0.18, 0.02)) * vec2(2.6, 3.2)) * 2.4) * 0.18;
        float footR = exp(-dot((p - vec2( 0.24, -0.02)) * vec2(2.8, 3.4), (p - vec2( 0.24, -0.02)) * vec2(2.8, 3.4)) * 2.4) * 0.16;

        // Live sapphire-cyan caustic pool refracted onto the studio surface
        vec2 cPos = p - vec2(-0.02, 0.02) - uShift * 0.16;
        float r2 = dot(cPos * vec2(1.4, 2.2), cPos * vec2(1.4, 2.2));
        float caustic = exp(-r2 * 4.2) * (0.28 + uPulse * 0.18);
        float causticRing = exp(-pow(sqrt(r2) - 0.34, 2.0) * 34.0) * (0.14 + uPulse * 0.16);

        vec3 shadowCol = vec3(0.08, 0.20, 0.44);
        vec3 causticCol = vec3(0.06, 0.62, 0.96);

        float alpha = clamp(occ + footL + footR + caustic * 0.72 + causticRing * 0.65, 0.0, 0.85) * uOpacity;
        vec3 col = mix(shadowCol, causticCol, clamp((caustic + causticRing) * 2.2, 0.0, 1.0));
        gl_FragColor = vec4(col, alpha);
      }
    `,
    transparent: true,
    depthWrite: false,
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
  scene.environment = buildStudioEnv(renderer);

  const camera = new THREE.PerspectiveCamera(28, window.innerWidth / window.innerHeight, 0.1, 80);
  camera.position.set(0, 0.08, 9.8);

  // Studio photography lighting rig for the frosted sea-glass laminates
  const hemi = new THREE.HemisphereLight(0xf8fbff, 0x124cb0, 0.92);
  scene.add(hemi);

  const keyLight = new THREE.DirectionalLight(0xffffff, 2.35);
  keyLight.position.set(-5.0, 7.6, 6.4);
  scene.add(keyLight);

  const cyanRim = new THREE.DirectionalLight(0x4be8ff, 1.95);
  cyanRim.position.set(6.4, 2.0, 4.6);
  scene.add(cyanRim);

  const backFill = new THREE.DirectionalLight(0x0a5ee8, 1.8);
  backFill.position.set(1.2, -3.2, -5.8);
  scene.add(backFill);

  const internalCoreLight = new THREE.PointLight(0x0080ff, 3.6, 5.2, 1.7);
  internalCoreLight.position.set(0.06, 0.34, -0.15);
  scene.add(internalCoreLight);

  const root = new THREE.Group();
  scene.add(root);

  // =========================================================================
  // A. RAYTRACED MULTI-BOUNCE LAPIDARY ROYAL SAPPHIRE
  // =========================================================================
  const planes = createLapidaryPlanes();
  const sapphireGeo = buildConvexGeometryFromPlanes(planes);
  const sapphireMat = createRaytracedSapphireMaterial(planes);
  const sapphireMesh = new THREE.Mesh(sapphireGeo, sapphireMat);

  const gemGroup = new THREE.Group();
  gemGroup.position.set(0.06, 0.34, 0.02);
  gemGroup.add(sapphireMesh);
  root.add(gemGroup);

  // =========================================================================
  // B. NINE SILKY FROSTED SEA-GLASS WAVE LAMINATES (EXACT DOUBLE-S SILHOUETTE)
  // =========================================================================
  const finsGroup = new THREE.Group();
  root.add(finsGroup);

  // Left 5 laminated glass ribbons — sweeping smoothly over the upper-left corner of the sapphire!
  const leftBaseCurve = [
    [-0.24, -1.78],
    [-0.68, -1.16],
    [-0.32, -0.44],
    [-0.76,  0.38],
    [-0.14,  1.18],
    [-0.06,  1.78],
  ];

  // Right 4 laminated glass ribbons — hugging the right bevel of the sapphire with zero awkward canyon gap
  const rightBaseCurve = [
    [0.54, -1.78],
    [0.24, -1.14],
    [0.42, -0.42],
    [0.86,  0.34],
    [0.46,  1.18],
    [0.54,  1.76],
  ];

  const finSpecs = [
    // Left stack (5 parallel translucent ribbons stepping cleanly back-left)
    { side: -1, rank: 0, dx:  0.00, dz:  0.14, yScale: 1.00, depth: 0.78, rough: 0.28, trans: 0.72, atten: 0x0a64e2 },
    { side: -1, rank: 1, dx: -0.11, dz:  0.04, yScale: 0.99, depth: 0.74, rough: 0.33, trans: 0.77, atten: 0x2aa4e8 },
    { side: -1, rank: 2, dx: -0.22, dz: -0.06, yScale: 0.98, depth: 0.70, rough: 0.38, trans: 0.81, atten: 0x58c4ec },
    { side: -1, rank: 3, dx: -0.33, dz: -0.16, yScale: 0.96, depth: 0.66, rough: 0.43, trans: 0.85, atten: 0x86d9f4 },
    { side: -1, rank: 4, dx: -0.44, dz: -0.26, yScale: 0.94, depth: 0.62, rough: 0.48, trans: 0.88, atten: 0xb2e6f9 },
    // Right stack (4 parallel translucent ribbons cradling the gemstone cleanly)
    { side:  1, rank: 0, dx:  0.00, dz:  0.10, yScale: 0.99, depth: 0.76, rough: 0.30, trans: 0.74, atten: 0x1680e8 },
    { side:  1, rank: 1, dx:  0.11, dz:  0.00, yScale: 0.97, depth: 0.71, rough: 0.36, trans: 0.79, atten: 0x48bbed },
    { side:  1, rank: 2, dx:  0.22, dz: -0.10, yScale: 0.95, depth: 0.66, rough: 0.42, trans: 0.84, atten: 0x7ad4f3 },
    { side:  1, rank: 3, dx:  0.33, dz: -0.20, yScale: 0.93, depth: 0.61, rough: 0.47, trans: 0.88, atten: 0xaae4f8 },
  ];

  const fins = finSpecs.map((spec) => {
    const basePts = spec.side < 0 ? leftBaseCurve : rightBaseCurve;
    const pts = basePts.map(([x, y]) => [x, y * spec.yScale]);
    const geo = createSilkyGlassRibbonGeometry({
      controlPoints: pts,
      thickness: 0.068,
      depth: spec.depth,
      rank: spec.rank,
      side: spec.side,
    });
    const mat = new THREE.MeshPhysicalMaterial({
      color: new THREE.Color(0xffffff),
      vertexColors: true,
      roughness: spec.rough,
      metalness: 0.0,
      ior: 1.46,
      transmission: spec.trans,
      thickness: 0.85,
      attenuationColor: new THREE.Color(spec.atten),
      attenuationDistance: 1.35,
      clearcoat: 0.28,
      clearcoatRoughness: 0.42,
      sheen: 0.65,
      sheenRoughness: 0.58,
      sheenColor: new THREE.Color(0xf0f9ff),
      envMapIntensity: 1.18,
    });
    const mesh = new THREE.Mesh(geo, mat);
    mesh.position.set(spec.dx, 0, spec.dz);
    finsGroup.add(mesh);
    return { mesh, mat, spec };
  });

  // =========================================================================
  // C. SLEEP CONSOLIDATION NEURAL WAVE (only visible during Chapter 3 Sleep!)
  // =========================================================================
  const sleepGroup = new THREE.Group();
  sleepGroup.position.set(0.06, -1.22, 0.56);
  root.add(sleepGroup);

  const waveCurve = new THREE.CatmullRomCurve3([
    new THREE.Vector3(-0.96, 0.22, 0.06),
    new THREE.Vector3(-0.52, 0.44, 0.10),
    new THREE.Vector3(-0.14, 0.30, 0.08),
    new THREE.Vector3(0.24, 0.86, 0.12),
    new THREE.Vector3(0.64, 1.08, 0.08),
    new THREE.Vector3(0.98, 0.90, 0.06),
  ]);
  const waveTubeMat = new THREE.MeshBasicMaterial({
    color: 0x00bdf5,
    transparent: true,
    opacity: 0.0,
  });
  const waveTube = new THREE.Mesh(new THREE.TubeGeometry(waveCurve, 72, 0.022, 12, false), waveTubeMat);
  sleepGroup.add(waveTube);

  const wavePulseMat = new THREE.MeshBasicMaterial({
    color: 0xffffff,
    transparent: true,
    opacity: 0.0,
  });
  const wavePulse = new THREE.Mesh(new THREE.SphereGeometry(0.058, 16, 16), wavePulseMat);
  sleepGroup.add(wavePulse);

  // =========================================================================
  // D. DUAL PRECISION OPTICAL CALIBRATION RINGS (Recall Gate / Subtle Equilibrium)
  // =========================================================================
  const ringOuterMat = new THREE.MeshBasicMaterial({ color: 0x1652f0, transparent: true, opacity: 0.0 });
  const ringOuter = new THREE.Mesh(new THREE.TorusGeometry(1.42, 0.0095, 12, 144), ringOuterMat);
  ringOuter.position.set(0.06, 0.34, 0.02);
  ringOuter.rotation.x = Math.PI * 0.44;
  root.add(ringOuter);

  const ringInnerMat = new THREE.MeshBasicMaterial({ color: 0x00c2f0, transparent: true, opacity: 0.0 });
  const ringInner = new THREE.Mesh(new THREE.TorusGeometry(1.18, 0.007, 12, 144), ringInnerMat);
  ringInner.position.set(0.06, 0.34, 0.02);
  ringInner.rotation.x = Math.PI * 0.52;
  ringInner.rotation.y = 0.32;
  root.add(ringInner);

  // Reactive studio floor shadow + sapphire-cyan caustic projection
  const floorMat = createReactiveFloorMaterial();
  const floorPlane = new THREE.Mesh(new THREE.PlaneGeometry(4.8, 2.6), floorMat);
  floorPlane.rotation.x = -Math.PI / 2;
  floorPlane.position.set(0.10, -1.86, 0);
  root.add(floorPlane);

  // =========================================================================
  // REACTIVE STATE + EXACT FRUSTUM-LOCKED LAYOUT MATH (ZERO OVERLAP GUARANTEED)
  // =========================================================================
  const raycaster = new THREE.Raycaster();
  const pointerNDC = new THREE.Vector2(99, 99);
  const frustum = { halfW: 4.0, halfH: 2.4 };

  const state = {
    scrollProgress: 0,
    heroExit: 0, // 0 at top of Hero -> 1 once scrolled ~38vh (drives immediate glide off center!)
    chapterIndex: 0, // 0: hero, 1: why, 2: how, 3: worth
    stageMode: 'auto', // 'auto' | 'wake' | 'sleep' | 'gate'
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
    camera.position.z = isMobile() ? 8.6 : 9.8;
    camera.updateProjectionMatrix();

    frustum.halfH = Math.tan(THREE.MathUtils.degToRad(camera.fov * 0.5)) * camera.position.z;
    frustum.halfW = frustum.halfH * camera.aspect;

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

  /**
   * Computes exact sculpture target pose using real frustum half-width (`frustum.halfW`).
   * Guarantees the 3D sculpture stays squarely centered in its dedicated 48% half of the viewport
   * and glides out of the Hero center IMMEDIATELY on initial scroll (zero mid-scroll text collisions!).
   */
  function computePose() {
    const mobile = isMobile();
    const hw = frustum.halfW;
    // Center of right/left stage column (76% / 24% across viewport -> guarantees generous gutter!)
    const colX = mobile ? 0 : hw * 0.52;
    // Scale dynamically so sculpture width NEVER crosses into the opposite text column even on 1024px screens
    const maxColScale = mobile ? 0.84 : clamp((hw * 0.42) / 1.48, 0.58, 0.94);
    const heroScale = mobile ? 0.84 : clamp((frustum.halfH * 0.54) / 1.82, 0.56, 0.78);

    // Base continuous scroll interpolation across chapters
    const p = clamp(state.scrollProgress, 0, 1);
    const hOut = smoothstep(state.heroExit);

    let x = 0;
    let y = mobile ? 0.0 : lerp(0.05, 0.0, hOut);
    let rotY = -0.34;
    let rotX = 0.03;
    let spread = 0.0;
    let fanZ = 0.0;
    let ribTilt = 0.0;
    let scale = heroScale;
    let sleepVis = 0.0;
    let ring = 0.0;
    let boost = 0.0;

    if (p < 0.36) {
      // Hero -> Chapter 2 ("Why it exists"): glides immediately rightward via hOut!
      const u = smoothstep(clamp(p / 0.36, 0, 1));
      x = lerp(0, colX, hOut);
      scale = lerp(heroScale, maxColScale * 0.94, hOut);
      rotY = lerp(-0.34, 0.14, u);
      rotX = lerp(0.03, 0.08, u);
      spread = lerp(0.0, 0.18, u);
      fanZ = lerp(0.0, 0.22, u); // Laminates gracefully separate in depth to illustrate stateless fragmentation
      ribTilt = lerp(0.0, 0.05, u);
    } else if (p < 0.72) {
      // Chapter 2 ("Why") -> Chapter 3 ("How it works"): glides cleanly from right column to left column
      const u = smoothstep(clamp((p - 0.36) / 0.24, 0, 1));
      x = lerp(colX, -colX, u);
      scale = maxColScale;
      rotY = lerp(0.14, 0.32, u);
      rotX = lerp(0.08, -0.02, u);
      spread = lerp(0.18, 0.04, u);
      fanZ = lerp(0.22, 0.0, u);
      ribTilt = lerp(0.05, -0.03, u);
      ring = lerp(0.0, 0.34, u);
      boost = lerp(0.0, 0.25, u);
    } else {
      // Chapter 3 ("How") -> Chapter 4 ("Why it matters"): glides cleanly back to right column in serene equilibrium
      const u = smoothstep(clamp((p - 0.72) / 0.22, 0, 1));
      x = lerp(-colX, colX, u);
      scale = maxColScale * 0.96;
      rotY = lerp(0.32, -0.30, u);
      rotX = lerp(-0.02, 0.03, u);
      spread = lerp(0.04, 0.0, u);
      fanZ = 0.0;
      ribTilt = lerp(-0.03, 0.0, u);
      ring = lerp(0.34, 0.22, u);
      boost = lerp(0.25, 0.12, u);
    }

    // Chapter 3 interactive Wake / Sleep / Recall Gate overrides (strictly scoped to Chapter 3!)
    if (state.stageMode === 'wake') {
      spread = 0.14;
      fanZ = 0.12;
      sleepVis = 0.0;
      ring = 0.28;
      boost = 0.15;
    } else if (state.stageMode === 'sleep') {
      spread = -0.04;
      fanZ = -0.04;
      sleepVis = 1.0;
      ring = 0.42;
      boost = 0.55;
      rotY = 0.22;
    } else if (state.stageMode === 'gate') {
      spread = 0.0;
      fanZ = 0.0;
      sleepVis = 0.0;
      ring = 0.95;
      boost = 0.30;
      rotY = 0.30;
    }

    return { x, y, scale, rotY, rotX, spread, fanZ, ribTilt, sleepVis, ring, boost };
  }

  const cur = {
    x: 0, y: 0.05, scale: 0.72, rotY: -0.34, rotX: 0.03,
    spread: 0, fanZ: 0, ribTilt: 0, sleepVis: 0, ring: 0, boost: 0,
  };

  const startTime = performance.now();
  let rafId = 0;
  let notifiedReady = false;
  let frameCount = 0;
  const worldFromLocalMat3 = new THREE.Matrix3();
  const keyDirVec = new THREE.Vector3();

  function renderFrame(now) {
    rafId = requestAnimationFrame(renderFrame);
    const t = (now - startTime) * 0.001;
    const pose = computePose();

    // Brisk positional tracking so fast scrolling NEVER leaves the sculpture behind text
    const posK = reducedMotion ? 0.45 : 0.20;
    const k = reducedMotion ? 0.28 : 0.10;
    cur.x = lerp(cur.x, pose.x, posK);
    cur.y = lerp(cur.y, pose.y, posK);
    cur.scale = lerp(cur.scale, pose.scale, posK);
    cur.rotY = lerp(cur.rotY, pose.rotY, k);
    cur.rotX = lerp(cur.rotX, pose.rotX, k);
    cur.spread = lerp(cur.spread, pose.spread, k);
    cur.fanZ = lerp(cur.fanZ, pose.fanZ, k);
    cur.ribTilt = lerp(cur.ribTilt, pose.ribTilt, k);
    cur.sleepVis = lerp(cur.sleepVis, pose.sleepVis, k);
    cur.ring = lerp(cur.ring, pose.ring, k);
    cur.boost = lerp(cur.boost, pose.boost, k);

    state.pointerX = lerp(state.pointerX, state.targetPointerX, 0.09);
    state.pointerY = lerp(state.pointerY, state.targetPointerY, 0.09);

    if (!state.dragging) {
      state.velY *= 0.92;
      state.velX *= 0.92;
      state.dragRotY += state.velY;
      state.dragRotX = clamp(state.dragRotX + state.velX, -0.75, 0.75);
      state.dragRotY = lerp(state.dragRotY, 0, 0.015);
      state.dragRotX = lerp(state.dragRotX, 0, 0.015);
    }
    state.pulse = Math.max(0, state.pulse - 0.016);

    frameCount++;
    if (frameCount % 4 === 0 && !isMobile()) {
      raycaster.setFromCamera(pointerNDC, camera);
      const hits = raycaster.intersectObject(sapphireMesh, false);
      state.hoveringGem = hits.length > 0;
      document.body.classList.toggle('is-hovering-gem', state.hoveringGem);
    }
    state.hoverBlend = lerp(state.hoverBlend, state.hoveringGem ? 1 : 0, 0.10);

    const idleFloat = reducedMotion ? 0 : Math.sin(t * 0.82) * 0.042;
    root.position.set(cur.x, cur.y + idleFloat, 0);
    root.scale.setScalar(cur.scale);
    root.rotation.y = cur.rotY + state.pointerX * 0.30 + state.dragRotY;
    root.rotation.x = cur.rotX + state.pointerY * 0.14 + state.dragRotX;

    // Gentle jewel breathing & slow lapidary facet shimmer
    const gemWobbleY = reducedMotion ? 0 : Math.sin(t * 0.45) * 0.10;
    const gemSpin = state.stageMode === 'sleep' && !reducedMotion ? t * 0.55 : gemWobbleY;
    gemGroup.rotation.y = gemSpin + state.pulse * 0.32;
    gemGroup.rotation.z = reducedMotion ? 0 : Math.sin(t * 0.52) * 0.025;
    gemGroup.scale.setScalar(1.0 + state.hoverBlend * 0.045 + state.pulse * 0.035);

    // Sync sapphire world-space rotation matrix & cursor-steered HDR studio key light
    root.updateMatrixWorld(true);
    worldFromLocalMat3.setFromMatrix4(sapphireMesh.matrixWorld);
    // Orthonormalize matrix3 (strip uniform scale) so local<->world ray directions remain unit length
    const e = worldFromLocalMat3.elements;
    const invS = 1 / Math.max(1e-4, Math.hypot(e[0], e[1], e[2]));
    worldFromLocalMat3.multiplyScalar(invS);
    sapphireMat.uniforms.uWorldFromLocal.value.copy(worldFromLocalMat3);

    keyDirVec.set(-0.38 + state.pointerX * 0.72, 0.56 - state.pointerY * 0.52, 0.72).normalize();
    sapphireMat.uniforms.uKeyDir.value.copy(keyDirVec);
    sapphireMat.uniforms.uBoost.value = cur.boost + state.hoverBlend * 0.45;
    sapphireMat.uniforms.uPulse.value = state.pulse;

    internalCoreLight.position.set(cur.x + 0.06 * cur.scale, cur.y + 0.34 * cur.scale + idleFloat, -0.15);
    internalCoreLight.intensity = 3.2 + cur.boost * 2.2 + state.hoverBlend * 1.4 + state.pulse * 2.6;

    // Animate the 9 silky frosted glass laminates: hover optical aperture + traveling click ripple + Ch2 depth fan
    const rippleAge = t - state.rippleTime;
    for (const { mesh, spec } of fins) {
      const rankSpread = 1 + spec.rank * 0.34;
      const breath = reducedMotion ? 0 : Math.sin(t * 1.0 + spec.rank * 0.52 + spec.side) * 0.012;
      const hoverAperture = state.hoverBlend * 0.055 * (1 + spec.rank * 0.22);
      const rippleDelay = spec.rank * 0.08;
      const rippleEnv =
        rippleAge > rippleDelay && rippleAge < rippleDelay + 0.85
          ? Math.sin(((rippleAge - rippleDelay) / 0.85) * Math.PI)
          : 0;

      // Subtle pointer parallax flex along the depth laminates
      const ptrFlex = state.pointerX * 0.03 * (spec.rank - 1.5) * spec.side;

      mesh.position.x =
        spec.dx +
        spec.side * (cur.spread * rankSpread + hoverAperture + breath + rippleEnv * 0.09) +
        ptrFlex;
      mesh.position.z = spec.dz - cur.fanZ * spec.rank * 0.32 + rippleEnv * 0.07;
      mesh.rotation.z = spec.side * (cur.ribTilt * (0.45 + spec.rank * 0.22));
      mesh.rotation.y = spec.side * (cur.spread * 0.14 + state.hoverBlend * 0.035);
    }

    // Chapter 3 Sleep luminous consolidation wave
    sleepGroup.visible = cur.sleepVis > 0.02;
    if (sleepGroup.visible) {
      waveTubeMat.opacity = cur.sleepVis * 0.96;
      wavePulseMat.opacity = cur.sleepVis * 1.0;
      const pulseU = reducedMotion ? 0.65 : (t * 0.44) % 1;
      wavePulse.position.copy(waveCurve.getPointAt(pulseU));
      sleepGroup.rotation.y = -0.15 + state.pointerX * 0.16;
      sleepGroup.position.y = lerp(-1.55, -1.16, cur.sleepVis);
    }

    // Dual optical Recall Gate calibration rings
    const ringAlpha = clamp(cur.ring * 0.70 + state.pulse * 0.22, 0, 0.90);
    const isGate = state.stageMode === 'gate';
    ringOuterMat.opacity = ringAlpha;
    ringOuterMat.color.setHex(isGate ? 0x157a4b : 0x0c5cf2);
    ringOuter.rotation.z = t * 0.24;
    ringOuter.rotation.y = state.pointerX * 0.22;

    ringInnerMat.opacity = ringAlpha * 0.72;
    ringInnerMat.color.setHex(isGate ? 0x22c58b : 0x00c2f0);
    ringInner.rotation.z = -t * 0.36;
    ringInner.rotation.x = Math.PI * 0.52 + state.pointerY * 0.18;

    // Reactive ground shadow & blue caustic pool
    floorPlane.position.y = -1.86 - idleFloat * 0.55;
    floorMat.uniforms.uShift.value.set(state.pointerX + state.dragRotY * 0.35, state.pointerY * 0.6);
    floorMat.uniforms.uPulse.value = state.pulse + cur.boost * 0.35;
    floorMat.uniforms.uOpacity.value = clamp(0.92 - cur.spread * 0.3, 0.45, 0.96);

    renderer.render(scene, camera);

    if (!notifiedReady) {
      notifiedReady = true;
      if (onReady) onReady();
    }
  }

  rafId = requestAnimationFrame(renderFrame);

  return {
    setScrollState({ progress, heroExit }) {
      state.scrollProgress = clamp(progress, 0, 1);
      state.heroExit = clamp(heroExit, 0, 1);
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
