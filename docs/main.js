import { initLucidScene } from './scene.js';

const SPECIMENS = {
  wake: {
    title: 'wake / coding v1',
    metric: '22.4 tok/s at 32K context',
    code: [
      '│ Add progressive boss scaling and a reusable sprite skill',
      '  ┊ Checking workspace files and 2 active recovery memories',
      '  ● read_lines   js/world.js (1-120)',
      '  ● load_skill   skill-creator',
      '  ● write_file   .lucid/skills/pixel-sprites/SKILL.md',
      '  ✓ run_cmd      node test/headless.js -> 8/8 passed',
    ].join('\n'),
  },
  sleep: {
    title: 'dream / coding v1 to v2',
    metric: 'loss 2.79 to 1.16 (5.5 / 8.0 GB)',
    code: [
      'Stage A  Deterministic triage: 12 verified runs, 4 DPO pairs',
      'Stage B  Replay buffer mix: 20% prior consolidated anchors',
      'Stage C  Isolated 4-bit NF4 QLoRA (TF32 + SDPA, rank 16)',
      'Export   PEFT -> adapter.gguf (63.0 MB, 504 tensors)',
      'VRAM     Subprocess exited -> 100% CUDA memory reclaimed',
    ].join('\n'),
  },
  gate: {
    title: 'recall gate / memory off',
    metric: '4/4 passed, 0 regressions',
    code: [
      'Sandbox  Isolated workspace copy, active memories off',
      'Anchor 1 ledger formatting & rounding     PASS (0 retries)',
      'Anchor 2 multi-tag aggregation            PASS (0 retries)',
      'New #1   daily totals without hints       PASS (0 retries)',
      'Verdict  Promoted coding v2, pruned 2 absorbed memories',
    ].join('\n'),
  },
};

const canvas = document.getElementById('lucid-stage');
const stageWrap = document.querySelector('.stage-wrap');
const heroFoot = document.getElementById('hero-foot');
const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

const sceneCtrl = initLucidScene(canvas, {
  onReady() {
    stageWrap.classList.add('is-ready');
  },
});

if (!sceneCtrl) {
  stageWrap.classList.add('is-fallback');
}

// Slide-up scroll reveal choreography so page elements rise cleanly over the living pillar floor
const slideEls = Array.from(document.querySelectorAll('.slide-up'));
if (reducedMotion || !('IntersectionObserver' in window)) {
  for (const el of slideEls) el.classList.add('is-visible');
} else {
  const revealObs = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (entry.isIntersecting) {
          entry.target.classList.add('is-visible');
        }
      }
    },
    { threshold: 0.08, rootMargin: '0px 0px -30px 0px' }
  );
  for (const el of slideEls) revealObs.observe(el);
}

const chapters = Array.from(document.querySelectorAll('.chapter'));
const railDots = Array.from(document.querySelectorAll('.rail-dot'));
const howSection = document.getElementById('how');
let userPinnedStage = false;
let currentStage = 'wake';
let stageActiveInHow = false;

// Cached layout geometry so scrolling never triggers forced synchronous reflows
let layoutCache = {
  vh: Math.max(1, window.innerHeight),
  desktop: window.innerWidth >= 960,
  maxScroll: 1,
  chapters: [],
  howTop: 0,
  howHeight: 1,
};

function measureLayout() {
  const vh = Math.max(1, window.innerHeight);
  layoutCache = {
    vh,
    desktop: window.innerWidth >= 960,
    maxScroll: Math.max(1, document.documentElement.scrollHeight - vh),
    chapters: chapters.map((ch) => ({
      top: ch.offsetTop,
      key: ch.dataset.chapter || 'hero',
    })),
    howTop: howSection ? howSection.offsetTop : 0,
    howHeight: howSection ? Math.max(1, howSection.offsetHeight) : 1,
  };
}

let lastScrolled = null;
let lastRailKey = '';
let lastHeroFade = '';
let lastHeroPE = '';

