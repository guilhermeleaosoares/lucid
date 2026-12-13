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

const sceneCtrl = initLucidScene(canvas, {
  onReady() {
    stageWrap.classList.add('is-ready');
  },
});

if (!sceneCtrl) {
  stageWrap.classList.add('is-fallback');
}

// Continuous scroll choreography mapping document scroll -> 3D crystal pose
function syncScroll() {
  if (!sceneCtrl) return;
  const maxScroll = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
  const progress = window.scrollY / maxScroll;
  sceneCtrl.setScrollProgress(progress);
}

window.addEventListener('scroll', syncScroll, { passive: true });
window.addEventListener('resize', syncScroll, { passive: true });
syncScroll();

// Interactive Wake / Sleep / Recall Gate selector wired directly into the 3D sculpture
const phaseItems = Array.from(document.querySelectorAll('.phase-item'));
const titleEl = document.getElementById('specimen-title');
const metricEl = document.getElementById('specimen-metric');
const codeEl = document.getElementById('specimen-code');

function activatePhase(stage, { userTriggered = false } = {}) {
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
  if (sceneCtrl && userTriggered) {
    sceneCtrl.setStageMode(stage);
  }
}

for (const item of phaseItems) {
  const btn = item.querySelector('.phase-trigger');
  if (!btn) continue;
  btn.addEventListener('click', () => {
    activatePhase(item.dataset.stage, { userTriggered: true });
  });
}

// Reset stage mode back to continuous scroll choreography when leaving Chapter 3
const howSection = document.getElementById('how');
if (howSection && 'IntersectionObserver' in window) {
  const obs = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting && sceneCtrl) {
          sceneCtrl.setStageMode('auto');
        }
      }
    },
    { threshold: 0.15 }
  );
  obs.observe(howSection);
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
