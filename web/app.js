import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { VRMLoaderPlugin } from '@pixiv/three-vrm';
import {
  damp,
  POSES,
  DirectBoneController,
  ProceduralMotionController,
  IdleMotionController,
  ARM_UPPER_LIMIT,
  ARM_LOWER_LIMIT,
  LEG_UPPER_LIMIT,
  LEG_LOWER_LIMIT,
  FOOT_LIMIT,
  HAND_LIMIT,
  FINGER_LIMIT,
  TORSO_LIMIT,
  HEAD_LIMIT,
  SHOULDER_LIMIT,
  applyBoneLimits,
  combineOffsets,
  scaleOffsets,
  ALL_SUPPORTED_BONES,
} from './motion_controllers.js';

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(30, window.innerWidth / window.innerHeight, 0.1, 20.0);

const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
renderer.setClearColor(0x000000, 0);
renderer.setSize(window.innerWidth, window.innerHeight);
renderer.setPixelRatio(window.devicePixelRatio);
document.body.appendChild(renderer.domElement);

// Penanganan WebGL Context Lost & Restored (mencegah layar kosong saat tab HP di-background)
let isContextLost = false;
renderer.domElement.addEventListener('webglcontextlost', (event) => {
  event.preventDefault();
  isContextLost = true;
  console.warn('[WebGL] Context lost terdeteksi. Menunggu pemulihan GPU...');
  setTimeout(() => {
    if (isContextLost) {
      console.warn('[WebGL] Context belum pulih otomatis, memuat ulang halaman...');
      window.location.reload();
    }
  }, 2500);
}, false);
renderer.domElement.addEventListener('webglcontextrestored', () => {
  console.log('[WebGL] Context berhasil dipulihkan oleh driver GPU!');
  isContextLost = false;
  window.location.reload();
}, false);

const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.dampingFactor = 0.05;
controls.minDistance = 0.5;
controls.maxDistance = 10.0;

let userHasInteractedCamera = false;
let lastFramingAspect = null;

function getOptimalFraming(aspect) {
  // Desktop / Landscape widescreen (Image 1: Mooie tepat di tengah, seluruh tubuh tampak jelas)
  if (aspect >= 1.15) {
    return {
      cam: { x: 0.0, y: 0.80, z: 3.50 },
      target: { x: 0.0, y: 0.74, z: 0.0 }
    };
  }
  // Mobile Portrait (Image 4: Mooie proporsional di HP, kepala di bawah bubble, kaki di atas input bar)
  if (aspect <= 0.60) {
    return {
      cam: { x: 0.0, y: 0.88, z: 4.45 },
      target: { x: 0.0, y: 0.85, z: 0.0 }
    };
  }
  // Tablet / Aspek rasio sedang: interpolasi halus
  const t = (aspect - 0.60) / (1.15 - 0.60);
  return {
    cam: {
      x: 0.0,
      y: 0.88 + t * (0.80 - 0.88),
      z: 4.45 + t * (3.50 - 4.45)
    },
    target: {
      x: 0.0,
      y: 0.85 + t * (0.74 - 0.85),
      z: 0.0
    }
  };
}

function updateCameraFraming(force = false) {
  const aspect = window.innerWidth / window.innerHeight;

  const orientationChanged = lastFramingAspect !== null && (
    (lastFramingAspect >= 1.0 && aspect < 1.0) || 
    (lastFramingAspect < 1.0 && aspect >= 1.0)
  );

  if (!force && userHasInteractedCamera && !orientationChanged) {
    return;
  }

  lastFramingAspect = aspect;
  const framing = getOptimalFraming(aspect);

  camera.position.set(framing.cam.x, framing.cam.y, framing.cam.z);
  controls.target.set(framing.target.x, framing.target.y, framing.target.z);
  controls.update();
}

controls.addEventListener('start', () => {
  userHasInteractedCamera = true;
});

// Inisialisasi awal framing kamera
updateCameraFraming(true);

const resetCamBtn = document.getElementById('resetCamBtn');
if (resetCamBtn) {
  resetCamBtn.addEventListener('click', () => {
    userHasInteractedCamera = false;
    updateCameraFraming(true);
  });
}

const fullscreenBtn = document.getElementById('fullscreenBtn');
function updateFullscreenIcon() {
  if (!fullscreenBtn) return;
  const isFs = document.fullscreenElement || document.webkitFullscreenElement || document.mozFullScreenElement || document.msFullscreenElement;
  fullscreenBtn.innerHTML = isFs ? '<i class="bi bi-fullscreen-exit"></i>' : '<i class="bi bi-arrows-fullscreen"></i>';
  fullscreenBtn.title = isFs ? 'Keluar Layar Penuh' : 'Layar Penuh (Fullscreen)';
}

if (fullscreenBtn) {
  fullscreenBtn.addEventListener('click', () => {
    const doc = document;
    const docEl = doc.documentElement;
    const isFs = doc.fullscreenElement || doc.webkitFullscreenElement || doc.mozFullScreenElement || doc.msFullscreenElement;

    if (!isFs) {
      const req = docEl.requestFullscreen || docEl.webkitRequestFullscreen || docEl.mozRequestFullScreen || docEl.msRequestFullscreen;
      if (req) req.call(docEl).catch(() => {});
    } else {
      const exit = doc.exitFullscreen || doc.webkitExitFullscreen || doc.mozCancelFullScreen || doc.msExitFullscreen;
      if (exit) exit.call(doc).catch(() => {});
    }
  });
}

document.addEventListener('fullscreenchange', updateFullscreenIcon);
document.addEventListener('webkitfullscreenchange', updateFullscreenIcon);

// ===== Dynamic Wallpaper Background Switcher & Persistence =====
const bgContainer = document.getElementById('bg-container');
const bgPickerModal = document.getElementById('bgPickerModal');
const bgPickerBtn = document.getElementById('bgPickerBtn');
const closeBgModalBtn = document.getElementById('closeBgModalBtn');
const customBgInput = document.getElementById('customBgInput');

const DEFAULT_WALLPAPER_URL = '/backgrounds/countryside.jpg';
const WALLPAPER_PRESET_RE = /^\/backgrounds\/[A-Za-z0-9_-]+\.jpg$/;
const WALLPAPER_DATA_URL_RE = /^data:image\/(png|jpeg|webp|gif);base64,[A-Za-z0-9+/=]+$/;
const ALLOWED_WALLPAPER_MIME_TYPES = new Set(['image/png', 'image/jpeg', 'image/webp', 'image/gif']);
const MAX_WALLPAPER_BYTES = 10 * 1024 * 1024; // 10 MB

function isValidWallpaperUrl(url) {
  if (typeof url !== 'string') return false;
  return WALLPAPER_PRESET_RE.test(url) || WALLPAPER_DATA_URL_RE.test(url);
}

function setWallpaper(url) {
  if (!bgContainer) return false;
  if (!isValidWallpaperUrl(url)) return false;
  bgContainer.style.backgroundImage = `url('${url}')`;
  try {
    localStorage.setItem('mooie_wallpaper', url);
  } catch (e) {}
  document.querySelectorAll('.bg-card').forEach(card => {
    if (card.dataset.bg === url) {
      card.classList.add('active');
    } else {
      card.classList.remove('active');
    }
  });
  return true;
}

// Inisialisasi Wallpaper dari localStorage atau default pedesaan santai
const savedBgRaw = localStorage.getItem('mooie_wallpaper');
const savedBg = isValidWallpaperUrl(savedBgRaw) ? savedBgRaw : DEFAULT_WALLPAPER_URL;
setWallpaper(savedBg);

if (bgPickerBtn && bgPickerModal) {
  bgPickerBtn.addEventListener('click', () => {
    bgPickerModal.style.display = 'flex';
  });
}
if (closeBgModalBtn && bgPickerModal) {
  closeBgModalBtn.addEventListener('click', () => {
    bgPickerModal.style.display = 'none';
  });
}
if (bgPickerModal) {
  bgPickerModal.addEventListener('click', (e) => {
    if (e.target === bgPickerModal) {
      bgPickerModal.style.display = 'none';
    }
  });
}
document.querySelectorAll('.bg-card').forEach(card => {
  card.addEventListener('click', () => {
    const bgUrl = card.dataset.bg;
    if (bgUrl) {
      setWallpaper(bgUrl);
      if (bgPickerModal) bgPickerModal.style.display = 'none';
    }
  });
});
if (customBgInput) {
  customBgInput.addEventListener('change', (e) => {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    if (!ALLOWED_WALLPAPER_MIME_TYPES.has(file.type)) {
      alert('Format wallpaper tidak didukung. Gunakan PNG, JPEG, WebP, atau GIF.');
      e.target.value = '';
      return;
    }
    if (file.size > MAX_WALLPAPER_BYTES) {
      alert('Ukuran wallpaper terlalu besar (maksimal 10 MB).');
      e.target.value = '';
      return;
    }
    const reader = new FileReader();
    reader.onload = (evt) => {
      const result = evt.target && evt.target.result;
      if (typeof result === 'string' && setWallpaper(result)) {
        if (bgPickerModal) bgPickerModal.style.display = 'none';
      }
    };
    reader.readAsDataURL(file);
  });
}

// Mencegah zoom in/out di mobile (pinch-to-zoom / double tap zoom)
window.addEventListener('touchmove', (e) => {
  if (e.touches.length > 1) {
    e.preventDefault();
  }
}, { passive: false });

let lastTouchEnd = 0;
window.addEventListener('touchend', (e) => {
  if (e.target && e.target.closest && e.target.closest('.companion-drawer, .bg-modal-content, #inputContainer, #subtitles')) {
    return;
  }
  const now = Date.now();
  if (now - lastTouchEnd <= 300) {
    e.preventDefault();
  }
  lastTouchEnd = now;
}, { passive: false });

// ===== 3-Point Adaptive Lighting (Paritas dengan Desktop Pet: Key + Fill + Rim + Ambient) =====
const LIGHT_GAIN = 0.80;
const light = new THREE.DirectionalLight(0xffffff, 1.8 * LIGHT_GAIN);
light.position.set(1.2, 1.6, 1.4).normalize();
scene.add(light);

const fillLight = new THREE.DirectionalLight(0xdfe8ff, 0.38 * LIGHT_GAIN);
fillLight.position.set(-1.5, 0.4, 1.0).normalize();
scene.add(fillLight);

const rimLight = new THREE.DirectionalLight(0xfff1dd, 0.45 * LIGHT_GAIN);
rimLight.position.set(0.0, 1.0, -1.5).normalize();
scene.add(rimLight);

const ambientLight = new THREE.AmbientLight(0xffffff, 0.78 * LIGHT_GAIN);
scene.add(ambientLight);

let lightingMode = localStorage.getItem('mooie_lighting_mode') || 'auto';