function updateActiveRail(scrollY, vh) {
  const probeY = scrollY + vh * 0.42;
  let activeKey = 'hero';
  const chs = layoutCache.chapters;
  for (let i = 0; i < chs.length; i++) {
    if (probeY >= chs[i].top) activeKey = chs[i].key;
  }
  if (activeKey === lastRailKey) return;
  lastRailKey = activeKey;
  for (let i = 0; i < railDots.length; i++) {
    railDots[i].classList.toggle('is-active', railDots[i].dataset.rail === activeKey);
  }
}

function syncScroll() {
  const scrollY = window.scrollY;
  const { vh, desktop, maxScroll, howTop, howHeight } = layoutCache;

  const isScrolled = scrollY > 110;
  if (isScrolled !== lastScrolled) {
    lastScrolled = isScrolled;
    document.body.classList.toggle('is-scrolled', isScrolled);
  }
  updateActiveRail(scrollY, vh);

  // Immediately clear the centered Hero footer & glide the 3D crystal right as soon as user starts scrolling
  const heroExit = Math.max(0, Math.min(1, scrollY / (vh * 0.34)));
  if (heroFoot && desktop) {
    const fade = Math.max(0, 1 - heroExit * 2.1);
    const fadeStr = fade.toFixed(3);
    const peStr = fade > 0.25 ? '' : 'none';
    if (fadeStr !== lastHeroFade) {
      lastHeroFade = fadeStr;
      heroFoot.style.opacity = fadeStr;
    }
    if (peStr !== lastHeroPE) {
      lastHeroPE = peStr;
      heroFoot.style.pointerEvents = peStr;
    }
  } else if (heroFoot && (lastHeroFade !== '' || lastHeroPE !== '')) {
    lastHeroFade = '';
    lastHeroPE = '';
    heroFoot.style.opacity = '';
    heroFoot.style.pointerEvents = '';
  }

  if (!sceneCtrl) return;

  // Smooth emerald envelope computed from cached layout offsets (zero DOM layout reads!)
  let howEmerald = 0;
  if (howSection) {
    const rectTop = howTop - scrollY;
    const rectBottom = rectTop + howHeight;
    const clamp01 = (v) => Math.max(0, Math.min(1, v));
    const smooth = (t) => t * t * (3 - 2 * t);
    const enter = smooth(clamp01((vh * 0.85 - rectTop) / Math.max(1, vh * 0.65)));
    const exit = smooth(clamp01((rectBottom - vh * 0.12) / Math.max(1, vh * 0.60)));
    howEmerald = enter * exit;

    const inHow = rectTop < vh * 0.55 && rectBottom > vh * 0.35;
    if (inHow) {
      stageActiveInHow = true;
      if (!userPinnedStage) {
        const sub = (vh * 0.45 - rectTop) / Math.max(1, howHeight * 0.65);
        const nextStage = sub < 0.36 ? 'wake' : sub < 0.72 ? 'sleep' : 'gate';
        if (nextStage !== currentStage) {
          activatePhase(nextStage, { userTriggered: false, sync3D: true });
        }
      }
    } else if (stageActiveInHow) {
      stageActiveInHow = false;
      userPinnedStage = false;
      sceneCtrl.setStageMode('auto');
    }
  }

  sceneCtrl.setScrollState({
    progress: scrollY / maxScroll,
    heroExit,
    howEmerald,
  });
}

let scrollRaf = 0;
function scheduleScrollSync() {
  if (scrollRaf) return;
  scrollRaf = requestAnimationFrame(() => {
    scrollRaf = 0;
    syncScroll();
  });
}

const phaseItems = Array.from(document.querySelectorAll('.phase-item'));
const titleEl = document.getElementById('specimen-title');
const metricEl = document.getElementById('specimen-metric');
const codeEl = document.getElementById('specimen-code');

measureLayout();
window.addEventListener('scroll', scheduleScrollSync, { passive: true });
window.addEventListener('resize', () => {
  measureLayout();
  syncScroll();
}, { passive: true });
window.addEventListener('load', () => {
  measureLayout();
  syncScroll();
});
syncScroll();

