/**
 * Lucid optical studio 3D WebGL scene (Three.js r170).
 * Faithfully replicates the measured 3D geometry & lighting of lucid_hero_neural_light.jpg:
 * - Z-stacked architectural frosted sea-glass double-S wave slices (6 left slices + 5 right slices),
 *   flat-milled floor bases & tops, silky rounded bevels, and sapphire subsurface scatter
 * - Broad rectangular-cushion Asscher step-cut royal sapphire (30-plane analytic GLSL 5-bounce
 *   internal raytracer with RGB chromatic dispersion & temporary emerald Recall Gate optical morph)
 * - Infinite orthogonal 45° isometric matte-alabaster block-pillar floor (near-orthographic telephoto
 *   16° lens, razor-slim hairline cracks, subtle cyan-blue seam glow, quicker hover lift, and
 *   expanding outward circular click ripple waves) continuous across the entire scrolling site.
 */
import * as THREE from 'three';

const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
const lerp = (a, b, t) => a + (b - a) * t;
const smoothstep = (t) => t * t * (3 - 2 * t);

const FLOOR_Y = -1.58;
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

/** High-contrast photographic studio softbox HDRI matching lucid_hero_neural_light.jpg lighting. */
function buildStudioEnv(renderer) {
  const w = 1024;
  const h = 512;
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d');

  // Soft overhead alabaster studio key + cool cyan-blue lower studio bounce
  const bg = ctx.createLinearGradient(0, 0, 0, h);
  bg.addColorStop(0.0, '#ffffff');
  bg.addColorStop(0.28, '#edf3f9');
  bg.addColorStop(0.48, '#bcd8ee');
  bg.addColorStop(0.60, '#1e6ec8');
  bg.addColorStop(0.76, '#0c3b96');
  bg.addColorStop(0.90, '#9acae8');
  bg.addColorStop(1.0, '#e4edf5');
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, w, h);

  const softbox = (cx, cy, rx, ry, inner, outer) => {
    ctx.save();
    ctx.translate(cx, cy);
    ctx.scale(1, ry / rx);
    const g = ctx.createRadialGradient(0, 0, rx * 0.14, 0, 0, rx);
    g.addColorStop(0, inner);
    g.addColorStop(0.55, inner);
    g.addColorStop(1, outer);
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(0, 0, rx, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  };

  softbox(w * 0.36, h * 0.14, 310, 82, 'rgba(255,255,255,0.99)', 'rgba(255,255,255,0)');
  softbox(w * 0.15, h * 0.42, 160, 120, 'rgba(130,228,255,0.90)', 'rgba(130,228,255,0)');
  softbox(w * 0.80, h * 0.28, 155, 105, 'rgba(255,255,255,0.94)', 'rgba(255,255,255,0)');
  softbox(w * 0.78, h * 0.62, 145, 95, 'rgba(28,150,248,0.88)', 'rgba(28,150,248,0)');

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
// 1. 30-PLANE RECTANGULAR-CUSHION ASSCHER SAPPHIRE (EXACT HERO GEOMETRY)
// ===========================================================================

const NUM_SAPPHIRE_PLANES = 30;

/**
 * Exact broad rectangular-cushion step-cut sapphire measured from lucid_hero_neural_light.jpg:
 * broad octagonal table (aligned nearly upright, gently tilted), deep cardinal & corner step facets,
 * and steep pavilion for authentic total internal reflection.
 */
function createCushionSapphirePlanes() {
  const raw = [];
  const add = (nx, ny, nz, d) => {
    const v = new THREE.Vector3(nx, ny, nz).normalize();
    raw.push(new THREE.Vector4(v.x, v.y, v.z, d));
  };

  // 1. Broad flat front table + deep back culet (2 planes)
  add(0, 0, 1, 0.42);
  add(0, 0, -1, 0.56);

  // 2. Four cardinal rectangular cushion girdle walls (width 0.90, height 1.16) (4 planes)
  add(1, 0, 0, 0.46);
  add(-1, 0, 0, 0.46);
  add(0, 1, 0, 0.58);
  add(0, -1, 0, 0.58);

  // 3. Four clipped cushion corner girdle chamfers (4 planes)
  for (const sx of [-1, 1]) {
    for (const sy of [-1, 1]) {
      add(sx * 0.76, sy * 0.65, 0, 0.57);
    }
  }

  // 4. Four cardinal crown bezel steps (4 planes)
  add(0.64, 0, 0.77, 0.49);
  add(-0.64, 0, 0.77, 0.49);
  add(0, 0.58, 0.81, 0.57);
  add(0, -0.58, 0.81, 0.57);

  // 5. Four corner crown chamfer facets (4 planes)
  for (const sx of [-1, 1]) {
    for (const sy of [-1, 1]) {
      add(sx * 0.52, sy * 0.44, 0.73, 0.53);
    }
  }

  // 6. Four upper crown star/table step facets (4 planes)
  add(0.32, 0, 0.95, 0.455);
  add(-0.32, 0, 0.95, 0.455);
  add(0, 0.28, 0.96, 0.485);
  add(0, -0.28, 0.96, 0.485);

  // 7. Four deep cardinal pavilion main facets (4 planes)
  add(0.68, 0, -0.73, 0.52);
  add(-0.68, 0, -0.73, 0.52);
  add(0, 0.62, -0.78, 0.60);
  add(0, -0.62, -0.78, 0.60);

  // 8. Four deep diagonal pavilion corner facets (4 planes)
  for (const sx of [-1, 1]) {
    for (const sy of [-1, 1]) {
      add(sx * 0.56, sy * 0.48, -0.67, 0.56);
    }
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
 * Analytic 5-bounce GLSL internal raytracer tuned to lucid_hero_neural_light.jpg's exact optics:
 * deep royal-cobalt central table (#0047D4), ultra-deep midnight-indigo upper-right & left steps
 * (#011352), blazing lower-right ice-cyan pavilion fire (#68D8FF / #D4F6FF), and smooth emerald
 * mineral crystal transition during Recall Gate verification.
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
    uniform float uEmerald;
    uniform mat3 uWorldFromLocal;

    varying vec3 vLocalPos;
    varying vec3 vLocalNormal;
    varying vec3 vWorldPos;
    varying vec3 vWorldNormal;

    vec3 sampleStudioEnv(vec3 dir) {
      vec3 d = normalize(dir);
      float y = d.y;
      float az = atan(d.x, d.z);

      vec3 zenith = vec3(0.94, 0.98, 1.00);
      vec3 horizon = mix(vec3(0.05, 0.24, 0.84), vec3(0.03, 0.58, 0.36), uEmerald);
      vec3 nadir = mix(vec3(0.01, 0.06, 0.34), vec3(0.01, 0.24, 0.14), uEmerald);

      vec3 col = y > 0.0
        ? mix(horizon, zenith, pow(y, 0.72))
        : mix(horizon, nadir, pow(-y, 0.54));

      // Strong dark optical studio flags matching the deep midnight bevels in lucid_hero_neural_light.jpg
      float flagR = smoothstep(0.32, 0.05, abs(az - 0.88)) * smoothstep(-0.65, 0.65, y);
      float flagL = smoothstep(0.34, 0.05, abs(az + 0.92)) * smoothstep(-0.75, 0.65, y);
      float flagB = smoothstep(0.30, 0.06, abs(abs(az) - 2.35));
      col *= (1.0 - clamp(flagR + flagL + flagB, 0.0, 0.96) * 0.95);

      // Overhead crisp white softbox
      float topBox = smoothstep(0.62, 0.94, d.y) * smoothstep(0.60, 0.14, abs(d.x));
      col += vec3(2.4, 2.7, 3.0) * topBox;

      // Cursor-steered photographic key reflector
      float keyAlign = max(dot(d, normalize(uKeyDir)), 0.0);
      vec3 keyTint = mix(vec3(1.5, 2.3, 3.1), vec3(1.3, 2.9, 2.1), uEmerald);
      col += keyTint * pow(keyAlign, 24.0) * (1.2 + uBoost * 0.45);

      // Blazing lower-right ice-cyan caustic bounce (exact signature gleam from hero render!)
      vec3 c1 = normalize(vec3(0.62, -0.44, 0.65));
      float a1 = max(dot(d, c1), 0.0);
      vec3 cTint = mix(vec3(0.45, 2.25, 3.20), vec3(0.42, 2.95, 1.95), uEmerald);
      col += cTint * pow(a1, 10.0) * 1.95;

      // Bright lower-left specular cyan caustic (where sapphire meets front glass curve!)
      vec3 c2 = normalize(vec3(-0.52, -0.48, 0.70));
      float a2 = max(dot(d, c2), 0.0);
      col += cTint * pow(a2, 14.0) * 1.65;

      // High-contrast crisp back-right white-cyan studio strip for step-cut table brilliance
      vec3 strip = normalize(vec3(0.28, 0.16, -0.94));
      col += mix(vec3(0.55, 1.55, 2.80), vec3(0.45, 2.35, 1.45), uEmerald) * pow(max(dot(d, strip), 0.0), 8.0) * 1.5;

      return col;
    }

    float fresnelSchlick(float cosTheta, float f0) {
      return f0 + (1.0 - f0) * pow(clamp(1.0 - cosTheta, 0.0, 1.0), 5.0);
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
          float fExit = fresnelSchlick(cosIn, 0.078);
          vec3 env = sampleStudioEnv(normalize(uWorldFromLocal * exitRay));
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
      float F = fresnelSchlick(cosTheta, 0.078);

      vec3 Rworld = reflect(Iworld, Nworld);
      vec3 extTint = mix(vec3(0.84, 0.96, 1.08), vec3(0.84, 1.08, 0.94), uEmerald);
      vec3 extRefl = sampleStudioEnv(Rworld) * extTint;

      vec3 sapAbsorb = vec3(4.15, 1.85, 0.12);
      vec3 emAbsorb = vec3(3.85, 0.18, 2.05);
      vec3 absorb = mix(sapAbsorb, emAbsorb, uEmerald) * (1.0 - uPulse * 0.18);
      vec3 startP = vLocalPos - Nlocal * 0.002;

      vec3 rR = refract(Ilocal, Nlocal, 1.0 / 1.756);
      vec3 rG = refract(Ilocal, Nlocal, 1.0 / 1.770);
      vec3 rB = refract(Ilocal, Nlocal, 1.0 / 1.788);

      vec3 internalFire = vec3(
        traceChannel(startP, rR, 1.756, absorb.r, 0),
        traceChannel(startP, rG, 1.770, absorb.g, 1),
        traceChannel(startP, rB, 1.788, absorb.b, 2)
      );

      internalFire *= (1.20 + uBoost * 0.25 + uPulse * 0.30);
      vec3 deepGlow = mix(vec3(0.0, 0.03, 0.15), vec3(0.0, 0.13, 0.06), uEmerald);
      internalFire += deepGlow * (0.26 + uPulse * 0.38);

      vec3 hdr = mix(internalFire, extRefl, F * 0.84);
      vec3 edgeSheen = mix(vec3(0.14, 0.68, 1.12), vec3(0.14, 1.02, 0.64), uEmerald);
      hdr += edgeSheen * pow(1.0 - cosTheta, 4.5) * 0.28;

      vec3 srgb = pow(acesToneMap(hdr * 0.96), vec3(1.0 / 2.2));
      gl_FragColor = vec4(srgb, 1.0);
    }
  `;

  return new THREE.ShaderMaterial({
    uniforms: {
      uPlanes: { value: planes },
      uKeyDir: { value: new THREE.Vector3(-0.46, 0.62, 0.64).normalize() },
      uBoost: { value: 0.0 },
      uPulse: { value: 0.0 },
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
// 2. Z-STACKED FROSTED SEA-GLASS WAVE SLICES (EXACT MEASURED HERO TOPOLOGY!)
// ===========================================================================

/**
 * Extrudes one thick, silky rounded-bevel frosted glass wave slice in XY along Z (depth ~0.088),
 * with exact flat-milled floor foot (y=-1.56) and flat-milled top crown (y=+1.56).
 * Stacking 6 slices along Z and viewing at +31° 3/4 angle replicates lucid_hero_neural_light.jpg!
 */
function createGlassWaveSliceGeometry({ controlPoints, ribbonWidth = 0.148, sliceDepth = 0.082, frontFactor = 1.0, isLeft = true }) {
  const curve = new THREE.CatmullRomCurve3(
    controlPoints.map(([x, y]) => new THREE.Vector3(x, y, 0)),
    false,
    'centripetal',
    0.5
  );

  const steps = 96;
  const leftEdge = [];
  const rightEdge = [];

  for (let i = 0; i <= steps; i++) {
    const u = i / steps;
    const p = curve.getPoint(u);
    // Slightly fuller glass body around the lower belly & sapphire embrace, clean flat horizontal ends
    const w = ribbonWidth * (0.94 + 0.12 * Math.sin(u * Math.PI));
    leftEdge.push([p.x - w * 0.5, p.y]);
    rightEdge.push([p.x + w * 0.5, p.y]);
  }

  const shape = new THREE.Shape();
  shape.moveTo(leftEdge[0][0], leftEdge[0][1]);
  for (let i = 1; i <= steps; i++) shape.lineTo(leftEdge[i][0], leftEdge[i][1]);
  shape.lineTo(rightEdge[steps][0], rightEdge[steps][1]);
  for (let i = steps - 1; i >= 0; i--) shape.lineTo(rightEdge[i][0], rightEdge[i][1]);
  shape.closePath();

  const geo = new THREE.ExtrudeGeometry(shape, {
    depth: sliceDepth,
    bevelEnabled: true,
    bevelThickness: 0.026,
    bevelSize: 0.020,
    bevelSegments: 8,
    curveSegments: 24,
  });
  geo.translate(0, 0, -sliceDepth * 0.5);

  // Sampled directly from hero_measured_grid.png:
  // - Front slices: rich translucent sea-glass aqua lower belly & luminous royal-blue sapphire bleed
  // - Rear slices: misty frosted silver-ice top & soft cyan-tinted lower curves
  const pos = geo.attributes.position;
  const norm = geo.attributes.normal;
  const colors = new Float32Array(pos.count * 3);

  const cTop = new THREE.Color().setRGB(
    lerp(0.84, 0.44, frontFactor),
    lerp(0.91, 0.80, frontFactor),
    lerp(0.95, 0.95, frontFactor)
  );
  const cMid = new THREE.Color().setRGB(
    lerp(0.64, 0.06, frontFactor),
    lerp(0.83, 0.66, frontFactor),
    lerp(0.92, 0.94, frontFactor)
  );
  const cBot = new THREE.Color().setRGB(
    lerp(0.52, 0.06, frontFactor),
    lerp(0.79, 0.64, frontFactor),
    lerp(0.90, 0.88, frontFactor)
  );
  const cSapphireBleed = new THREE.Color(0x0456e2);
  const cFrostEdge = new THREE.Color(0xeef6fb);
  const tmp = new THREE.Color();

  const gemX = 0.18;
  const gemY = 0.44;

  for (let i = 0; i < pos.count; i++) {
    const px = pos.getX(i);
    const py = pos.getY(i);
    const nx = norm.getX(i);
    const u = clamp((py + 1.56) / 3.12, 0, 1);

    if (u < 0.55) {
      tmp.copy(cBot).lerp(cMid, smoothstep(u / 0.55));
    } else {
      tmp.copy(cMid).lerp(cTop, smoothstep((u - 0.55) / 0.45));
    }

    // Deep translucent sapphire-blue internal glow bleeding into the glass cavity around the jewel
    const dGem = Math.hypot((px - gemX) * 1.2, (py - gemY) * 0.95);
    const cavityProximity = Math.exp(-dGem * dGem * 2.5);
    const bleedAmt = cavityProximity * (isLeft ? lerp(0.32, 0.88, frontFactor) : lerp(0.18, 0.55, frontFactor));
    tmp.lerp(cSapphireBleed, clamp(bleedAmt, 0, 0.88));

    // Silky frosted silver-white outer side edge matching the crisp pale vertical glass rims of the render
    const outerRim = isLeft ? smoothstep(clamp(-nx, 0, 1)) : smoothstep(clamp(nx, 0, 1));
    tmp.lerp(cFrostEdge, outerRim * lerp(0.45, 0.22, frontFactor));

    colors[i * 3] = tmp.r;
    colors[i * 3 + 1] = tmp.g;
    colors[i * 3 + 2] = tmp.b;
  }

  geo.setAttribute('color', new THREE.BufferAttribute(colors, 3));
  geo.computeVertexNormals();
  return geo;
}

// ===========================================================================
// 3. INFINITE ORTHOGONAL 45° BLOCK-PILLAR FLOOR WITH SLIMMER CRACKS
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

/**
 * Matte-alabaster orthogonal pillar shader:
 * - Parallel-lit studio alabaster blocks with crisp subtle chamfer edges
 * - Subtle cyan-blue light leaking UPWARD out of the slim vertical cracks when lifted/pulsed
 * - Seamless sRGB distance fog fading infinitely into #F3F6FA
 */
function createPillarShaderMaterial() {
  return new THREE.ShaderMaterial({
    uniforms: {
      uFogColor: { value: new THREE.Vector3(...FOG_RGB) },
      uFogNear: { value: 21.5 },
      uFogFar: { value: 36.5 },
      uFloorY: { value: FLOOR_Y },
      uSculpturePos: { value: new THREE.Vector3(0, 0, 0) },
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
      uniform float uEmerald;

      varying vec3 vWorldPos;
      varying vec3 vWorldNormal;
      varying float vLift;
      varying float vGlow;

      void main() {
        vec3 N = normalize(vWorldNormal);
        // Upper-left studio key light matching lucid_hero_neural_light.jpg
        vec3 keyDir = normalize(vec3(-0.55, 0.82, 0.45));
        float ndl = max(dot(N, keyDir), 0.0);

        vec3 topCol = vec3(0.958, 0.970, 0.984);
        vec3 sideCol = vec3(0.882, 0.910, 0.944);
        float isTop = smoothstep(0.68, 0.96, N.y);
        vec3 base = mix(sideCol, topCol, isTop);
        base *= (0.87 + 0.14 * ndl);

        // Crisp architectural chamfer highlight
        float bevelMask = smoothstep(0.16, 0.72, N.y) * (1.0 - smoothstep(0.88, 0.98, N.y));
        base += vec3(0.045, 0.06, 0.075) * bevelMask;

        // Grounded directional studio shadow trailing down-right + subtle caustic beneath sculpture
        vec2 dSh = vWorldPos.xz - (uSculpturePos.xz + vec2(0.42, -0.22));
        float sculpShadow = exp(-dot(dSh * vec2(0.70, 1.05), dSh * vec2(0.70, 1.05)) * 0.95) * 0.11 * isTop;
        base -= vec3(0.08, 0.055, 0.02) * sculpShadow;

        vec2 dCa = vWorldPos.xz - uSculpturePos.xz;
        vec3 causticTint = mix(vec3(0.04, 0.56, 0.96), vec3(0.04, 0.82, 0.50), uEmerald);
        float sculpCaustic = exp(-dot(dCa, dCa) * 1.15) * 0.14 * isTop;
        base += causticTint * sculpCaustic;

        // Subtle cyan-blue light leaking UPWARD out of the slim cracks onto raised pillar walls
        float sideFactor = 1.0 - smoothstep(0.32, 0.72, N.y);
        float seamProximity = exp(-max(0.0, vWorldPos.y - (uFloorY - 0.04)) * 6.2);
        float crackStrength = clamp(0.06 + vLift * 2.1 + vGlow * 1.5, 0.04, 1.35);
        vec3 cyanGlow = mix(vec3(0.02, 0.76, 1.00), vec3(0.06, 0.88, 0.58), uEmerald * 0.55);
        vec3 cobaltGlow = mix(vec3(0.08, 0.46, 0.96), vec3(0.04, 0.64, 0.44), uEmerald * 0.55);
        base += mix(cobaltGlow, cyanGlow, seamProximity) * sideFactor * seamProximity * crackStrength * 0.62;

        // Whisper cyan rim catch on actively lifted pillars (hover & click wave)
        base += cyanGlow * bevelMask * clamp(vLift * 0.55 + vGlow * 0.45, 0.0, 0.34) * 0.42;

        float camDist = length(cameraPosition - vWorldPos);
        float fogFactor = smoothstep(uFogNear, uFogFar, camDist);
        gl_FragColor = vec4(mix(base, uFogColor, fogFactor), 1.0);
      }
    `,
  });
}

/**
 * Infinite orthogonal floor extension + luminous hairline crack bed.
 * Draws matching 0.82-pitch orthogonal hairline tiles all the way to infinity (180x180 world plane)
 * so the floor truly extends forever beyond the 1,156 animated pillars with zero cutoff edge!
 */
function createInfiniteFloorExtensionMaterial(step) {
  return new THREE.ShaderMaterial({
    uniforms: {
      uFogColor: { value: new THREE.Vector3(...FOG_RGB) },
      uFogNear: { value: 21.0 },
      uFogFar: { value: 36.0 },
      uStep: { value: step },
      uScrollShift: { value: new THREE.Vector2(0, 0) },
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
      uniform vec2 uScrollShift;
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
        // PlaneGeometry lies in local XY -> rotated -PI/2 X maps local (x, -y) to grid (gx, gz)
        vec2 gPos = vec2(vLocalPos.x, -vLocalPos.y) - uScrollShift;
        vec2 cell = abs(fract(gPos / uStep + 0.5) - 0.5) * uStep;
        float distEdge = min(cell.x, cell.y);
        // Slim hairline crack width matching the 0.016 gap between instanced blocks
        float isCrack = 1.0 - smoothstep(0.008, 0.022, distEdge);

        float breath = 0.5 + 0.5 * sin(vWorldPos.x * 0.42 + uTime * 0.52) * cos(vWorldPos.z * 0.45 - uTime * 0.40);
        float dH = length(vWorldPos.xz - uHoverXZ);
        float hoverBloom = exp(-dH * dH * 0.42) * uHoverActive * 1.05;
        float dW = length(vWorldPos.xz - uWaveOrigin);
        float waveRing = exp(-pow(dW - uWaveRadius, 2.0) * 1.8) * uWaveStrength * 1.35;

        // Subtle cool alabaster tile face (matches instanced pillar tops seamlessly out to infinity!)
        vec3 tileCol = vec3(0.946, 0.960, 0.976);
        vec3 calmSeam = vec3(0.84, 0.90, 0.95);
        vec3 glowCyan = mix(vec3(0.04, 0.74, 0.99), vec3(0.06, 0.84, 0.56), uEmerald * 0.5);
        float energy = clamp(breath * 0.24 + hoverBloom + waveRing, 0.0, 1.35);
        vec3 seamCol = mix(calmSeam, glowCyan, clamp(energy * 0.82, 0.0, 0.96));

        // Directly under the active instanced pillars, act as the luminous crack bed; beyond them, render crisp hairline tiles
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
// 4. MAIN SCENE ORCHESTRATOR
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

  // Narrow telephoto / near-orthographic 16° lens:
  // parallel orthogonal grid lines on the infinite floor + distortion-free studio product framing!
  const camera = new THREE.PerspectiveCamera(16, window.innerWidth / window.innerHeight, 0.5, 160);
  camera.position.set(0, 4.1, 22.8);
  camera.lookAt(0, -0.18, 0);

  // Studio photography lighting rig matching lucid_hero_neural_light.jpg (upper-left softbox key)
  const hemi = new THREE.HemisphereLight(0xfafcff, 0x1654b8, 0.94);
  scene.add(hemi);

  const keyLight = new THREE.DirectionalLight(0xffffff, 2.35);
  keyLight.position.set(-6.5, 9.5, 7.2);
  scene.add(keyLight);

  const cyanRim = new THREE.DirectionalLight(0x5ae4ff, 1.85);
  cyanRim.position.set(7.2, 2.6, 5.2);
  scene.add(cyanRim);

  const backFill = new THREE.DirectionalLight(0x0a5ee8, 1.65);
  backFill.position.set(1.5, -2.5, -6.5);
  scene.add(backFill);

  const internalCoreLight = new THREE.PointLight(0x0a78ff, 3.6, 4.8, 1.7);
  internalCoreLight.position.set(0.18, 0.44, 0.04);
  scene.add(internalCoreLight);

  // =========================================================================
  // A. INFINITE ORTHOGONAL 45° ARCHITECTURAL BLOCK-PILLAR FLOOR
  // =========================================================================
  const floorGroup = new THREE.Group();
  // Clean 45° isometric orthogonal alignment so every pillar shows parallel 90° edges & equal side walls
  floorGroup.rotation.y = Math.PI * 0.25;
  scene.add(floorGroup);

  const COLS = 32;
  const ROWS = 32;
  const STEP = 0.82;
  const PILLAR_COUNT = COLS * ROWS;

  // Infinite seamless floor + luminous crack bed extending 180 x 180 units out into studio mist
  const infiniteBedMat = createInfiniteFloorExtensionMaterial(STEP);
  const infiniteBed = new THREE.Mesh(new THREE.PlaneGeometry(180, 180), infiniteBedMat);
  infiniteBed.rotation.x = -Math.PI / 2;
  infiniteBed.position.set(0, FLOOR_Y - 0.03, 0);
  floorGroup.add(infiniteBed);

  // 1,024 matte alabaster pillars with razor-slim 0.016 hairline cracks (0.804 block on 0.82 pitch)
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
      pillarBase.push({
        gx,
        gz,
        phase: (c * 0.57 + r * 0.73) + Math.sin(c * 1.1 + r * 0.85) * 0.65,
        freq: 0.48 + ((c * 7 + r * 11) % 5) * 0.07,
      });
    }
  }
  const dummyObj = new THREE.Object3D();
  const COS45 = Math.SQRT1_2;

  // =========================================================================
  // B. MEASURED HERO SCULPTURE: CUSHION SAPPHIRE + 11 Z-STACKED FROSTED SLICES
  // =========================================================================
  const root = new THREE.Group();
  scene.add(root);

  // Broad rectangular-cushion Asscher sapphire nested snugly inside the glass wave pocket
  const planes = createCushionSapphirePlanes();
  const sapphireGeo = buildConvexGeometryFromPlanes(planes);
  const sapphireMat = createRaytracedSapphireMaterial(planes);
  const sapphireMesh = new THREE.Mesh(sapphireGeo, sapphireMat);

  const gemGroup = new THREE.Group();
  gemGroup.position.set(0.24, 0.44, 0.06);
  gemGroup.rotation.z = 0.18; // Exact gentle cushion tilt measured from hero_measured_grid.png
  gemGroup.add(sapphireMesh);
  root.add(gemGroup);

  const slicesGroup = new THREE.Group();
  root.add(slicesGroup);

  // Exact measured XY profiles from hero_measured_grid.png (flat floor at y=-1.56, flat top at y=+1.56!)
  const leftWavePts = [
    [-0.34, -1.56],
    [-0.50, -1.20],
    [-0.48, -0.88],
    [-0.22, -0.52],
    [-0.06, -0.12],
    [-0.26,  0.26],
    [-0.42,  0.62],
    [-0.14,  0.96],
    [ 0.12,  1.28],
    [ 0.16,  1.56],
  ];

  const rightWavePts = [
    [0.46, -1.56],
    [0.32, -1.12],
    [0.22, -0.72],
    [0.30, -0.26],
    [0.52,  0.14],
    [0.68,  0.52],
    [0.56,  0.94],
    [0.46,  1.28],
    [0.52,  1.56],
  ];

  // 6 parallel left slices stacked along Z (front-to-back) + 5 parallel right slices stacked along Z
  const sliceSpecs = [
    // Left stack (z = +0.45 front-most vibrant cyan-blue -> z = -0.45 rear-most frosted silver-ice)
    { isLeft: true,  idx: 0, z:  0.45, frontFactor: 1.00, rough: 0.28, trans: 0.74, atten: 0x0a7ce6 },
    { isLeft: true,  idx: 1, z:  0.27, frontFactor: 0.80, rough: 0.33, trans: 0.77, atten: 0x26a6e8 },
    { isLeft: true,  idx: 2, z:  0.09, frontFactor: 0.60, rough: 0.37, trans: 0.80, atten: 0x4ec2ec },
    { isLeft: true,  idx: 3, z: -0.09, frontFactor: 0.42, rough: 0.41, trans: 0.82, atten: 0x78d4f0 },
    { isLeft: true,  idx: 4, z: -0.27, frontFactor: 0.24, rough: 0.45, trans: 0.85, atten: 0xa2e2f5 },
    { isLeft: true,  idx: 5, z: -0.45, frontFactor: 0.08, rough: 0.48, trans: 0.87, atten: 0xc8ecf8 },
    // Right stack framing the sapphire's right bevel cleanly
    { isLeft: false, idx: 0, z:  0.34, frontFactor: 0.90, rough: 0.32, trans: 0.76, atten: 0x1c94e8 },
    { isLeft: false, idx: 1, z:  0.16, frontFactor: 0.68, rough: 0.36, trans: 0.79, atten: 0x48bced },
    { isLeft: false, idx: 2, z: -0.02, frontFactor: 0.48, rough: 0.40, trans: 0.82, atten: 0x76d2f2 },
    { isLeft: false, idx: 3, z: -0.20, frontFactor: 0.28, rough: 0.44, trans: 0.85, atten: 0xa2e2f6 },
    { isLeft: false, idx: 4, z: -0.38, frontFactor: 0.10, rough: 0.48, trans: 0.87, atten: 0xc8edf9 },
  ];

  const slices = sliceSpecs.map((spec) => {
    const geo = createGlassWaveSliceGeometry({
      controlPoints: spec.isLeft ? leftWavePts : rightWavePts,
      ribbonWidth: spec.isLeft ? 0.148 : 0.136,
      sliceDepth: 0.082,
      frontFactor: spec.frontFactor,
      isLeft: spec.isLeft,
    });
    const baseAtten = new THREE.Color(spec.atten);
    const mat = new THREE.MeshPhysicalMaterial({
      color: new THREE.Color(0xffffff),
      vertexColors: true,
      roughness: spec.rough,
      metalness: 0.0,
      ior: 1.47,
      transmission: spec.trans,
      thickness: 0.48,
      attenuationColor: baseAtten.clone(),
      attenuationDistance: 1.25,
      clearcoat: 0.30,
      clearcoatRoughness: 0.36,
      sheen: 0.60,
      sheenRoughness: 0.52,
      sheenColor: new THREE.Color(0xf2faff),
      envMapIntensity: 1.20,
    });
    const mesh = new THREE.Mesh(geo, mat);
    mesh.position.set(0, 0, spec.z);
    slicesGroup.add(mesh);
    return { mesh, mat, spec, baseAtten };
  });

  // =========================================================================
  // REACTIVE STATE, RAYCAST FLOOR HOVER & CIRCULAR CLICK RIPPLE WAVES
  // =========================================================================
  const raycaster = new THREE.Raycaster();
  const pointerNDC = new THREE.Vector2(99, 99);
  const floorPlaneMath = new THREE.Plane(new THREE.Vector3(0, 1, 0), -FLOOR_Y);
  const hoverFloorPt = new THREE.Vector3(99, FLOOR_Y, 99);
  const frustum = { halfW: 5.0, halfH: 3.1 };
  const clickWaves = [];

  const state = {
    scrollProgress: 0,
    scrollY: 0,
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
    lastClientX: 0,
    lastClientY: 0,
    hoveringGem: false,
    hoverBlend: 0,
    pulse: 0,
    rippleTime: -10,
    emeraldFlashStart: -100,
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
    const dist = isMobile() ? 20.5 : 22.8;
    camera.position.set(0, isMobile() ? 3.2 : 4.1, dist);
    camera.lookAt(0, isMobile() ? -0.10 : -0.18, 0);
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
      state.dragRotX = clamp(state.dragRotX + state.velX, -0.65, 0.65);
      state.lastClientX = e.clientX;
      state.lastClientY = e.clientY;
    }
  });

  window.addEventListener('pointerleave', () => {
    state.pointerActive = false;
  });

  window.addEventListener('pointerup', () => {
    state.dragging = false;
    document.body.classList.remove('is-dragging-3d');
  });

  window.addEventListener('pointerdown', (e) => {
    const tag = (e.target && e.target.tagName) || '';
    if (!['A', 'INPUT'].includes(tag)) {
      spawnFloorClickWave(e.clientX, e.clientY);
    }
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

  /** Frustum-locked sculpture poses with exact +31° 3/4 view matching lucid_hero_neural_light.jpg */
  function computePose() {
    const mobile = isMobile();
    const hw = frustum.halfW;
    const colX = mobile ? 0 : hw * 0.50;
    const maxColScale = mobile ? 0.88 : clamp((hw * 0.36) / 1.05, 0.78, 1.08);
    const heroScale = mobile ? 0.88 : clamp((frustum.halfH * 0.56) / 1.56, 0.78, 0.98);

    const p = clamp(state.scrollProgress, 0, 1);
    const hOut = smoothstep(state.heroExit);

    let x = 0;
    // +0.46 rad (+26°) fans the 6 Z-stacked slices cleanly left while opening the bold royal sapphire face!
    let rotY = 0.46;
    let rotX = 0.0;
    let sliceExpand = 0.0;
    let scale = heroScale;
    let boost = 0.0;

    if (p < 0.36) {
      const u = smoothstep(clamp(p / 0.36, 0, 1));
      x = lerp(0, colX, hOut);
      scale = lerp(heroScale, maxColScale, hOut);
      rotY = lerp(0.46, 0.32, u);
      sliceExpand = lerp(0.0, 0.09, u);
    } else if (p < 0.72) {
      const u = smoothstep(clamp((p - 0.36) / 0.24, 0, 1));
      x = lerp(colX, -colX, u);
      scale = maxColScale;
      rotY = lerp(0.32, 0.50, u);
      sliceExpand = lerp(0.09, 0.0, u);
      boost = lerp(0.0, 0.24, u);
    } else {
      const u = smoothstep(clamp((p - 0.72) / 0.22, 0, 1));
      x = lerp(-colX, colX, u);
      scale = maxColScale * 0.98;
      rotY = lerp(0.50, 0.44, u);
      sliceExpand = 0.0;
      boost = lerp(0.24, 0.12, u);
    }

    if (state.stageMode === 'wake') {
      sliceExpand = 0.08;
      boost = 0.18;
    } else if (state.stageMode === 'sleep') {
      sliceExpand = -0.025;
      boost = 0.52;
      rotY = 0.46;
    } else if (state.stageMode === 'gate') {
      sliceExpand = 0.0;
      boost = 0.42;
      rotY = 0.52;
    }

    return { x, scale, rotY, rotX, sliceExpand, boost };
  }

  const cur = {
    x: 0, scale: 0.90, rotY: 0.46, rotX: 0.0, sliceExpand: 0, boost: 0,
  };

  const startTime = performance.now();
  let rafId = 0;
  let notifiedReady = false;
  let frameCount = 0;
  const worldFromLocalMat3 = new THREE.Matrix3();
  const keyDirVec = new THREE.Vector3();
  const emeraldTintCol = new THREE.Color(0x0ea86e);
  const emeraldCoreCol = new THREE.Color(0x00c878);
  const sapphireCoreCol = new THREE.Color(0x0a78ff);

  function renderFrame(now) {
    rafId = requestAnimationFrame(renderFrame);
    const t = (now - startTime) * 0.001;
    const pose = computePose();

    const posK = reducedMotion ? 0.45 : 0.20;
    const k = reducedMotion ? 0.28 : 0.10;
    cur.x = lerp(cur.x, pose.x, posK);
    cur.scale = lerp(cur.scale, pose.scale, posK);
    cur.rotY = lerp(cur.rotY, pose.rotY, k);
    cur.rotX = lerp(cur.rotX, pose.rotX, k);
    cur.sliceExpand = lerp(cur.sliceExpand, pose.sliceExpand, k);
    cur.boost = lerp(cur.boost, pose.boost, k);

    state.pointerX = lerp(state.pointerX, state.targetPointerX, 0.09);
    state.pointerY = lerp(state.pointerY, state.targetPointerY, 0.09);

    if (!state.dragging) {
      state.velY *= 0.92;
      state.velX *= 0.92;
      state.dragRotY += state.velY;
      state.dragRotX = clamp(state.dragRotX + state.velX, -0.65, 0.65);
      state.dragRotY = lerp(state.dragRotY, 0, 0.015);
      state.dragRotX = lerp(state.dragRotX, 0, 0.015);
    }
    state.pulse = Math.max(0, state.pulse - 0.015);

    // Temporary emerald crystal verification transition (turns emerald ~2.2s then smoothly returns to sapphire)
    const emAge = t - state.emeraldFlashStart;
    let emTarget = 0.0;
    if (emAge >= 0 && emAge < 3.9) {
      if (emAge < 0.55) {
        emTarget = smoothstep(emAge / 0.55);
      } else if (emAge < 2.65) {
        emTarget = 1.0;
      } else {
        emTarget = 1.0 - smoothstep((emAge - 2.65) / 1.25);
      }
    }
    state.emeraldBlend = lerp(state.emeraldBlend, emTarget, 0.12);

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

    // Ground the flat milled glass feet cleanly on FLOOR_Y!
    const groundedY = FLOOR_Y + 1.56 * cur.scale + 0.04;
    root.position.set(cur.x, groundedY, 0);
    root.scale.setScalar(cur.scale);
    root.rotation.y = cur.rotY + state.pointerX * 0.22 + state.dragRotY;
    root.rotation.x = cur.rotX + state.pointerY * 0.08 + state.dragRotX;

    // Gentle living sapphire motion inside its glass embrace
    const gemWobble = reducedMotion ? 0 : Math.sin(t * 0.45) * 0.06;
    const gemSpin = state.stageMode === 'sleep' && !reducedMotion ? t * 0.35 : gemWobble;
    gemGroup.rotation.y = gemSpin + state.pulse * 0.22;
    gemGroup.rotation.z = 0.18 + (reducedMotion ? 0 : Math.sin(t * 0.5) * 0.015);
    gemGroup.scale.setScalar(0.96 * (1.0 + state.hoverBlend * 0.03 + state.pulse * 0.025));

    root.updateMatrixWorld(true);
    worldFromLocalMat3.setFromMatrix4(sapphireMesh.matrixWorld);
    const e = worldFromLocalMat3.elements;
    const invS = 1 / Math.max(1e-4, Math.hypot(e[0], e[1], e[2]));
    worldFromLocalMat3.multiplyScalar(invS);
    sapphireMat.uniforms.uWorldFromLocal.value.copy(worldFromLocalMat3);

    keyDirVec.set(-0.44 + state.pointerX * 0.65, 0.58 - state.pointerY * 0.45, 0.68).normalize();
    sapphireMat.uniforms.uKeyDir.value.copy(keyDirVec);
    sapphireMat.uniforms.uBoost.value = cur.boost + state.hoverBlend * 0.40;
    sapphireMat.uniforms.uPulse.value = state.pulse;
    sapphireMat.uniforms.uEmerald.value = state.emeraldBlend;

    internalCoreLight.color.copy(sapphireCoreCol).lerp(emeraldCoreCol, state.emeraldBlend);
    internalCoreLight.position.set(cur.x + 0.16 * cur.scale, groundedY + 0.44 * cur.scale, 0.08);
    internalCoreLight.intensity = 3.4 + cur.boost * 2.0 + state.hoverBlend * 1.2 + state.pulse * 2.2;

    // Animate the 11 Z-stacked frosted glass wave slices (breathing depth + click ripple)
    const rippleAge = t - state.rippleTime;
    for (const { mesh, mat, spec, baseAtten } of slices) {
      const zRank = spec.idx - (spec.isLeft ? 2.5 : 2.0);
      const breath = reducedMotion ? 0 : Math.sin(t * 0.9 + spec.idx * 0.55) * 0.008;
      const rippleDelay = spec.idx * 0.075;
      const rippleEnv =
        rippleAge > rippleDelay && rippleAge < rippleDelay + 0.80
          ? Math.sin(((rippleAge - rippleDelay) / 0.80) * Math.PI)
          : 0;

      mesh.position.z = spec.z + zRank * (cur.sliceExpand + state.hoverBlend * 0.025) + breath + rippleEnv * 0.04;
      mesh.position.x = (spec.isLeft ? -1 : 1) * (cur.sliceExpand * 0.35 + rippleEnv * 0.045);

      if (spec.frontFactor > 0.5) {
        mat.attenuationColor.copy(baseAtten).lerp(emeraldTintCol, state.emeraldBlend * spec.frontFactor * 0.72);
      }
    }

    // =========================================================================
    // UPDATE INFINITE ORTHOGONAL 45° BLOCK-PILLAR FLOOR
    // =========================================================================
    // Seamless diagonal wrap along the 45° rotated floor axes matching page scroll
    const scrollDist = state.scrollY * 0.0022;
    const shiftU = ((scrollDist * COS45) % STEP + STEP) % STEP;
    const shiftV = ((scrollDist * COS45) % STEP + STEP) % STEP;

    while (clickWaves.length > 0 && t - clickWaves[0].startTime > 3.8) {
      clickWaves.shift();
    }

    const latestWave = clickWaves.length > 0 ? clickWaves[clickWaves.length - 1] : null;
    if (latestWave) {
      const wAge = t - latestWave.startTime;
      infiniteBedMat.uniforms.uWaveOrigin.value.set(latestWave.x, latestWave.z);
      infiniteBedMat.uniforms.uWaveRadius.value = wAge * 5.6;
      infiniteBedMat.uniforms.uWaveStrength.value = Math.exp(-wAge * 0.88);
    } else {
      infiniteBedMat.uniforms.uWaveStrength.value = 0.0;
    }
    infiniteBedMat.uniforms.uScrollShift.value.set(shiftU, shiftV);
    infiniteBedMat.uniforms.uHoverXZ.value.set(hoverFloorPt.x, hoverFloorPt.z);
    infiniteBedMat.uniforms.uHoverActive.value = state.pointerActive ? 1.0 : 0.0;
    infiniteBedMat.uniforms.uEmerald.value = state.emeraldBlend;
    infiniteBedMat.uniforms.uTime.value = t;

    pillarMat.uniforms.uSculpturePos.value.set(cur.x, FLOOR_Y, 0);
    pillarMat.uniforms.uEmerald.value = state.emeraldBlend;

    const liftAttr = pillarGeo.attributes.aLift;
    const glowAttr = pillarGeo.attributes.aGlow;

    for (let i = 0; i < PILLAR_COUNT; i++) {
      const b = pillarBase[i];
      const lx = b.gx + shiftU;
      const lz = b.gz + shiftV;

      // Convert local 45°-rotated grid (lx, lz) to world (wx, wz) for accurate cursor hover & circular click ripples!
      const wx = lx * COS45 + lz * COS45;
      const wz = -lx * COS45 + lz * COS45;

      // Keep blocks immediately under the sculpture feet serene & flat
      const dFoot = Math.hypot(wx - cur.x, wz);
      const footCalm = smoothstep(clamp((dFoot - 0.95) / 1.35, 0, 1));

      // Slow organic architectural pulse
      const slowWave = reducedMotion
        ? 0.03
        : (Math.sin(t * b.freq + b.phase) * 0.5 + 0.5) * 0.14 *
          (0.65 + 0.35 * Math.sin(wx * 0.35 - wz * 0.32 + t * 0.30));

      let targetLift = slowWave * (0.20 + 0.80 * footCalm);
      let targetGlow = slowWave * 1.45;
      let springK = 0.052;

      // Lift slightly more quickly when cursor hovers above pillars
      if (state.pointerActive) {
        const dH = Math.hypot(wx - hoverFloorPt.x, wz - hoverFloorPt.z);
        if (dH < 2.6) {
          const hEnv = Math.exp(-(dH * dH) / 1.85);
          targetLift += hEnv * 0.28 * (0.30 + 0.70 * footCalm);
          targetGlow += hEnv * 1.05;
          springK = lerp(springK, 0.25, hEnv);
        }
      }

      // Circular outward ripple wave on click
      for (let w = 0; w < clickWaves.length; w++) {
        const cw = clickWaves[w];
        const age = t - cw.startTime;
        const radius = age * 5.6;
        const dist = Math.hypot(wx - cw.x, wz - cw.z);
        const ring = Math.exp(-Math.pow(dist - radius, 2.0) / 0.58) * Math.exp(-age * 0.80);
        if (ring > 0.005) {
          targetLift += ring * 0.44 * (0.40 + 0.60 * footCalm);
          targetGlow += ring * 1.45;
          springK = Math.max(springK, 0.30);
        }
      }

      pillarCurrentLift[i] = lerp(pillarCurrentLift[i], targetLift, reducedMotion ? 0.35 : springK);
      pillarCurrentGlow[i] = lerp(pillarCurrentGlow[i], targetGlow, reducedMotion ? 0.35 : Math.max(springK, 0.12));

      const lift = pillarCurrentLift[i];
      dummyObj.position.set(lx, FLOOR_Y + lift, lz);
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
    setScrollState({ progress, heroExit, scrollY }) {
      state.scrollProgress = clamp(progress, 0, 1);
      state.heroExit = clamp(heroExit, 0, 1);
      state.scrollY = scrollY || 0;
    },
    setStageMode(mode) {
      const prev = state.stageMode;
      state.stageMode = mode;
      state.pulse = 0.85;
      state.rippleTime = (performance.now() - startTime) * 0.001;
      if (mode === 'gate') {
        state.emeraldFlashStart = (performance.now() - startTime) * 0.001;
        spawnFloorClickWave(null, null);
      } else if (prev === 'gate' && mode !== 'gate') {
        state.emeraldFlashStart = -100;
      }
    },
    triggerPulse() {
      state.pulse = 1.0;
      state.rippleTime = (performance.now() - startTime) * 0.001;
      spawnFloorClickWave(null, null);
    },
    dispose() {
      cancelAnimationFrame(rafId);
      renderer.dispose();
    },
  };
}