function updateAdaptiveLighting() {
  const now = new Date();
  const hours = now.getHours() + now.getMinutes() / 60;

  if (lightingMode === 'bright' || (hours >= 7 && hours < 16.5)) {
    // Siang Cerah / Mode Cerah
    light.color.setHex(0xffffff);
    light.intensity = 1.8 * LIGHT_GAIN;
    fillLight.color.setHex(0xdfe8ff);
    fillLight.intensity = 0.38 * LIGHT_GAIN;
    rimLight.color.setHex(0xfff1dd);
    rimLight.intensity = 0.45 * LIGHT_GAIN;
    ambientLight.color.setHex(0xffffff);
    ambientLight.intensity = 0.78 * LIGHT_GAIN;
  } else if (hours >= 16.5 && hours < 18.75) {
    // Sore / Golden Hour
    light.color.setHex(0xffb870);
    light.intensity = 1.85 * LIGHT_GAIN;
    fillLight.color.setHex(0xffd9c4);
    fillLight.intensity = 0.40 * LIGHT_GAIN;
    rimLight.color.setHex(0xffc480);
    rimLight.intensity = 0.50 * LIGHT_GAIN;
    ambientLight.color.setHex(0xffd5b0);
    ambientLight.intensity = 0.75 * LIGHT_GAIN;
  } else if (hours >= 18.75 || hours < 5.0) {
    // Malam Hangat Lembut
    light.color.setHex(0xffe6c2);
    light.intensity = 1.65 * LIGHT_GAIN;
    fillLight.color.setHex(0xc8d2f0);
    fillLight.intensity = 0.42 * LIGHT_GAIN;
    rimLight.color.setHex(0xffd9a8);
    rimLight.intensity = 0.50 * LIGHT_GAIN;
    ambientLight.color.setHex(0xb4bed8);
    ambientLight.intensity = 0.80 * LIGHT_GAIN;
  } else {
    // Fajar / Pagi Lembut
    light.color.setHex(0xffd9e6);
    light.intensity = 1.75 * LIGHT_GAIN;
    fillLight.color.setHex(0xd8e0ff);
    fillLight.intensity = 0.40 * LIGHT_GAIN;
    rimLight.color.setHex(0xffe0ea);
    rimLight.intensity = 0.48 * LIGHT_GAIN;
    ambientLight.color.setHex(0xc0c8e0);
    ambientLight.intensity = 0.78 * LIGHT_GAIN;
  }
}

function setLightingMode(mode) {
  lightingMode = mode === 'bright' ? 'bright' : 'auto';
  try { localStorage.setItem('mooie_lighting_mode', lightingMode); } catch (e) {}
  updateAdaptiveLighting();
  document.querySelectorAll('[data-light-mode]').forEach((btn) => {
    btn.classList.toggle('active', btn.dataset.lightMode === lightingMode);
  });
}

updateAdaptiveLighting();
setInterval(updateAdaptiveLighting, 60000);

let currentVrm = null;
let isSpeaking = false;

// Kedipan Mata Alami
let blinkTimer = 0;
let nextBlinkInterval = 3.2;
let saccadeTimer = 0;
let nextSaccade = 2.0;
let saccadeX = 0, saccadeY = 0;
let curSaccadeX = 0, curSaccadeY = 0;

// Easing bebas frame-rate: hasil sama pada 30 dan 144 FPS.
const prefersReducedMotion =
  typeof window !== "undefined" && window.matchMedia
    ? window.matchMedia("(prefers-reduced-motion: reduce)").matches
    : false;
const MOTION_SCALE = prefersReducedMotion ? 0.25 : 1.0;

// Pose Timer (Gerakan Pose Alami & Procedural Motion Controller)
let poseTimer = 0;
let currentPoseIndex = 0;
const poseChangeInterval = 5;

const currentBasePose = {
  leftUpperArm: { x: 0, y: 0, z: -1.35 },
  rightUpperArm: { x: 0, y: 0, z: 1.35 },
  leftLowerArm: { x: 0, y: 0, z: 0 },
  rightLowerArm: { x: 0, y: 0, z: 0 },
  head: { x: 0, y: 0, z: 0 },
  neck: { x: 0, y: 0, z: 0 },
  spine: { x: 0, y: 0, z: 0 },
  chest: { x: 0, y: 0, z: 0 },
};

function applyPoseDirect(targetPose) {
  for (const b in targetPose) {
    if (currentBasePose[b]) {
      currentBasePose[b].x = targetPose[b].x;
      currentBasePose[b].y = targetPose[b].y;
      currentBasePose[b].z = targetPose[b].z;
    }
  }
}

function updatePoseTimer(deltaTime) {
  poseTimer += deltaTime;
  if (poseTimer >= poseChangeInterval) {
    poseTimer = 0;
    let nextIndex;
    do {
      nextIndex = Math.floor(Math.random() * POSES.length);
    } while (nextIndex === currentPoseIndex);
    currentPoseIndex = nextIndex;
  }
  const target = POSES[currentPoseIndex];
  for (const b in target) {
    if (currentBasePose[b]) {
      currentBasePose[b].x = damp(currentBasePose[b].x, target[b].x, 1.2, deltaTime);
      currentBasePose[b].y = damp(currentBasePose[b].y, target[b].y, 1.2, deltaTime);
      currentBasePose[b].z = damp(currentBasePose[b].z, target[b].z, 1.2, deltaTime);
    }
  }
}

// -------------------------------------------------------------
// SISTEM EKSPRESI WAJAH HALUS (SMOOTH LERP) & BEBAS CLIPPING
// -------------------------------------------------------------
const expressionWeights = {
  happy: 0.0,
  relaxed: 0.35, // default senyum ramah mata terbuka
  surprised: 0.0,
  sad: 0.0,
  angry: 0.0,
  neutral: 0.0,
};

const targetExpressionWeights = {
  happy: 0.0,
  relaxed: 0.35,
  surprised: 0.0,
  sad: 0.0,
  angry: 0.0,
  neutral: 0.0,
};

function setExpression(name) {
  const valid = ['happy', 'relaxed', 'surprised', 'sad', 'angry', 'neutral'];
  const target = (name && valid.includes(name)) ? name : 'relaxed';
  for (const k of valid) {
    if (k === target) {
      targetExpressionWeights[k] = (k === 'happy') ? 0.8 : (k === 'neutral' ? 0.0 : 0.7);
    } else {
      targetExpressionWeights[k] = 0.0;
    }
  }
}

function updateExpressions(deltaTime) {
  if (!currentVrm || !currentVrm.expressionManager) return;
  const presets = ['happy', 'relaxed', 'surprised', 'sad', 'angry'];
  for (const p of presets) {
    const cur = expressionWeights[p] || 0.0;
    const tgt = targetExpressionWeights[p] || 0.0;
    const nextVal = THREE.MathUtils.lerp(cur, tgt, 0.08);
    expressionWeights[p] = nextVal;
    try {
      currentVrm.expressionManager.setValue(p, nextVal);
    } catch (e) {}
  }
}

function updateBlink(deltaTime) {
  if (!currentVrm || !currentVrm.expressionManager) return;
  blinkTimer += deltaTime;

  // Cek apakah mata sedang terpejam oleh ekspresi (happy / joy)
  const happyWeight = expressionWeights.happy || 0.0;
  const eyeOpenFactor = Math.max(0, 1.0 - happyWeight * 1.5);

  if (blinkTimer >= nextBlinkInterval) {
    const progress = (blinkTimer - nextBlinkInterval) / 0.16;
    if (progress <= 1.0) {
      const blinkRaw = Math.sin(progress * Math.PI);
      const effectiveBlink = blinkRaw * eyeOpenFactor;
      try {
        currentVrm.expressionManager.setValue('blink', effectiveBlink);
      } catch (e) {}
    } else {
      try {
        currentVrm.expressionManager.setValue('blink', 0);
      } catch (e) {}
      blinkTimer = 0;
      nextBlinkInterval = (Math.random() < 0.18) ? (0.55 + Math.random() * 0.25) : (2.8 + Math.random() * 3.5);
    }
  }

  // Micro eye-saccades: lirikan kecil mata sesekali agar pandangan tidak kaku
  saccadeTimer += deltaTime;
  if (saccadeTimer >= nextSaccade) {
    saccadeTimer = 0;
    nextSaccade = 1.6 + Math.random() * 3.0;
    saccadeX = (Math.random() - 0.5) * 0.30;
    saccadeY = (Math.random() - 0.5) * 0.16;
  }
  curSaccadeX = THREE.MathUtils.lerp(curSaccadeX, saccadeX * eyeOpenFactor, 0.08);
  curSaccadeY = THREE.MathUtils.lerp(curSaccadeY, saccadeY * eyeOpenFactor, 0.08);
  try {
    currentVrm.expressionManager.setValue('lookRight', Math.max(0, curSaccadeX));
    currentVrm.expressionManager.setValue('lookLeft', Math.max(0, -curSaccadeX));
    currentVrm.expressionManager.setValue('lookUp', Math.max(0, curSaccadeY));
    currentVrm.expressionManager.setValue('lookDown', Math.max(0, -curSaccadeY));
  } catch (e) {}
}

/**
 * DirectBoneController - Mengelola manipulasi langsung koordinat rotasi tulang VRM 1.0.
 * Mendukung input dinamis via WebSocket atau script eksternal tanpa memerlukan tag teks.
 * Dilengkapi anatomical clamping dan temporal lerp decay.
 */
const idleController = new IdleMotionController();
const motionController = new ProceduralMotionController();
const directBoneController = new DirectBoneController();

function applyPoseWithOffsets(base, motionOffsets, breathing) {
  if (!currentVrm || !currentVrm.humanoid) return;
  ALL_SUPPORTED_BONES.forEach((boneName) => {
    const node = currentVrm.humanoid.getNormalizedBoneNode(boneName);
    if (!node) return;
    const b = base[boneName] || { x: 0, y: 0, z: 0 };
    const m = (motionOffsets && motionOffsets[boneName]) ? motionOffsets[boneName] : { x: 0, y: 0, z: 0 };
    const br = (breathing && breathing[boneName]) ? breathing[boneName] : { x: 0, y: 0, z: 0 };
    node.rotation.x = b.x + m.x + br.x;
    node.rotation.y = b.y + m.y + br.y;
    node.rotation.z = b.z + m.z + br.z;
  });
}

const loader = new GLTFLoader();
loader.register((parser) => new VRMLoaderPlugin(parser));

const ALLOWED_AVATARS = {
  hangout: './Mooie_Hangout_Avatar.vrm',
  classic: './Mooie_Avatar.vrm',
};
let currentAvatarKey = localStorage.getItem('mooie_avatar_key') || 'hangout';
if (!ALLOWED_AVATARS[currentAvatarKey]) currentAvatarKey = 'hangout';
let vrmLoadSeq = 0;

function disposeVrmModel(vrmObj) {
  if (!vrmObj || !vrmObj.scene) return;
  try {
    scene.remove(vrmObj.scene);
    vrmObj.scene.traverse((obj) => {
      if (obj.geometry) obj.geometry.dispose();
      if (obj.material) {
        const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
        mats.forEach((m) => {
          if (m.map) m.map.dispose();
          if (m.dispose) m.dispose();
        });
      }
    });
  } catch (e) {}
}

function loadVrmAvatar(avatarKey) {
  const key = ALLOWED_AVATARS[avatarKey] ? avatarKey : 'hangout';
  const url = ALLOWED_AVATARS[key];
  currentAvatarKey = key;
  try { localStorage.setItem('mooie_avatar_key', key); } catch (e) {}
  document.querySelectorAll('[data-avatar-key]').forEach((btn) => {
    btn.classList.toggle('active', btn.dataset.avatarKey === key);
  });

  const mySeq = ++vrmLoadSeq;
  const loadingEl = document.getElementById('loading');
  const loadingTextEl = document.getElementById('loadingText');
  if (loadingEl) loadingEl.style.display = 'flex';
  if (loadingTextEl) loadingTextEl.innerText = 'Memuat Avatar Mooie...';

  loader.load(
    url,
    (gltf) => {
      if (mySeq !== vrmLoadSeq) return;
      const vrm = gltf.userData.vrm;
      if (currentVrm) {
        disposeVrmModel(currentVrm);
      }
      scene.add(vrm.scene);
      currentVrm = vrm;
      applyPoseDirect(POSES[0]);
      if (loadingEl) loadingEl.style.display = 'none';
    },
    (progress) => {
      if (mySeq !== vrmLoadSeq) return;
      if (progress.total > 0 && loadingTextEl) {
        const percent = Math.round((progress.loaded / progress.total) * 100);
        loadingTextEl.innerText = `Memuat Avatar Mooie... (${percent}%)`;
      }
    },
    (err) => {
      if (mySeq !== vrmLoadSeq) return;
      console.error("Gagal memuat avatar VRM:", err);
      if (loadingTextEl) loadingTextEl.innerText = `Gagal memuat ${url}!`;
    }
  );
}