function activatePhase(stage, { userTriggered = false, sync3D = false } = {}) {
  currentStage = stage;
  for (const item of phaseItems) {
    const active = item.dataset.stage === stage;
    item.classList.toggle('is-active', active);
    const btn = item.querySelector('.phase-trigger');
    if (btn) btn.setAttribute('aria-selected', active ? 'true' : 'false');
  }
  const spec = SPECIMENS[stage];
  if (spec) {
    titleEl.textContent = spec.title;
    metricEl.textContent = spec.metric;
    codeEl.textContent = spec.code;
  }
  if (sceneCtrl && (userTriggered || sync3D)) {
    sceneCtrl.setStageMode(stage);
  }
  // Phase expansion changes #how height slightly; refresh cached offsets cleanly once
  measureLayout();
}

for (const item of phaseItems) {
  const btn = item.querySelector('.phase-trigger');
  if (!btn) continue;
  btn.addEventListener('click', () => {
    userPinnedStage = true;
    activatePhase(item.dataset.stage, { userTriggered: true });
  });
}

// Tactile 3D pointer perspective tilt + cursor specular blue frost sheen on foggy glass cards
if (!reducedMotion) {
  const tiltEls = Array.from(document.querySelectorAll('.glass-tilt'));
  for (const el of tiltEls) {
    let cachedRect = null;
    let tiltRaf = 0;
    let lastX = 0;
    let lastY = 0;

    el.addEventListener('pointerenter', () => {
      cachedRect = el.getBoundingClientRect();
    });
    el.addEventListener('pointermove', (e) => {
      lastX = e.clientX;
      lastY = e.clientY;
      if (tiltRaf) return;
      tiltRaf = requestAnimationFrame(() => {
        tiltRaf = 0;
        const r = cachedRect || el.getBoundingClientRect();
        cachedRect = r;
        const px = Math.max(0, Math.min(1, (lastX - r.left) / Math.max(1, r.width)));
        const py = Math.max(0, Math.min(1, (lastY - r.top) / Math.max(1, r.height)));
        const rx = (0.5 - py) * 6.0;
        const ry = (px - 0.5) * 7.5;
        el.classList.add('is-tilting');
        el.style.setProperty('--rx', `${rx.toFixed(2)}deg`);
        el.style.setProperty('--ry', `${ry.toFixed(2)}deg`);
        el.style.setProperty('--mx', `${(px * 100).toFixed(1)}%`);
        el.style.setProperty('--my', `${(py * 100).toFixed(1)}%`);
      });
    });
    el.addEventListener('pointerleave', () => {
      cachedRect = null;
      if (tiltRaf) {
        cancelAnimationFrame(tiltRaf);
        tiltRaf = 0;
      }
      el.classList.remove('is-tilting');
      el.style.setProperty('--rx', '0deg');
      el.style.setProperty('--ry', '0deg');
    });
    if (el.classList.contains('metric')) {
      el.addEventListener('click', () => {
        if (sceneCtrl) sceneCtrl.triggerPulse();
      });
    }
  }
  window.addEventListener('scroll', () => {
    // Clear hover tilt smoothly if user scrolls away while hovering
    for (let i = 0; i < tiltEls.length; i++) {
      if (tiltEls[i].classList.contains('is-tilting')) {
        tiltEls[i].classList.remove('is-tilting');
      }
    }
  }, { passive: true });
}

// Copy install snippet button
const copyBtn = document.getElementById('copy-btn');
const installCmd = document.getElementById('install-cmd');
if (copyBtn && installCmd) {
  copyBtn.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(installCmd.textContent.trim());
      copyBtn.textContent = 'Copied';
      if (sceneCtrl) sceneCtrl.triggerPulse();
      setTimeout(() => {
        copyBtn.textContent = 'Copy';
      }, 1800);
    } catch {
      copyBtn.textContent = 'Select text';
      setTimeout(() => {
        copyBtn.textContent = 'Copy';
      }, 1800);
    }
  });
}
