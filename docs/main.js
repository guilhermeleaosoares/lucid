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
      'Stage A  Deterministic triage: 12 verified episodes, 4 DPO pairs',
      'Stage B  Replay buffer mix: 20% prior consolidated anchors',
      'Stage C  Isolated 4-bit NF4 QLoRA (TF32 + SDPA, rank 16)',
      'Export   PEFT safetensors -> adapter.gguf (63.0 MB, 504 tensors)',
      'VRAM     Subprocess exited -> 100% CUDA memory reclaimed',
    ].join('\n'),
  },
  gate: {
    title: 'recall gate / memory off',
    metric: '4/4 passed, 0 regressions',
    code: [
      'Sandbox  Isolated workspace copy, active memories disabled',
      'Anchor 1 ledger formatting and rounding         PASS (0 retries)',
      'Anchor 2 multi-tag aggregation                  PASS (0 retries)',
      'New #1   daily totals without memory hints      PASS (0 retries)',
      'Verdict  Promoted coding v2, pruned 2 absorbed memories',
    ].join('\n'),
  },
};

const canvas = document.getElementById('lucid-stage');
const stageWrap = document.querySelector('.stage-wrap');
const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

const sceneCtrl = initLucidScene(canvas, {
  onReady() {
    stageWrap.classList.add('is-ready');
  },
});

if (!sceneCtrl) {
  stageWrap.classList.add('is-fallback');
}

// Chapter tracking, header reveal, and continuous 3D scroll choreography
const chapters = Array.from(document.querySelectorAll('.chapter'));
const railDots = Array.from(document.querySelectorAll('.rail-dot'));
const howSection = document.getElementById('how');
let userPinnedStage = false;
let currentStage = 'wake';

function updateActiveRail() {
  const probeY = window.scrollY + window.innerHeight * 0.42;
  let activeKey = 'hero';
  for (const ch of chapters) {
    if (probeY >= ch.offsetTop) {
      activeKey = ch.dataset.chapter || activeKey;
    }
  }
  for (const dot of railDots) {
    dot.classList.toggle('is-active', dot.dataset.rail === activeKey);
  }
}

function syncScroll() {
  const scrollY = window.scrollY;
  document.body.classList.toggle('is-scrolled', scrollY > 140);
  updateActiveRail();

  if (!sceneCtrl) return;
  const maxScroll = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
  sceneCtrl.setScrollProgress(scrollY / maxScroll);

  // When scrolling inside Chapter 3 without a manual tab lock, auto-step Wake -> Sleep -> Gate
  if (howSection && !userPinnedStage) {
    const rect = howSection.getBoundingClientRect();
    const vh = window.innerHeight;
    if (rect.top < vh * 0.65 && rect.bottom > vh * 0.25) {
      const sub = (vh * 0.5 - rect.top) / Math.max(1, rect.height * 0.72);
      const nextStage = sub < 0.36 ? 'wake' : sub < 0.72 ? 'sleep' : 'gate';
      if (nextStage !== currentStage) {
        activatePhase(nextStage, { userTriggered: false, sync3D: true });
      }
    }
  }
}

window.addEventListener('scroll', syncScroll, { passive: true });
window.addEventListener('resize', syncScroll, { passive: true });
syncScroll();

// Interactive Wake / Sleep / Recall Gate selector wired directly into the 3D sculpture
const phaseItems = Array.from(document.querySelectorAll('.phase-item'));
const titleEl = document.getElementById('specimen-title');
const metricEl = document.getElementById('specimen-metric');
const codeEl = document.getElementById('specimen-code');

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
}

for (const item of phaseItems) {
  const btn = item.querySelector('.phase-trigger');
  if (!btn) continue;
  btn.addEventListener('click', () => {
    userPinnedStage = true;
    activatePhase(item.dataset.stage, { userTriggered: true });
  });
}

// Release Chapter 3 stage override smoothly when scrolling out of Chapter 3
if (howSection && 'IntersectionObserver' in window) {
  const obs = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) {
          userPinnedStage = false;
          if (sceneCtrl) sceneCtrl.setStageMode('auto');
        }
      }
    },
    { threshold: 0.12 }
  );
  obs.observe(howSection);
}

// Tactile 3D pointer perspective tilt + cursor specular sheen on optical glass panels
if (!reducedMotion) {
  const tiltEls = Array.from(document.querySelectorAll('.glass-tilt'));
  for (const el of tiltEls) {
    el.addEventListener('pointermove', (e) => {
      const r = el.getBoundingClientRect();
      const px = (e.clientX - r.left) / Math.max(1, r.width);
      const py = (e.clientY - r.top) / Math.max(1, r.height);
      const rx = (0.5 - py) * 7.5;
      const ry = (px - 0.5) * 9.0;
      el.style.setProperty('--rx', `${rx.toFixed(2)}deg`);
      el.style.setProperty('--ry', `${ry.toFixed(2)}deg`);
      el.style.setProperty('--mx', `${(px * 100).toFixed(1)}%`);
      el.style.setProperty('--my', `${(py * 100).toFixed(1)}%`);
    });
    el.addEventListener('pointerleave', () => {
      el.style.setProperty('--rx', '0deg');
      el.style.setProperty('--ry', '0deg');
    });
    if (el.classList.contains('metric')) {
      el.addEventListener('click', () => {
        if (sceneCtrl) sceneCtrl.triggerPulse();
      });
    }
  }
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