loadVrmAvatar(currentAvatarKey);

// ===== Fitur 3: Render markdown subtitle (ID & EN seragam) =====
function escapeHtml(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function renderInlineMarkdown(text) {
  if (!text) return '';
  let t = text;
  // inline code: `code`
  t = t.replace(/`([^`]+)`/g, '<code>$1</code>');
  // bold + italic: ***text***
  t = t.replace(/\*\*\*([^*]+)\*\*\*/g, '<strong><em>$1</em></strong>');
  // bold: **text** or __text__
  t = t.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  t = t.replace(/__([^_]+)__/g, '<strong>$1</strong>');
  // italic: *text* or _text_
  t = t.replace(/(^|[^*])\*([^*\n]+)\*/g, '$1<em>$2</em>');
  t = t.replace(/(^|[^_])_([^_\n]+)_/g, '$1<em>$2</em>');
  // Bersihkan tanda bintang liar / unclosed asterisks agar tidak ada '*' mentah di UI
  t = t.replace(/\*+/g, '');
  return t;
}

function isInsideQuotes(text, index) {
  let inQuotes = false;
  for (let i = 0; i < index; i++) {
    const ch = text[i];
    if (ch === '"' || ch === '“' || ch === '”') {
      inQuotes = !inQuotes;
    }
  }
  return inQuotes;
}

function normalizeMarkdownText(raw) {
  if (!raw) return '';
  let t = String(raw).replace(/\r\n/g, '\n').replace(/\r/g, '\n');

  // 1. Pisahkan judul heading yang menyatu inline tanpa enter sebelumnya: "teks~ ## Judul" -> "teks~\n\n## Judul\n"
  t = t.replace(/([^\n])\s*(#{1,6}\s+)/g, '$1\n\n$2');

  // 2. Pisahkan item bullet list yang menempel setelah tanda baca kalimat: "kan~ - Karakter"
  t = t.replace(/([:~!?\.\~])\s+[-*•]\s+/g, '$1\n- ');

  // 3. Pisahkan tanda dash di luar tanda kutip: "### Yang Kulihat - Dibuka di..."
  t = t.replace(/\s+-\s+/g, (match, offset) => {
    if (isInsideQuotes(t, offset)) {
      return match;
    }
    const prefix = t.substring(Math.max(0, offset - 60), offset);
    if (/#{1,6}\s+[^#\n]+$/.test(prefix)) {
      return '\n- ';
    }
    const suffix = t.substring(offset + match.length, offset + match.length + 15);
    if (/^[A-Z0-9]/.test(suffix.trim())) {
      return '\n- ';
    }
    return match;
  });

  return t;
}

function renderMarkdown(text) {
  if (!text) return '';

  const normalized = normalizeMarkdownText(text);

  // Pisahkan code block dulu agar tidak di-render sebagai markdown biasa
  const segments = normalized.split(/(```[\s\S]*?```)/g);
  let html = '';

  for (const seg of segments) {
    if (seg.startsWith('```') && seg.endsWith('```')) {
      const code = seg.replace(/^```\w*\n?/, '').replace(/```$/, '');
      html += `<pre><code>${escapeHtml(code)}</code></pre>`;
      continue;
    }

    const lines = seg.split('\n');
    let inList = false;
    let listType = 'ul';

    const closeList = () => {
      if (inList) {
        html += `</${listType}>`;
        inList = false;
      }
    };

    for (let i = 0; i < lines.length; i++) {
      const line = lines[i];
      const trimmed = line.trim();

      if (trimmed === '') {
        closeList();
        continue;
      }

      // Heading: ## Judul, ### Sub-judul, dll (Simbol ## dan ### dibuang total dan dirender sebagai judul topik resmi)
      const hMatch = trimmed.match(/^(#{1,6})\s+(.+)$/);
      if (hMatch) {
        closeList();
        const level = Math.min(Math.max(hMatch[1].length, 2), 4);
        const icon = level === 2 
          ? '<i class="bi bi-stars bubble-h-icon"></i>' 
          : (level === 3 ? '<i class="bi bi-bookmark-check-fill bubble-h-icon"></i>' : '<i class="bi bi-dot bubble-h-icon"></i>');
        const content = renderInlineMarkdown(escapeHtml(hMatch[2]));
        html += `<h${level} class="bubble-h bubble-h${level}">${icon}<span>${content}</span></h${level}>`;
        continue;
      }

      // Unordered List: - item, * item, • item
      const ulMatch = trimmed.match(/^[-*•]\s+(.+)$/);
      if (ulMatch) {
        if (!inList || listType !== 'ul') {
          closeList();
          html += '<ul class="bubble-list">';
          inList = true;
          listType = 'ul';
        }
        const content = renderInlineMarkdown(escapeHtml(ulMatch[1]));
        html += `<li>${content}</li>`;
        continue;
      }

      // Ordered List: 1. item, 2. item
      const olMatch = trimmed.match(/^\d+[.)]\s+(.+)$/);
      if (olMatch) {
        if (!inList || listType !== 'ol') {
          closeList();
          html += '<ol class="bubble-list">';
          inList = true;
          listType = 'ol';
        }
        const content = renderInlineMarkdown(escapeHtml(olMatch[1]));
        html += `<li>${content}</li>`;
        continue;
      }

      // Blockquote: > text
      if (trimmed.startsWith('>')) {
        closeList();
        const content = renderInlineMarkdown(escapeHtml(trimmed.replace(/^>\s*/, '')));
        html += `<blockquote>${content}</blockquote>`;
        continue;
      }

      // Paragraf biasa (layaknya enter di Microsoft Word dengan jarak antar paragraf yang rapi)
      closeList();
      const content = renderInlineMarkdown(escapeHtml(trimmed));
      html += `<p class="bubble-p">${content}</p>`;
    }

    closeList();
  }

  return html;
}

let thoughtTimeout = null;
function hideThoughtBubble() {
  const thought = document.getElementById('thought-bubble');
  if (thought) {
    thought.style.opacity = '0';
    setTimeout(() => { thought.style.display = 'none'; }, 250);
  }
}

function showThoughtBubble(text, duration = 4500) {
  const thought = document.getElementById('thought-bubble');
  if (!thought) return;
  const clean = String(text ?? '').replace(/^💭\s*/, '');
  let thoughtText = document.getElementById('thoughtText');
  if (!thoughtText || !thought.contains(thoughtText)) {
    thought.textContent = '';
    const badge = document.createElement('span');
    badge.className = 'thought-badge';
    const icon = document.createElement('i');
    icon.className = 'bi bi-chat-heart-fill';
    badge.appendChild(icon);
    thoughtText = document.createElement('span');
    thoughtText.id = 'thoughtText';
    thought.appendChild(badge);
    thought.appendChild(thoughtText);
  }
  thoughtText.textContent = clean;
  thought.style.display = 'block';
  thought.style.opacity = '1';

  if (thoughtTimeout) clearTimeout(thoughtTimeout);
  thoughtTimeout = setTimeout(() => {
    thought.style.opacity = '0';
    setTimeout(() => { thought.style.display = 'none'; }, 350);
  }, duration);
}

function sanitizeDownloadUrl(rawUrl) {
  if (typeof rawUrl !== 'string' || !rawUrl.trim()) return null;
  try {
    const parsed = new URL(rawUrl.trim(), window.location.origin);
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return null;
    return parsed.origin === window.location.origin
      ? (parsed.pathname + parsed.search + parsed.hash)
      : parsed.href;
  } catch (e) {
    return null;
  }
}

function detectEmotion(text, expression) {
  const t = (text || '').toLowerCase();
  const expr = (expression || '').toLowerCase();

  // Kesal / Marah / Upset / Shocked
  if (t.includes('[angry]') || t.includes('[upset]') || t.includes('[marah]') || expr === 'angry') {
    return 'angry';
  }
  // Senang / Tertawa / Playful / Gembira
  if (t.includes('[happy]') || t.includes('[laughing]') || t.includes('[playful]') || t.includes('[senang]') || expr === 'happy') {
    return 'happy';
  }
  // Berpikir / Penasaran / Bingung / Curious
  if (t.includes('[curious]') || t.includes('[thinking]') || t.includes('[bingung]') || expr === 'surprised') {
    return 'thinking';
  }
  // Sedih / Murung
  if (t.includes('[sad]') || t.includes('[sedih]') || expr === 'sad') {
    return 'sad';
  }
  return 'normal';
}

function cleanEmotionTags(text) {
  if (!text) return '';
  return text
    .replace(/\[(motion|gesture|action):[^\]]+\]/gi, '')
    .replace(/\[(happy|laughing|playful|angry|upset|curious|thinking|sad|surprised|neutral|relaxed|pause|berpikir|senang|marah|sedih|bingung)\]/gi, '')
    .trim();
}

function renderSubtitle(idText, enText, downloadFile, expression, options = {}) {
  hideThoughtBubble();
  const subtitleElem = document.getElementById('subtitles');
  if (!subtitleElem) return;

  const animate = options.animate !== false;
  const preserveScroll = !!options.preserveScroll;
  const prevScrollTop = subtitleElem.scrollTop;

  let html = '';

  const isUser = idText && (idText.startsWith('Kamu: ') || idText.startsWith('Kamu: "') || idText.startsWith('Kamu:'));
  const speakerName = isUser ? 'Kamu' : 'Mooie';

  const emotion = isUser ? 'normal' : detectEmotion(idText, expression);

  // Sinkronkan ekspresi wajah VRM 3D model
  if (!isUser && typeof setExpression === 'function') {
    if (emotion === 'happy') setExpression('happy');
    else if (emotion === 'angry') setExpression('angry');
    else if (emotion === 'sad') setExpression('sad');
    else if (emotion === 'thinking') setExpression('surprised');
  }

  // Terapkan class bentuk bubble komik secara dinamis
  subtitleElem.className = animate ? `bubble-pop bubble-${emotion}` : `bubble-${emotion}`;

  let emotionBadge = '';
  if (!isUser) {
    if (emotion === 'happy') {
      emotionBadge = `<span class="badge-happy"><i class="bi bi-stars"></i> Bahagia</span>`;
    } else if (emotion === 'angry') {
      emotionBadge = `<span class="angry-exclamation">!</span> <span class="badge-angry">Kesal</span>`;
    } else if (emotion === 'thinking') {
      emotionBadge = `<span class="badge-thinking"><i class="bi bi-lightbulb-fill"></i> Penasaran</span>`;
    } else if (emotion === 'sad') {
      emotionBadge = `<span class="badge-sad"><i class="bi bi-emoji-frown"></i> Sedih</span>`;
    }
  }

  html += `<div class="bubble-header">
    <div class="bubble-name-badge ${isUser ? 'badge-user' : 'badge-mooie'}">
      <i class="bi ${isUser ? 'bi-person-fill' : 'bi-chat-heart-fill'}"></i>
      <span>${speakerName}</span>
    </div>
    ${emotionBadge}
  </div>`;

  if (idText) {
    let cleanIdText = idText;
    if (cleanIdText.startsWith('Kamu: "') && cleanIdText.endsWith('"')) {
      cleanIdText = cleanIdText.slice(7, -1);
    } else if (cleanIdText.startsWith('Kamu: ')) {
      cleanIdText = cleanIdText.slice(6);
    } else if (cleanIdText.startsWith('Mooie: ')) {
      cleanIdText = cleanIdText.slice(7);
    }

    if (!isUser) {
      cleanIdText = cleanEmotionTags(cleanIdText);
    }

    html += `<div class="bubble-body">
      <div class="bubble-primary-text">${renderMarkdown(cleanIdText)}</div>
    </div>`;
  }

  if (enText) {
    let cleanEnText = !isUser ? cleanEmotionTags(enText) : enText;
    html += `<div class="bubble-trans">
      <span class="bubble-trans-badge">EN</span>
      <div class="bubble-trans-text">${renderMarkdown(cleanEnText)}</div>
    </div>`;
  }

  const safeDownloadUrl = downloadFile && downloadFile.url ? sanitizeDownloadUrl(downloadFile.url) : null;
  if (downloadFile && safeDownloadUrl) {
    html += `<div class="download-container">
      <div class="download-card">
        <div class="download-info">
          <span class="download-icon"><i class="bi bi-file-earmark-word-fill"></i></span>
          <div class="download-meta">
            <span class="download-title">${escapeHtml(downloadFile.filename || 'Ringkasan.docx')}</span>
            <span class="download-desc">Dokumen Word (.docx)</span>
          </div>
        </div>
        <a class="download-action-btn" href="${escapeHtml(safeDownloadUrl)}" download="${escapeHtml(downloadFile.filename || 'Ringkasan.docx')}" rel="noopener noreferrer">
          <i class="bi bi-download"></i> Unduh
        </a>
      </div>
    </div>`;
  }

  subtitleElem.innerHTML = html;
  if (animate) {
    subtitleElem.classList.remove('bubble-pop');
    void subtitleElem.offsetWidth;
    subtitleElem.classList.add('bubble-pop');
    subtitleElem.scrollTop = 0;
  } else if (preserveScroll) {
    subtitleElem.scrollTop = prevScrollTop;
  }
}

// ===== Web Audio API, Persistent Audio Element & Strict FIFO Gapless Queue =====
let persistentAudio = null;
let audioContext = null;
let audioAnalyser = null;
let audioDataArray = null;
let currentVocalEnergy = 0.0;
let currentAudio = null;
let mouthWeight = 0.0;

let audioQueue = [];
let isQueuePlaying = false;
let queueFinishedTimeout = null;
let activeStreamId = null;
let isStreamingResponse = false;
let hasRenderedCurrentStream = false;

const stopSpeechBtn = document.getElementById('stopSpeechBtn');
function updateStopSpeechButton() {
  if (!stopSpeechBtn) return;
  const active = isSpeaking || isQueuePlaying || isStreamingResponse || audioQueue.length > 0;
  stopSpeechBtn.style.display = active ? 'flex' : 'none';
}

function initAudioSystem() {
  if (persistentAudio) return persistentAudio;
  persistentAudio = new Audio();
  persistentAudio.crossOrigin = "anonymous";
  persistentAudio.playsInline = true;

  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (AudioCtx) {
      audioContext = new AudioCtx();
      const source = audioContext.createMediaElementSource(persistentAudio);
      audioAnalyser = audioContext.createAnalyser();
      audioAnalyser.fftSize = 256;
      audioAnalyser.smoothingTimeConstant = 0.55;
      source.connect(audioAnalyser);
      audioAnalyser.connect(audioContext.destination);
      audioDataArray = new Uint8Array(audioAnalyser.frequencyBinCount);
    }
  } catch (err) {
    console.warn("[Web Audio API] Analyser fallback ke sintetis:", err);
  }
  return persistentAudio;
}

// Unlock audio policy pada browser HP (Brave/Chrome/Safari) tepat saat gesture klik user
function unlockAudioForMobile() {
  try {
    initAudioSystem();
    if (audioContext && audioContext.state === 'suspended') {
      audioContext.resume().catch(() => {});
    }
  } catch (e) {}
}

function stopSpeaking() {
  audioQueue = [];
  isQueuePlaying = false;
  isStreamingResponse = false;
  if (queueFinishedTimeout) {
    clearTimeout(queueFinishedTimeout);
    queueFinishedTimeout = null;
  }
  if (persistentAudio) {
    try {
      persistentAudio.onended = null;
      persistentAudio.pause();
      persistentAudio.currentTime = 0;
    } catch (e) {}
  }
  isSpeaking = false;
  currentVocalEnergy = 0.0;
  motionController.stopMotion();
  setExpression('relaxed');
  updateStopSpeechButton();
}

function enqueueSpeechItem(item) {
  if (!item || !item.audioSrc) return;
  if (item.streamId && activeStreamId && item.streamId !== activeStreamId) {
    return; // Abaikan chunk basi dari stream yang sudah dibatalkan
  }
  audioQueue.push(item);
  updateStopSpeechButton();
  if (!isQueuePlaying) {
    playNextInQueue();
  }
}

function playNextInQueue() {
  if (queueFinishedTimeout) {
    clearTimeout(queueFinishedTimeout);
    queueFinishedTimeout = null;
  }

  if (audioQueue.length === 0) {
    isQueuePlaying = false;
    isSpeaking = false;
    currentVocalEnergy = 0.0;
    motionController.stopMotion();
    updateStopSpeechButton();
    queueFinishedTimeout = setTimeout(() => {
      if (!isQueuePlaying && !isStreamingResponse) {
        setExpression('relaxed');
      }
    }, 900);
    return;
  }

  isQueuePlaying = true;
  updateStopSpeechButton();
  const currentItem = audioQueue.shift();

  if (currentItem.expression) {
    setExpression(currentItem.expression);
  }

  const audio = initAudioSystem();
  if (audioContext && audioContext.state === 'suspended') {
    audioContext.resume().catch(() => {});
  }

  try {
    audio.onended = null;
    audio.pause();
    audio.currentTime = 0;
  } catch (e) {}

  audio.src = currentItem.audioSrc;
  currentAudio = audio;
  isSpeaking = true;
  motionController.setMotion(currentItem.motion || 'talk');

  const playPromise = audio.play();
  if (playPromise !== undefined) {
    playPromise.catch((err) => {
      console.warn("Audio playback error / blocked:", err);
      setTimeout(() => {
        if (isQueuePlaying && currentAudio === audio) {
          playNextInQueue();
        }
      }, 2200);
    });
  }

  audio.onended = () => {
    playNextInQueue();
  };
}

function playAudioAndAnimate(audioSrc, motionTag, expression) {
  enqueueSpeechItem({
    audioSrc: audioSrc,
    motion: motionTag || 'talk',
    expression: expression || null,
  });
}

if (stopSpeechBtn) {
  stopSpeechBtn.addEventListener('click', () => {
    activeStreamId = null;
    stopSpeaking();
    if (socket && socket.readyState === WebSocket.OPEN) {
      try {
        socket.send(JSON.stringify({ type: 'stop' }));
      } catch (e) {}
    }
  });
}

// ===== WebSocket dengan Auto-Reconnect (Localhost, LAN IP, & Cloudflare Tunnel HTTPS/WSS) =====
let socket = null;
let wsReconnectTimer = null;
let wsReconnectDelay = 1500;
let wsEverConnected = false;

function getWsUrl() {
  if (window.location.protocol === 'file:') {
    return 'ws://localhost:8000/ws';
  }
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${protocol}//${window.location.host}/ws`;
}

function scheduleWsReconnect() {
  if (wsReconnectTimer) return;
  const delay = wsReconnectDelay;
  wsReconnectDelay = Math.min(5000, Math.round(wsReconnectDelay * 1.4));
  wsReconnectTimer = setTimeout(() => {
    wsReconnectTimer = null;
    connectWebSocket();
  }, delay);
}

function connectWebSocket() {
  if (socket && (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING)) {
    return;
  }
  const wsUrl = getWsUrl();
  try {
    socket = new WebSocket(wsUrl);
  } catch (e) {
    console.warn("WebSocket gagal dibuat:", e);
    scheduleWsReconnect();
    return;
  }

  socket.onopen = () => {
    console.log('Terhubung ke WebSocket Mooie:', wsUrl);
    wsReconnectDelay = 1500;
    const wasReconnecting = wsEverConnected;
    wsEverConnected = true;
    if (wasReconnecting) {
      const vs = document.getElementById('voiceStatus');
      if (vs && vs.dataset.wsBanner === '1') {
        vs.style.display = 'none';
        vs.dataset.wsBanner = '';
      }
    }
    try {
      socket.send(JSON.stringify({ type: 'register', client: 'web' }));
    } catch (e) {}
  };

  socket.onclose = () => {
    if (wsEverConnected) {
      const vs = document.getElementById('voiceStatus');
      if (vs && !isMicToggleOn) {
        vs.dataset.wsBanner = '1';
        vs.style.display = 'block';
        vs.innerHTML = `<span class="user-pill-tag"><i class="bi bi-arrow-repeat"></i> Menyambung ulang ke Mooie...</span>`;
      }
    }
    scheduleWsReconnect();
  };

  socket.onerror = () => {
    try { socket.close(); } catch (e) {}
  };

  socket.onmessage = (event) => {
    let data;
    try {
      data = JSON.parse(event.data);
    } catch (e) {
      return;
    }

    // Sinyal stop / barge-in dari server
    if (data.type === 'stop') {
      activeStreamId = null;
      stopSpeaking();
      return;
    }

    // Jika menerima teks hasil transkripsi rekaman suara dari server Whisper
    if (data.type === 'stt_result') {
      const input = document.getElementById('userInput');
      input.value = data.text;
      const voiceStatus = document.getElementById('voiceStatus');
      voiceStatus.style.display = 'block';
      voiceStatus.innerHTML = `<span class="user-pill-tag"><i class="bi bi-mic-fill"></i> Kamu: "${escapeHtml(data.text)}"</span>`;
      renderSubtitle(`Mooie sedang berpikir...`, '', null, 'thinking');
      return;
    }

    // Balon Pikiran Bawah Sadar (Monolog Batin / Thought Bubble 💭)
    if (data.type === 'thought') {
      if (!isQueuePlaying && !isSpeaking && !isStreamingResponse) {
        showThoughtBubble(data.text, data.duration || 4500);
        if (data.motion) {
          motionController.setMotion(data.motion);
        } else {
          motionController.setMotion("thinking");
        }
        if (data.expression) {
          setExpression(data.expression);
        }
      }
      return;
    }

    // ===== Jalur Streaming LLM -> Parallel FIFO TTS =====
    if (data.type === 'stream_start') {
      stopSpeaking();
      activeStreamId = data.stream_id || ('s_' + Date.now());
      isStreamingResponse = true;
      hasRenderedCurrentStream = false;
      updateStopSpeechButton();
      return;
    }

    if (data.type === 'stream_text') {
      if (data.stream_id && activeStreamId && data.stream_id !== activeStreamId) return;
      const isFirstChunk = !hasRenderedCurrentStream;
      hasRenderedCurrentStream = true;
      renderSubtitle(data.text, '', null, data.expression, {
        animate: isFirstChunk,
        preserveScroll: !isFirstChunk,
      });
      if (data.motion && !isSpeaking) {
        motionController.setMotion(data.motion);
      }
      return;
    }

    if (data.type === 'stream_audio') {
      if (data.stream_id && activeStreamId && data.stream_id !== activeStreamId) return;
      if (data.audio) {
        enqueueSpeechItem({
          audioSrc: "data:audio/mp3;base64," + data.audio,
          motion: data.motion || "talk",
          expression: data.expression || "relaxed",
          streamId: data.stream_id,
        });
      }
      return;
    }

    if (data.type === 'stream_end') {
      if (data.stream_id && activeStreamId && data.stream_id !== activeStreamId) return;
      isStreamingResponse = false;
      renderSubtitle(data.text, data.english_text, data.download_file, data.expression, {
        animate: !hasRenderedCurrentStream,
        preserveScroll: hasRenderedCurrentStream,
      });
      hasRenderedCurrentStream = false;
      updateStopSpeechButton();
      return;
    }

    // ===== Jalur Standard Non-Streaming (Upload file, /code, /apply, dll) =====
    if (data.audio) {
      activeStreamId = null;
      stopSpeaking();
    }

    renderSubtitle(data.text, data.english_text, data.download_file, data.expression);

    // Manipulasi Tulang Langsung / Manual Pose via WebSocket (VRM 1.0 Bones)
    if (data.type === 'set_pose' || data.pose || data.bones) {
      const boneData = data.pose || data.bones;
      const duration = typeof data.duration === 'number' ? data.duration : (typeof data.poseDuration === 'number' ? data.poseDuration : 3.0);
      const weight = typeof data.weight === 'number' ? data.weight : 1.0;
      directBoneController.setBones(boneData, duration, weight);
    }
    if (data.type === 'reset_pose' || data.type === 'clear_pose') {
      directBoneController.clear();
    }

    if (data.motion) {
      motionController.setMotion(data.motion);
    }

    if (data.expression) {
      setExpression(data.expression);
    }

    if (data.audio) {
      playAudioAndAnimate("data:audio/mp3;base64," + data.audio, data.motion, data.expression);
    }
  };
}

connectWebSocket();

// Sambung ulang otomatis saat tab HP kembali aktif atau internet pulih
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'visible') {
    if (!socket || socket.readyState === WebSocket.CLOSED) {
      wsReconnectDelay = 1000;
      connectWebSocket();
    }
  }
});
window.addEventListener('online', () => {
  if (!socket || socket.readyState === WebSocket.CLOSED) {
    wsReconnectDelay = 1000;
    connectWebSocket();
  }
});

// ===== Penanganan File Upload =====
let selectedFilePayload = null;
const attachBtn = document.getElementById('attachBtn');
const fileInput = document.getElementById('fileInput');
const filePreviewBar = document.getElementById('filePreviewBar');
const fileNameLabel = document.getElementById('fileNameLabel');
const removeFileBtn = document.getElementById('removeFileBtn');

attachBtn.addEventListener('click', () => {
  fileInput.click();
});

fileInput.addEventListener('change', (e) => {
  const file = e.target.files[0];
  if (!file) return;

  if (file.size > 25 * 1024 * 1024) {
    alert("Ukuran file maksimal 25 MB ya!");
    clearSelectedFile();
    return;
  }

  const reader = new FileReader();
  reader.onload = () => {
    selectedFilePayload = {
      name: file.name,
      type: file.type || 'application/octet-stream',
      size: file.size,
      base64: reader.result
    };
    const sizeStr = file.size > 1024 * 1024
      ? (file.size / (1024 * 1024)).toFixed(1) + ' MB'
      : Math.max(1, Math.round(file.size / 1024)) + ' KB';
    fileNameLabel.innerText = `${file.name} (${sizeStr})`;
    filePreviewBar.style.display = 'flex';
  };
  reader.readAsDataURL(file);
});

function clearSelectedFile() {
  selectedFilePayload = null;
  fileInput.value = '';
  filePreviewBar.style.display = 'none';
  fileNameLabel.innerText = '';
}

removeFileBtn.addEventListener('click', clearSelectedFile);

// ===== Fitur 1: Sensitivitas Mic, Penguat Suara Pelan & Filter Kipas =====
const micBtn = document.getElementById('micBtn');
const micSettingsBtn = document.getElementById('micSettingsBtn');
const micSettingsPanel = document.getElementById('micSettingsPanel');
const closeMicSettingsBtn = document.getElementById('closeMicSettingsBtn');

const presetQuietBtn = document.getElementById('presetQuietBtn');
const presetNormalBtn = document.getElementById('presetNormalBtn');
const presetNoisyBtn = document.getElementById('presetNoisyBtn');

const micVolumeBar = document.getElementById('micVolumeBar');
const currentVolumeText = document.getElementById('currentVolumeText');
const gateStatusBadge = document.getElementById('gateStatusBadge');

const micThresholdSlider = document.getElementById('micThresholdSlider');
const thresholdValueText = document.getElementById('thresholdValueText');
const micThresholdMarker = document.getElementById('micThresholdMarker');

const micBoostSlider = document.getElementById('micBoostSlider');
const boostValueText = document.getElementById('boostValueText');

const toggleCompressor = document.getElementById('toggleCompressor');
const toggleHighPass = document.getElementById('toggleHighPass');
const toggleNoiseSuppression = document.getElementById('toggleNoiseSuppression');
const autoCalibrateMicBtn = document.getElementById('autoCalibrateMicBtn');
const calibrationFeedback = document.getElementById('calibrationFeedback');

const voiceStatus = document.getElementById('voiceStatus');
const userInput = document.getElementById('userInput');
const defaultPlaceholder = userInput.placeholder;

// Load preferensi tersimpan (Default: Ramah Suara Pelan & Lembut)
let micThreshold = parseInt(localStorage.getItem('mooie_mic_threshold') || '6', 10);
let micBoostGain = parseFloat(localStorage.getItem('mooie_mic_boost') || '1.8');
let micUseCompressor = localStorage.getItem('mooie_mic_compressor') !== 'false';
let micUseHighPass = localStorage.getItem('mooie_mic_highpass') !== 'false';
let micUseNoiseSuppression = localStorage.getItem('mooie_mic_noisesupp') !== 'false';

micThresholdSlider.value = micThreshold;
thresholdValueText.innerText = micThreshold + '%';
micThresholdMarker.style.left = micThreshold + '%';

micBoostSlider.value = micBoostGain;
boostValueText.innerText = micBoostGain.toFixed(1) + 'x';

toggleCompressor.checked = micUseCompressor;
toggleHighPass.checked = micUseHighPass;
toggleNoiseSuppression.checked = micUseNoiseSuppression;

// State Web Audio DSP Pipeline
let isMicToggleOn = false;
let isPreviewingMic = false;
let rawMediaStream = null;
let mediaRecorder = null;
let audioChunks = [];

let dspAudioCtx = null;
let dspSourceNode = null;
let dspHighPassNode = null;
let dspPreGainNode = null;
let dspCompressorNode = null;
let dspAnalyserNode = null;
let dspDestNode = null;
let dspMeterAnimId = null;
let dspGateReleaseTime = 0;
const dspSampleBuffer = new Uint8Array(512);

// Optional SpeechRecognition untuk live preview teks saat bicara
const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
let liveRecognizer = null;
let liveRecognizedText = '';

function resetMicBtnUI() {
  isMicToggleOn = false;
  micBtn.classList.remove('recording');
  micBtn.innerHTML = '<i class="bi bi-mic-fill"></i>';
  micBtn.title = 'Bicara ke Mooie (Klik untuk Toggle ON)';
  userInput.placeholder = defaultPlaceholder;
}

// Fungsi Pengaturan Preset
function applyPreset(name) {
  if (presetQuietBtn) presetQuietBtn.classList.remove('active');
  if (presetNormalBtn) presetNormalBtn.classList.remove('active');
  if (presetNoisyBtn) presetNoisyBtn.classList.remove('active');

  if (name === 'quiet') {
    if (presetQuietBtn) presetQuietBtn.classList.add('active');
    micThreshold = 5;
    micBoostGain = 2.2;
    micUseCompressor = true;
    micUseHighPass = true;
  } else if (name === 'normal') {
    if (presetNormalBtn) presetNormalBtn.classList.add('active');
    micThreshold = 8;
    micBoostGain = 1.6;
    micUseCompressor = true;
    micUseHighPass = true;
  } else if (name === 'noisy') {
    if (presetNoisyBtn) presetNoisyBtn.classList.add('active');
    micThreshold = 14;
    micBoostGain = 1.0;
    micUseCompressor = false;
    micUseHighPass = true;
  }

  micThresholdSlider.value = micThreshold;
  thresholdValueText.innerText = micThreshold + '%';
  micThresholdMarker.style.left = micThreshold + '%';
  micBoostSlider.value = micBoostGain;
  boostValueText.innerText = micBoostGain.toFixed(1) + 'x';
  toggleCompressor.checked = micUseCompressor;
  toggleHighPass.checked = micUseHighPass;

  localStorage.setItem('mooie_mic_threshold', micThreshold.toString());
  localStorage.setItem('mooie_mic_boost', micBoostGain.toString());
  localStorage.setItem('mooie_mic_compressor', micUseCompressor.toString());
  localStorage.setItem('mooie_mic_highpass', micUseHighPass.toString());

  if (dspPreGainNode && dspAudioCtx) {
    dspPreGainNode.gain.setValueAtTime(micBoostGain, dspAudioCtx.currentTime);
  }
  if (dspCompressorNode && dspAudioCtx) {
    dspCompressorNode.threshold.setValueAtTime(micUseCompressor ? -40 : 0, dspAudioCtx.currentTime);
    dspCompressorNode.ratio.setValueAtTime(micUseCompressor ? 6 : 1, dspAudioCtx.currentTime);
  }
}

if (presetQuietBtn) presetQuietBtn.addEventListener('click', () => applyPreset('quiet'));
if (presetNormalBtn) presetNormalBtn.addEventListener('click', () => applyPreset('normal'));
if (presetNoisyBtn) presetNoisyBtn.addEventListener('click', () => applyPreset('noisy'));

micThresholdSlider.addEventListener('input', (e) => {
  micThreshold = parseInt(e.target.value, 10);
  thresholdValueText.innerText = micThreshold + '%';
  micThresholdMarker.style.left = micThreshold + '%';
  localStorage.setItem('mooie_mic_threshold', micThreshold.toString());
  if (presetQuietBtn) presetQuietBtn.classList.remove('active');
  if (presetNormalBtn) presetNormalBtn.classList.remove('active');
  if (presetNoisyBtn) presetNoisyBtn.classList.remove('active');
});

micBoostSlider.addEventListener('input', (e) => {
  micBoostGain = parseFloat(e.target.value);
  boostValueText.innerText = micBoostGain.toFixed(1) + 'x';
  localStorage.setItem('mooie_mic_boost', micBoostGain.toString());
  if (dspPreGainNode && dspAudioCtx) {
    dspPreGainNode.gain.setValueAtTime(micBoostGain, dspAudioCtx.currentTime);
  }
});

toggleCompressor.addEventListener('change', (e) => {
  micUseCompressor = e.target.checked;
  localStorage.setItem('mooie_mic_compressor', micUseCompressor.toString());
  if (dspCompressorNode && dspAudioCtx) {
    dspCompressorNode.threshold.setValueAtTime(micUseCompressor ? -40 : 0, dspAudioCtx.currentTime);
    dspCompressorNode.ratio.setValueAtTime(micUseCompressor ? 6 : 1, dspAudioCtx.currentTime);
  }
});

toggleHighPass.addEventListener('change', (e) => {
  micUseHighPass = e.target.checked;
  localStorage.setItem('mooie_mic_highpass', micUseHighPass.toString());
  if (dspHighPassNode && dspAudioCtx) {
    dspHighPassNode.frequency.setValueAtTime(micUseHighPass ? 100 : 10, dspAudioCtx.currentTime);
  }
});

toggleNoiseSuppression.addEventListener('change', (e) => {
  micUseNoiseSuppression = e.target.checked;
  localStorage.setItem('mooie_mic_noisesupp', micUseNoiseSuppression.toString());
});

// Inisialisasi rantai DSP Web Audio API (Dengan Pre-Gain Booster & Dynamics Compressor)
function setupAudioDSP(stream) {
  const AudioCtx = window.AudioContext || window.webkitAudioContext;
  if (!dspAudioCtx || dspAudioCtx.state === 'closed') {
    dspAudioCtx = new AudioCtx();
  }
  if (dspAudioCtx.state === 'suspended') {
    dspAudioCtx.resume().catch(() => {});
  }

  try {
    if (dspSourceNode) dspSourceNode.disconnect();
    if (dspHighPassNode) dspHighPassNode.disconnect();
    if (dspPreGainNode) dspPreGainNode.disconnect();
    if (dspCompressorNode) dspCompressorNode.disconnect();
    if (dspAnalyserNode) dspAnalyserNode.disconnect();
  } catch(e) {}

  dspSourceNode = dspAudioCtx.createMediaStreamSource(stream);

  // 1. High-Pass Filter: Memotong gemuruh dan dengung motor kipas frekuensi rendah (< 100Hz)
  dspHighPassNode = dspAudioCtx.createBiquadFilter();
  dspHighPassNode.type = 'highpass';
  dspHighPassNode.frequency.setValueAtTime(micUseHighPass ? 100 : 10, dspAudioCtx.currentTime);
  dspHighPassNode.Q.setValueAtTime(0.7, dspAudioCtx.currentTime);

  // 2. Pre-Gain Booster (Penguat Suara Pelan): Mendongkrak vokal pelan/bisikan
  dspPreGainNode = dspAudioCtx.createGain();
  dspPreGainNode.gain.setValueAtTime(micBoostGain, dspAudioCtx.currentTime);

  // 3. Dynamics Compressor: Mengangkat suara pelan/lembut dan menjaga suara keras tidak distorsi
  dspCompressorNode = dspAudioCtx.createDynamicsCompressor();
  dspCompressorNode.threshold.setValueAtTime(micUseCompressor ? -40 : 0, dspAudioCtx.currentTime);
  dspCompressorNode.knee.setValueAtTime(24, dspAudioCtx.currentTime);
  dspCompressorNode.ratio.setValueAtTime(micUseCompressor ? 6 : 1, dspAudioCtx.currentTime);
  dspCompressorNode.attack.setValueAtTime(0.003, dspAudioCtx.currentTime);
  dspCompressorNode.release.setValueAtTime(0.25, dspAudioCtx.currentTime);

  // 4. Analyser Node: Membaca level waveform audio untuk VU Meter & Indikator
  dspAnalyserNode = dspAudioCtx.createAnalyser();
  dspAnalyserNode.fftSize = 512;
  dspAnalyserNode.smoothingTimeConstant = 0.25;

  // 5. Destination Stream Bersih ke MediaRecorder (Bebas dari hard-mute gate)
  dspDestNode = dspAudioCtx.createMediaStreamDestination();

  // Hubungkan rantai DSP
  dspSourceNode.connect(dspHighPassNode);
  dspHighPassNode.connect(dspPreGainNode);
  dspPreGainNode.connect(dspCompressorNode);
  dspCompressorNode.connect(dspAnalyserNode);
  dspCompressorNode.connect(dspDestNode);

  startMeterLoop();
  return dspDestNode.stream;
}

function startMeterLoop() {
  if (dspMeterAnimId) cancelAnimationFrame(dspMeterAnimId);

  function updateMeter() {
    if (!dspAnalyserNode) return;
    dspAnalyserNode.getByteTimeDomainData(dspSampleBuffer);

    let sumSquares = 0;
    for (let i = 0; i < dspSampleBuffer.length; i++) {
      const norm = (dspSampleBuffer[i] - 128) / 128;
      sumSquares += norm * norm;
    }
    const rms = Math.sqrt(sumSquares / dspSampleBuffer.length);
    const volPercent = Math.min(100, Math.round(rms * 240));

    if (micVolumeBar) micVolumeBar.style.width = volPercent + '%';
    if (currentVolumeText) currentVolumeText.innerText = volPercent + '%';

    const now = Date.now();
    if (volPercent >= micThreshold) {
      dspGateReleaseTime = now + 400; // Hold time 400ms
      if (gateStatusBadge) {
        gateStatusBadge.innerText = 'SUARA MASUK (Aktif)';
        gateStatusBadge.className = 'gate-badge gate-open';
      }
    } else {
      if (now > dspGateReleaseTime) {
        if (gateStatusBadge) {
          gateStatusBadge.innerText = 'TEREDAM (Kipas)';
          gateStatusBadge.className = 'gate-badge gate-closed';
        }
      }
    }

    dspMeterAnimId = requestAnimationFrame(updateMeter);
  }

  dspMeterAnimId = requestAnimationFrame(updateMeter);
}

function cleanupAudioDSP() {
  if (dspMeterAnimId) {
    cancelAnimationFrame(dspMeterAnimId);
    dspMeterAnimId = null;
  }
  if (rawMediaStream) {
    rawMediaStream.getTracks().forEach(t => t.stop());
    rawMediaStream = null;
  }
  try {
    if (dspSourceNode) dspSourceNode.disconnect();
    if (dspHighPassNode) dspHighPassNode.disconnect();
    if (dspPreGainNode) dspPreGainNode.disconnect();
    if (dspCompressorNode) dspCompressorNode.disconnect();
    if (dspAnalyserNode) dspAnalyserNode.disconnect();
  } catch (e) {}
  if (micVolumeBar) micVolumeBar.style.width = '0%';
  if (currentVolumeText) currentVolumeText.innerText = '0%';
  if (gateStatusBadge) {
    gateStatusBadge.innerText = 'TEREDAM (Kipas)';
    gateStatusBadge.className = 'gate-badge gate-closed';
  }
}

// Toggle Buka/Tutup Panel Pengaturan Mic
micSettingsBtn.addEventListener('click', async () => {
  const isVisible = micSettingsPanel.style.display === 'flex';
  if (isVisible) {
    micSettingsPanel.style.display = 'none';
    micSettingsBtn.classList.remove('active');
    if (isPreviewingMic && !isMicToggleOn) {
      cleanupAudioDSP();
      isPreviewingMic = false;
    }
  } else {
    micSettingsPanel.style.display = 'flex';
    micSettingsBtn.classList.add('active');
    if (!isMicToggleOn && !rawMediaStream) {
      try {
        isPreviewingMic = true;
        rawMediaStream = await navigator.mediaDevices.getUserMedia({
          audio: {
            noiseSuppression: micUseNoiseSuppression,
            echoCancellation: true,
            autoGainControl: true
          }
        });
        setupAudioDSP(rawMediaStream);
      } catch (e) {
        console.warn("Izin mic untuk live meter ditolak:", e);
      }
    }
  }
});

closeMicSettingsBtn.addEventListener('click', () => {
  micSettingsPanel.style.display = 'none';
  micSettingsBtn.classList.remove('active');
  if (isPreviewingMic && !isMicToggleOn) {
    cleanupAudioDSP();
    isPreviewingMic = false;
  }
});

// Kalibrasi Derau Otomatis
autoCalibrateMicBtn.addEventListener('click', async () => {
  autoCalibrateMicBtn.disabled = true;
  calibrationFeedback.innerText = '⏳ Mengukur kebisingan kipas (harap diam 1.5 detik)...';

  let localStream = rawMediaStream;
  let createdStream = false;
  if (!localStream) {
    try {
      localStream = await navigator.mediaDevices.getUserMedia({
        audio: {
          noiseSuppression: micUseNoiseSuppression,
          echoCancellation: true,
          autoGainControl: true
        }
      });
      setupAudioDSP(localStream);
      createdStream = true;
    } catch (err) {
      calibrationFeedback.innerText = '❌ Gagal mengakses mikrofon!';
      autoCalibrateMicBtn.disabled = false;
      return;
    }
  }

  let maxNoiseLevel = 0;
  const calibrateStart = Date.now();
  const calibrateInterval = setInterval(() => {
    if (dspAnalyserNode) {
      dspAnalyserNode.getByteTimeDomainData(dspSampleBuffer);
      let sumSquares = 0;
      for (let i = 0; i < dspSampleBuffer.length; i++) {
        const norm = (dspSampleBuffer[i] - 128) / 128;
        sumSquares += norm * norm;
      }
      const rms = Math.sqrt(sumSquares / dspSampleBuffer.length);
      const lvl = Math.min(100, Math.round(rms * 240));
      if (lvl > maxNoiseLevel) maxNoiseLevel = lvl;
    }

    if (Date.now() - calibrateStart >= 1500) {
      clearInterval(calibrateInterval);
      // Ambang optimal = desau kipas puncak + 3% (maks 25% agar suara pelan tetap tembus)
      const recommendedThreshold = Math.min(25, Math.max(5, maxNoiseLevel + 3));
      micThreshold = recommendedThreshold;
      micThresholdSlider.value = recommendedThreshold;
      thresholdValueText.innerText = recommendedThreshold + '%';
      micThresholdMarker.style.left = recommendedThreshold + '%';
      localStorage.setItem('mooie_mic_threshold', recommendedThreshold.toString());

      calibrationFeedback.innerText = `✅ Derau kipas terukur di ${maxNoiseLevel}%. Ambang suara disetel ke ${recommendedThreshold}%!`;
      autoCalibrateMicBtn.disabled = false;

      if (createdStream && !isMicToggleOn && micSettingsPanel.style.display !== 'flex') {
        cleanupAudioDSP();
      }
    }
  }, 50);
});

// ===== Klik Tombol Mikrofon Utama =====
micBtn.addEventListener('click', async () => {
  unlockAudioForMobile();
  // Hentikan ucapan Mooie saat user mulai bicara (barge-in)
  if (!isMicToggleOn && (isSpeaking || isQueuePlaying || isStreamingResponse)) {
    activeStreamId = null;
    stopSpeaking();
    if (socket && socket.readyState === WebSocket.OPEN) {
      try { socket.send(JSON.stringify({ type: 'stop' })); } catch (e) {}
    }
  }
  // -------------------------------------------------------------
  // TOGGLE OFF: Berhenti merekam suara -> Kirim audio ter-boost ke Whisper
  // -------------------------------------------------------------
  if (isMicToggleOn) {
    resetMicBtnUI();
    voiceStatus.style.display = 'block';
    voiceStatus.innerText = '⏳ Memproses rekaman suara menjadi teks...';

    if (liveRecognizer) {
      try { liveRecognizer.stop(); } catch(e) {}
    }

    if (mediaRecorder && mediaRecorder.state !== 'inactive') {
      mediaRecorder.onstop = () => {
        if (micSettingsPanel.style.display !== 'flex') {
          cleanupAudioDSP();
          isPreviewingMic = false;
        }

        const mime = mediaRecorder.mimeType || 'audio/webm';
        const audioBlob = new Blob(audioChunks, { type: mime });
        audioChunks = [];

        // 1. Cek apakah live recognizer sudah menangkap teks
        const previewText = (liveRecognizedText || userInput.value).trim();
        if (previewText && previewText.length >= 2) {
          userInput.value = previewText;
          voiceStatus.innerText = `✅ Suara terdeteksi: "${previewText}"`;
          sendMessage();
          setTimeout(() => { voiceStatus.style.display = 'none'; }, 2000);
          return;
        }

        // 2. Kirim audio bersih ter-boost ke Groq Whisper
        if (audioBlob.size > 500) {
          voiceStatus.innerText = '⏳ Mentranskripsi rekaman suara ke teks...';
          const reader = new FileReader();
          reader.onloadend = () => {
            const base64Audio = reader.result;
            if (socket && socket.readyState === WebSocket.OPEN) {
              renderSubtitle('Mooie sedang mendengarkan suaramu...', '', null, 'thinking');
              socket.send(JSON.stringify({
                voice_audio: {
                  base64: base64Audio,
                  mime: mime
                }
              }));
            }
          };
          reader.readAsDataURL(audioBlob);
        } else {
          voiceStatus.innerText = '⚠️ Rekaman terlalu singkat. Silakan coba bicara lagi ya~';
          setTimeout(() => { voiceStatus.style.display = 'none'; }, 2500);
        }
      };

      try { mediaRecorder.stop(); } catch (e) { console.warn(e); }
    }
    return;
  }

  // -------------------------------------------------------------
  // TOGGLE ON: Mulai merekam suara pengguna (Penguat Vokal & Filter Kipas)
  // -------------------------------------------------------------
  if (window.location.protocol === 'file:') {
    voiceStatus.style.display = 'block';
    voiceStatus.innerHTML = '<i class="bi bi-info-circle-fill"></i> Browser memblokir mic di file lokal!<br/>Silakan buka via <b>http://localhost:8000</b> di browser ya~';
    setTimeout(() => { voiceStatus.style.display = 'none'; }, 6000);
  }

  try {
    if (!rawMediaStream) {
      rawMediaStream = await navigator.mediaDevices.getUserMedia({
        audio: {
          noiseSuppression: micUseNoiseSuppression,
          echoCancellation: true,
          autoGainControl: true // AGC browser membantu mengangkat bisikan pelan
        }
      });
    }
  } catch (err) {
    console.warn('Izin mic gagal:', err);
    voiceStatus.style.display = 'block';
    voiceStatus.innerHTML = '<i class="bi bi-exclamation-triangle-fill"></i> Akses mikrofon diblokir! Izinkan di pengaturan browser.';
    setTimeout(() => { voiceStatus.style.display = 'none'; }, 4000);
    return;
  }

  // Bangun rantai Web Audio DSP & ambil clean stream yang ter-boost
  const filteredStream = setupAudioDSP(rawMediaStream);

  audioChunks = [];
  let mimeType = 'audio/webm';
  if (window.MediaRecorder) {
    if (!MediaRecorder.isTypeSupported('audio/webm')) {
      if (MediaRecorder.isTypeSupported('audio/mp4')) mimeType = 'audio/mp4';
      else if (MediaRecorder.isTypeSupported('audio/ogg')) mimeType = 'audio/ogg';
      else mimeType = '';
    }
  }

  try {
    mediaRecorder = mimeType ? new MediaRecorder(filteredStream, { mimeType }) : new MediaRecorder(filteredStream);
    mediaRecorder.ondataavailable = (e) => {
      if (e.data && e.data.size > 0) audioChunks.push(e.data);
    };
    mediaRecorder.start(250);
  } catch (e) {
    console.error("Gagal memulai MediaRecorder:", e);
  }

  isMicToggleOn = true;
  micBtn.classList.add('recording');
  micBtn.innerHTML = '<i class="bi bi-stop-fill"></i>';
  micBtn.title = 'Klik untuk selesai merekam & kirim (Toggle OFF)';
  userInput.placeholder = 'Sedang merekam suara... Bicara santai ke Mooie.';
  userInput.value = '';
  voiceStatus.style.display = 'block';
  voiceStatus.innerHTML = '<span style="color:#ef4444;font-weight:700;"><i class="bi bi-record-circle-fill"></i> MEREKAM AKTIF</span> — Bicara pelan atau santai. Klik tombol stop jika selesai.';

  liveRecognizedText = '';
  if (SpeechRecognition) {
    try {
      liveRecognizer = new SpeechRecognition();
      liveRecognizer.lang = 'id-ID';
      liveRecognizer.continuous = true;
      liveRecognizer.interimResults = true;
      liveRecognizer.onresult = (event) => {
        let interim = '';
        for (let i = event.resultIndex; i < event.results.length; i++) {
          const item = event.results[i];
          if (item.isFinal) liveRecognizedText += item[0].transcript + ' ';
          else interim += item[0].transcript;
        }
        const live = (liveRecognizedText + interim).trim();
        if (live) userInput.value = live;
      };
      liveRecognizer.onerror = () => {};
      liveRecognizer.start();
    } catch(e) {}
  }
});

// ===== Kirim Pesan =====
function sendMessage() {
  unlockAudioForMobile();
  const input = document.getElementById('userInput');
  const textVal = input.value.trim();

  if ((textVal !== '' || selectedFilePayload) && socket && socket.readyState === WebSocket.OPEN) {
    // Barge-in instan: hentikan antrean audio lama saat user kirim pesan baru
    activeStreamId = null;
    stopSpeaking();

    const payload = {
      text: textVal
    };

    if (selectedFilePayload) {
      payload.file = selectedFilePayload;
      renderSubtitle(`Mooie sedang membaca & memahami ${selectedFilePayload.name}... Tunggu sebentar ya~`, '', null, 'thinking');
    } else if (textVal !== '') {
      renderSubtitle('Mooie sedang berpikir...', '', null, 'thinking');
    }

    socket.send(JSON.stringify(payload));
    input.value = '';
    clearSelectedFile();
  }
}

document.getElementById('sendBtn').addEventListener('click', sendMessage);
document.getElementById('userInput').addEventListener('keypress', (e) => {
  if (e.key === 'Enter') sendMessage();
});

// ===== Companion Drawer Controller (Riwayat, Memori, Avatar/Pencahayaan, & Kontrol Lokal) =====
const companionHubBtn = document.getElementById('companionHubBtn');
const companionDrawerOverlay = document.getElementById('companionDrawerOverlay');
const closeCompanionDrawerBtn = document.getElementById('closeCompanionDrawerBtn');
const drawerToast = document.getElementById('drawerToast');
const localTabBtn = document.getElementById('localTabBtn');
const openBgFromDrawerBtn = document.getElementById('openBgFromDrawerBtn');
const refreshHistoryBtn = document.getElementById('refreshHistoryBtn');
const refreshLocalBtn = document.getElementById('refreshLocalBtn');
const localBrowserResetBtn = document.getElementById('localBrowserResetBtn');
const localBrowserAbortBtn = document.getElementById('localBrowserAbortBtn');

let isLocalHostClient = false;
let drawerToastTimer = null;

function showDrawerToast(msg) {
  if (!drawerToast) return;
  drawerToast.textContent = msg;
  drawerToast.style.display = 'block';
  if (drawerToastTimer) clearTimeout(drawerToastTimer);
  drawerToastTimer = setTimeout(() => {
    drawerToast.style.display = 'none';
  }, 3200);
}

function syncAvatarAndLightingButtons() {
  document.querySelectorAll('[data-avatar-key]').forEach((btn) => {
    btn.classList.toggle('active', btn.dataset.avatarKey === currentAvatarKey);
  });
  document.querySelectorAll('[data-light-mode]').forEach((btn) => {
    btn.classList.toggle('active', btn.dataset.lightMode === lightingMode);
  });
}
syncAvatarAndLightingButtons();

document.querySelectorAll('[data-avatar-key]').forEach((btn) => {
  btn.addEventListener('click', () => {
    const key = btn.dataset.avatarKey;
    if (key && key !== currentAvatarKey) {
      loadVrmAvatar(key);
      showDrawerToast(`Mengganti avatar ke ${key === 'hangout' ? 'Mooie Hangout' : 'Mooie Classic'}...`);
    }
  });
});

document.querySelectorAll('[data-light-mode]').forEach((btn) => {
  btn.addEventListener('click', () => {
    setLightingMode(btn.dataset.lightMode);
    showDrawerToast(`Pencahayaan diubah ke mode ${lightingMode === 'bright' ? 'Siang Cerah' : 'Otomatis Jam'}.`);
  });
});

function switchDrawerTab(tabName) {
  document.querySelectorAll('.drawer-tab').forEach((t) => {
    t.classList.toggle('active', t.dataset.drawerTab === tabName);
  });
  document.querySelectorAll('.drawer-pane').forEach((p) => {
    p.classList.toggle('active', p.id === `drawerPane-${tabName}`);
  });
  if (tabName === 'local' && isLocalHostClient) {
    loadLocalControlPanel();
  }
}

document.querySelectorAll('.drawer-tab').forEach((tab) => {
  tab.addEventListener('click', () => {
    switchDrawerTab(tab.dataset.drawerTab);
  });
});

async function loadCompanionOverview() {
  try {
    const resp = await fetch('/api/companion/overview', { cache: 'no-store' });
    if (!resp.ok) return;
    const data = await resp.json();
    if (data.status !== 'ok') return;

    isLocalHostClient = !!data.is_local;
    if (localTabBtn) {
      localTabBtn.style.display = isLocalHostClient ? 'inline-flex' : 'none';
    }

    // 1. Render Riwayat Obrolan
    const histEl = document.getElementById('historyListContainer');
    if (histEl) {
      const hist = Array.isArray(data.history) ? data.history : [];
      if (hist.length === 0) {
        histEl.innerHTML = '<div class="drawer-empty">Belum ada riwayat obrolan di sesi ini.</div>';
      } else {
        histEl.innerHTML = '';
        hist.slice().reverse().forEach((item) => {
          const isUserRole = item.role === 'user';
          const card = document.createElement('div');
          card.className = `history-item ${isUserRole ? 'role-user' : 'role-assistant'}`;
          const previewText = String(item.content || '');
          card.innerHTML = `
            <div class="history-role-tag">
              <span>${isUserRole ? 'Kamu' : 'Mooie'}</span>
              ${isUserRole ? '' : '<span style="font-weight:500;color:#64748b;font-size:10px;">Klik untuk tampilkan</span>'}
            </div>
            <div>${escapeHtml(previewText.length > 260 ? previewText.slice(0, 260) + '…' : previewText)}</div>
          `;
          if (!isUserRole) {
            card.addEventListener('click', () => {
              renderSubtitle(previewText, '', null, 'relaxed');
              if (companionDrawerOverlay) companionDrawerOverlay.style.display = 'none';
            });
          }
          histEl.appendChild(card);
        });
      }
    }

    // 2. Render Kedekatan (Affection)
    const aff = data.affection || {};
    const lvl = Math.min(5, Math.max(1, Number(aff.affection_level || 1)));
    const affBadge = document.getElementById('affectionLevelBadge');
    const affBar = document.getElementById('affectionBarFill');
    const affDays = document.getElementById('affectionDaysText');
    const affCount = document.getElementById('affectionCountText');
    if (affBadge) affBadge.textContent = `Level ${lvl} / 5`;
    if (affBar) affBar.style.width = `${Math.round((lvl / 5) * 100)}%`;
    if (affDays) affDays.textContent = `${aff.days_together || 0} hari bersama`;
    if (affCount) affCount.textContent = `${aff.interaction_count || 0} interaksi`;

    // 3. Render Topik Favorit (dynamic_preferences)
    const topicsEl = document.getElementById('topicsChipContainer');
    if (topicsEl) {
      const topics = Array.isArray(data.topics) ? data.topics : [];
      if (topics.length === 0) {
        topicsEl.innerHTML = '<div class="drawer-empty">Mooie akan mengingat topik favoritmu secara alami~</div>';
      } else {
        topicsEl.innerHTML = topics.map((t) => `
          <span class="topic-chip" title="${escapeHtml(t.opinion || '')}">
            <span>${escapeHtml(t.item || '')}</span>
            <span class="lv">Lv.${escapeHtml(t.depth_level || 1)}</span>
          </span>
        `).join('');
      }
    }

    // 4. Render Jurnal Harian
    const journalEl = document.getElementById('journalListContainer');
    if (journalEl) {
      const journals = Array.isArray(data.journals) ? data.journals : [];
      if (journals.length === 0) {
        journalEl.innerHTML = '<div class="drawer-empty">Belum ada catatan jurnal 7 hari terakhir.</div>';
      } else {
        journalEl.innerHTML = journals.map((j) => `
          <div class="journal-item">
            <div class="journal-date"><i class="bi bi-calendar-heart"></i> ${escapeHtml(j.entry_date || '')}</div>
            <div>${escapeHtml(j.summary || '')}</div>
          </div>
        `).join('');
      }
    }

    // 5. Pending Coding Plan (hanya lokal)
    const pendingEl = document.getElementById('localCodingPendingContainer');
    if (pendingEl) {
      if (isLocalHostClient && data.pending_coding_plan) {
        const p = data.pending_coding_plan;
        pendingEl.style.display = 'block';
        pendingEl.innerHTML = `
          <div class="local-card" style="border-color:rgba(2,132,199,0.4);background:rgba(240,249,255,0.95);">
            <div class="local-row">
              <strong>Plan Menunggu: ${escapeHtml(p.project_name)}</strong>
              <span class="local-pill-ok">${escapeHtml(p.language || 'auto')}</span>
            </div>
            <div style="font-size:11.5px;color:#475569;">${escapeHtml((p.staged_files || []).join(', '))}</div>
            <div class="local-actions">
              <button id="applyPendingPlanBtn" class="local-action-btn"><i class="bi bi-check2-circle"></i> Terapkan (/apply)</button>
            </div>
          </div>
        `;
        const applyBtn = document.getElementById('applyPendingPlanBtn');
        if (applyBtn) {
          applyBtn.addEventListener('click', () => {
            if (socket && socket.readyState === WebSocket.OPEN) {
              socket.send(JSON.stringify({ text: '/apply' }));
              showDrawerToast('Mengirim perintah /apply ke Mooie...');
              if (companionDrawerOverlay) companionDrawerOverlay.style.display = 'none';
            }
          });
        }
      } else {
        pendingEl.style.display = 'none';
        pendingEl.innerHTML = '';
      }
    }
  } catch (e) {
    console.warn('[Companion Overview] Gagal memuat:', e);
  }
}

async function loadLocalControlPanel() {
  if (!isLocalHostClient) return;

  // 1. Skills List
  const skillsEl = document.getElementById('localSkillsContainer');
  try {
    const sResp = await fetch('/api/skills/list', { cache: 'no-store' });
    if (sResp.ok && skillsEl) {
      const sData = await sResp.json();
      const list = sData.skills || [];
      if (list.length === 0) {
        skillsEl.innerHTML = '<div class="drawer-empty">Tidak ada skill terdaftar.</div>';
      } else {
        skillsEl.innerHTML = list.map((s) => `
          <div class="local-row">
            <div>
              <strong>${escapeHtml(s.name)}</strong>
              <span style="font-size:11px;color:#64748b;">v${escapeHtml(s.version || '1.0')}</span>
            </div>
            <span class="${s.enabled ? 'local-pill-ok' : 'local-pill-off'}">${s.enabled ? 'AKTIF' : 'NONAKTIF'}</span>
          </div>
        `).join('');
      }
    }
  } catch (e) {}

  // 2. Browser Status
  try {
    const bResp = await fetch('/api/browser/status', { cache: 'no-store' });
    if (bResp.ok) {
      const bData = await bResp.json();
      const info = (bData.result && bData.result.data) || {};
      const textEl = document.getElementById('localBrowserStatusText');
      const badgeEl = document.getElementById('localBrowserBadge');
      const isRunning = !!(info.running || info.page_open || info.active);
      if (textEl) {
        textEl.textContent = info.url ? `Aktif: ${info.url}` : (bData.result && bData.result.message) || 'Browser Playwright siaga';
      }
      if (badgeEl) {
        badgeEl.className = isRunning ? 'local-pill-ok' : 'local-pill-off';
        badgeEl.textContent = info.aborted ? 'ABORTED' : (isRunning ? 'AKTIF' : 'IDLE');
      }
    }
  } catch (e) {}

  // 3. Coding Projects
  const projEl = document.getElementById('localCodingProjectsContainer');
  try {
    const cResp = await fetch('/api/coding/projects', { cache: 'no-store' });
    if (cResp.ok && projEl) {
      const cData = await cResp.json();
      const projects = (cData.result && cData.result.data && cData.result.data.projects) || [];
      if (projects.length === 0) {
        projEl.innerHTML = '<div class="drawer-empty">Belum ada proyek di workspace/projects/.</div>';
      } else {
        projEl.innerHTML = '';
        projects.forEach((p) => {
          const name = typeof p === 'string' ? p : (p.name || p.project_name || 'project');
          const row = document.createElement('div');
          row.className = 'local-row';
          row.style.padding = '4px 0';
          row.innerHTML = `
            <strong style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(name)}</strong>
            <div class="local-actions">
              <button class="local-action-btn" data-preview-proj="${escapeHtml(name)}"><i class="bi bi-play-fill"></i> Preview</button>
              <button class="local-action-btn danger" data-rollback-proj="${escapeHtml(name)}"><i class="bi bi-arrow-counterclockwise"></i> Rollback</button>
            </div>
          `;
          projEl.appendChild(row);
        });

        projEl.querySelectorAll('[data-preview-proj]').forEach((btn) => {
          btn.addEventListener('click', async () => {
            const projName = btn.dataset.previewProj;
            try {
              const r = await fetch('/api/coding/preview', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ action: 'start', project_name: projName }),
              });
              const d = await r.json();
              const safePreviewRe = /^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?(\/.*)?$/;
              if (d.status === 'ok' && typeof d.origin === 'string' && safePreviewRe.test(d.origin)) {
                showDrawerToast(`Preview ${projName} berjalan di ${d.origin}`);
                window.open(d.origin, '_blank', 'noopener,noreferrer');
              } else if (d.status === 'ok' && d.origin) {
                showDrawerToast('Preview ditolak: origin bukan localhost/127.0.0.1.');
              } else {
                showDrawerToast(`Preview gagal: ${d.error || d.message || 'tidak didukung'}`);
              }
            } catch (err) {
              showDrawerToast('Gagal memulai preview server.');
            }
          });
        });

        projEl.querySelectorAll('[data-rollback-proj]').forEach((btn) => {
          btn.addEventListener('click', async () => {
            const projName = btn.dataset.rollbackProj;
            if (!confirm(`Rollback proyek "${projName}" ke commit sebelumnya (HEAD~1)?`)) return;
            try {
              const r = await fetch('/api/coding/rollback', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ project_name: projName, commit_ref: 'HEAD~1' }),
              });
              const d = await r.json();
              showDrawerToast(d.status === 'ok' ? `Rollback ${projName} berhasil.` : `Rollback gagal: ${(d.result && d.result.error) || d.message || ''}`);
            } catch (err) {
              showDrawerToast('Gagal menjalankan rollback.');
            }
          });
        });
      }
    }
  } catch (e) {}
}

if (companionHubBtn && companionDrawerOverlay) {
  companionHubBtn.addEventListener('click', () => {
    companionDrawerOverlay.style.display = 'flex';
    syncAvatarAndLightingButtons();
    loadCompanionOverview();
  });
}
if (closeCompanionDrawerBtn && companionDrawerOverlay) {
  closeCompanionDrawerBtn.addEventListener('click', () => {
    companionDrawerOverlay.style.display = 'none';
  });
}
if (companionDrawerOverlay) {
  companionDrawerOverlay.addEventListener('click', (e) => {
    if (e.target === companionDrawerOverlay) {
      companionDrawerOverlay.style.display = 'none';
    }
  });
}
if (openBgFromDrawerBtn && bgPickerModal && companionDrawerOverlay) {
  openBgFromDrawerBtn.addEventListener('click', () => {
    companionDrawerOverlay.style.display = 'none';
    bgPickerModal.style.display = 'flex';
  });
}
if (refreshHistoryBtn) {
  refreshHistoryBtn.addEventListener('click', () => {
    loadCompanionOverview();
    showDrawerToast('Riwayat & memori disegarkan.');
  });
}
if (refreshLocalBtn) {
  refreshLocalBtn.addEventListener('click', () => {
    loadLocalControlPanel();
    showDrawerToast('Status lokal disegarkan.');
  });
}
if (localBrowserResetBtn) {
  localBrowserResetBtn.addEventListener('click', async () => {
    try {
      const r = await fetch('/api/browser/reset', { method: 'POST' });
      const d = await r.json();
      showDrawerToast(d.status === 'ok' ? 'Browser Playwright berhasil di-reset.' : 'Reset browser gagal.');
      loadLocalControlPanel();
    } catch (e) {
      showDrawerToast('Gagal menghubungi endpoint browser reset.');
    }
  });
}
if (localBrowserAbortBtn) {
  localBrowserAbortBtn.addEventListener('click', async () => {
    try {
      await fetch('/api/browser_abort', { method: 'POST' });
      showDrawerToast('Emergency browser abort dipicu!');
      loadLocalControlPanel();
    } catch (e) {
      showDrawerToast('Gagal memicu browser abort.');
    }
  });
}

// ===== Loop Animasi Utama =====
const clock = new THREE.Clock();
function animate() {
  requestAnimationFrame(animate);
  const deltaTime = clock.getDelta();
  const time = clock.getElapsedTime();

  controls.update();

  if (currentVrm) {
    updatePoseTimer(deltaTime);

    // Pernapasan alami terus menerus (perpaduan dua frekuensi agar tidak metronom kaku)
    const breathWave = Math.sin(time * 1.6) * 0.7 + Math.sin(time * 0.7) * 0.3;
    const breathScale = prefersReducedMotion ? 0.4 : 1.0;
    const breathingOffset = {
      chest: { x: breathWave * 0.015 * breathScale, y: 0, z: 0 },
      neck: { x: -breathWave * 0.006 * breathScale, y: 0, z: 0 },
      spine: { x: breathWave * 0.005 * breathScale, y: 0, z: 0 }
    };

    // Ekstraksi energi vokal asli dari Fish Audio secara real-time
    if (isSpeaking && audioAnalyser && audioDataArray) {
      try {
        audioAnalyser.getByteFrequencyData(audioDataArray);
        let sum = 0;
        const count = Math.min(28, audioDataArray.length);
        for (let i = 1; i < count; i++) {
          sum += audioDataArray[i];
        }
        const rawEnergy = sum / (count * 255.0);
        currentVocalEnergy = THREE.MathUtils.lerp(currentVocalEnergy, rawEnergy, 0.35);
      } catch (e) {
        currentVocalEnergy = THREE.MathUtils.lerp(currentVocalEnergy, 0.25, 0.1);
      }
    } else if (!isSpeaking) {
      currentVocalEnergy = THREE.MathUtils.lerp(currentVocalEnergy, 0.0, 0.15);
    }

    // Gerakan prosedural kontekstual (saat berbicara) + siklus idle dinamis (saat diam) + direct bone manual
    const motionOffsets = motionController.update(deltaTime, time, isSpeaking, currentVocalEnergy);
    const idleOffsets = idleController.update(deltaTime, time, isSpeaking);
    const directOffsets = directBoneController.update(deltaTime);
    const motionAndIdle = scaleOffsets(combineOffsets(motionOffsets, idleOffsets), MOTION_SCALE);
    const combinedOffsets = combineOffsets(motionAndIdle, directOffsets);
    applyPoseWithOffsets(currentBasePose, combinedOffsets, breathingOffset);

    // Update ekspresi wajah halus (smooth lerp tanpa patah)
    updateExpressions(deltaTime);

    // Lip-sync gerakan mulut dinamis saat berbicara (sinkron dengan energi suara asli)
    if (isSpeaking && currentVrm.expressionManager) {
      let targetMouth;
      if (currentVocalEnergy > 0.02) {
        targetMouth = THREE.MathUtils.clamp(currentVocalEnergy * 2.2, 0.08, 0.90);
      } else {
        const mouthWave = Math.sin(time * 11) * 0.45 + Math.sin(time * 17) * 0.25 + 0.2;
        targetMouth = THREE.MathUtils.clamp(mouthWave, 0.05, 0.85);
      }
      mouthWeight = THREE.MathUtils.lerp(mouthWeight, targetMouth, 0.35);
      try {
        currentVrm.expressionManager.setValue('aa', mouthWeight);
      } catch (e) {}
    } else if (mouthWeight > 0.01 && currentVrm.expressionManager) {
      mouthWeight = THREE.MathUtils.lerp(mouthWeight, 0, 0.25);
      try {
        currentVrm.expressionManager.setValue('aa', mouthWeight);
      } catch (e) {}
    }

    // Kedipan mata alami dengan peredam benturan morph target
    updateBlink(deltaTime);
    currentVrm.update(deltaTime);
  }

  if (!isContextLost) {
    renderer.render(scene, camera);
  }
}
animate();

window.addEventListener('resize', () => {
  camera.aspect = window.innerWidth / window.innerHeight;
  camera.updateProjectionMatrix();
  renderer.setSize(window.innerWidth, window.innerHeight);
  if (typeof updateCameraFraming === 'function') {
    updateCameraFraming(false);
  }
});

// Registrasi PWA Service Worker
if ('serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('./sw.js').catch((e) => console.log('PWA SW error:', e));
  });
}
