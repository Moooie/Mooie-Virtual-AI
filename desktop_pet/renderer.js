/**
 * Mooie Desktop Mascot - Renderer Process
 * 
 * Mengelola:
 * - Rendering Three.js WebGL (100% transparan, alpha: true)
 * - Pemuatan model 3D VRM (Mooie_Avatar.vrm)
 * - Animasi kedipan mata, pergantian pose alami, ekspresi emosi, dan lip-sync
 * - Kontrol zoom (mouse wheel) & tombol ukuran (S, M, L) via window.mascotAPI
 * - Komunikasi WebSocket dua arah dengan auto-reconnect & penanganan audio/teks
 */

import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { VRMLoaderPlugin } from '@pixiv/three-vrm';
import { setupAdaptiveLighting } from './js/lighting.js';
import {
  damp,
  POSES,
  DirectBoneController,
  ProceduralMotionController,
  IdleMotionController,
  DesktopRoamingController,
  combineOffsets,
  scaleOffsets,
  ALL_SUPPORTED_BONES,
} from './js/motion_controllers.js';
import {
  BED_TOP,
  BED_FOOT_Z,
  SLEEP_ROOT_TILT,
  SLEEP_WIN_W,
  SLEEP_WIN_H,
  createSleepBed,
  measureSleepPlacement as measureSleepPlacementImpl,
  sleepPoseOffsets as computeSleepPoseOffsets,
  updateSleepStar,
  spawnZzz as spawnZzzImpl,
} from './js/sleep_system.js';

// -------------------------------------------------------------
// 1. SETUP THREE.JS SCENE, CAMERA, & RENDERER (100% TRANSPARAN)
// -------------------------------------------------------------
const container = document.getElementById('canvas-container');
const scene = new THREE.Scene();

// Ukuran dasar jendela (Aspek rasio proporsional dengan ruang headroom aman untuk kepala & caption)
const BASE_WIN_W = 300;
const BASE_WIN_H = 500;

// Kamera Three.js: FOV 30 derajat dengan jarak & ketinggian terkalibrasi agar kepala tidak terpotong
const camera = new THREE.PerspectiveCamera(30, window.innerWidth / window.innerHeight, 0.1, 20.0);
const DEFAULT_CAM_Z = 2.55;
const DEFAULT_CAM_Y = 1.14;
camera.position.set(0.0, DEFAULT_CAM_Y, DEFAULT_CAM_Z);

// Kamera mode tidur: bird's-eye diagonal ~54° dari samping-depan (bukan dari
// ujung kaki) agar badan telentang terbaca sebagai profil, bukan sol sepatu.
// Jarak 4.18 dipilih dari proyeksi 8 sudut kasur: semua tepi kasur masuk frame
// dengan margin ~10% (NDC ±0.90), jadi kasur tidak terpotong.
const SLEEP_CAM_POS = new THREE.Vector3(2.07, 2.94, 1.61);
const SLEEP_CAM_LOOK = new THREE.Vector3(0, 0.30, -0.46);
const camPosTarget = new THREE.Vector3(0, DEFAULT_CAM_Y, DEFAULT_CAM_Z);
const camLookTarget = new THREE.Vector3(0, DEFAULT_CAM_Y, 0);
const camLookCurrent = new THREE.Vector3(0, DEFAULT_CAM_Y, 0);

// WebGLRenderer dengan Alpha murni 100% transparan + hemat daya GPU (pixelRatio capped)
const MAX_PIXEL_RATIO = 1.25;
const renderer = new THREE.WebGLRenderer({
  antialias: true,
  alpha: true,
  premultipliedAlpha: false,
  powerPreference: 'default'
});
renderer.setClearColor(0x000000, 0); // ARGB Alpha 0 (true transparent)
renderer.setSize(window.innerWidth, window.innerHeight);
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, MAX_PIXEL_RATIO));
container.appendChild(renderer.domElement);

// Penanganan WebGL Context Lost & Restored saat GPU terbebani (misal teleport game berat / OBS)
let isContextLost = false;

renderer.domElement.addEventListener('webglcontextlost', (event) => {
  event.preventDefault(); // Mencegah Three.js & browser mematikan WebGL context permanen
  isContextLost = true;
  console.warn('[WebGL] Context lost terdeteksi (lonjakan GPU / teleport game). Menunda rendering frame...');

  // Fallback: Jika dalam 2.5 detik context tidak otomatis pulih, reload window agar avatar segar kembali
  setTimeout(() => {
    if (isContextLost) {
      console.warn('[WebGL] Context belum pulih otomatis, memuat ulang halaman avatar...');
      window.location.reload();
    }
  }, 2500);
}, false);

renderer.domElement.addEventListener('webglcontextrestored', () => {
  console.log('[WebGL] Context berhasil dipulihkan oleh driver GPU! Memuat ulang renderer...');
  isContextLost = false;
  window.location.reload();
}, false);

// Pencahayaan 3-titik adaptif (Siang / Golden Hour / Malam / Fajar)
setupAdaptiveLighting(scene);

let currentVrm = null;
let isSpeaking = false;

// -------------------------------------------------------------
// 2. SISTEM POSE, PROCEDURAL MOTION CONTROLLER, & EKSPRESI WAJAH
// -------------------------------------------------------------
let blinkTimer = 0;
let nextBlinkInterval = 3.2;
let saccadeTimer = 0;
let nextSaccade = 2.0;
let saccadeX = 0, saccadeY = 0;

// Hormati preferensi sistem: redam gerak non-esensial, bukan mematikan total.
const prefersReducedMotion =
  typeof window !== "undefined" && window.matchMedia
    ? window.matchMedia("(prefers-reduced-motion: reduce)").matches
    : false;
const MOTION_SCALE = prefersReducedMotion ? 0.25 : 1.0;
let curSaccadeX = 0, curSaccadeY = 0;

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
      currentBasePose[b].x = THREE.MathUtils.lerp(currentBasePose[b].x, target[b].x, 0.02);
      currentBasePose[b].y = THREE.MathUtils.lerp(currentBasePose[b].y, target[b].y, 0.02);
      currentBasePose[b].z = THREE.MathUtils.lerp(currentBasePose[b].z, target[b].z, 0.02);
    }
  }
}

// -------------------------------------------------------------
// SISTEM EKSPRESI WAJAH HALUS (SMOOTH LERP) & BEBAS CLIPPING
// -------------------------------------------------------------
// VRM 1.0 presets:
// - relaxed (Fcl_ALL_Fun): senyum ramah dengan MATA TERBUKA memandang pengguna
// - happy (Fcl_ALL_Joy): senyum tawa dengan MATA TERPEJAM melengkung (^_^)
const expressionWeights = {
  happy: 0.0,
  relaxed: 0.35, // default senyum ramah alami mata terbuka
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
  const exprAlpha = lerpAlpha(0.08, deltaTime);
  for (const p of presets) {
    const cur = expressionWeights[p] || 0.0;
    const tgt = targetExpressionWeights[p] || 0.0;
    const nextVal = THREE.MathUtils.lerp(cur, tgt, exprAlpha);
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
  // Redam intensitas kedipan proporsional jika mata sudah tertutup agar tidak terjadi benturan morph target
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
      // Variasi alami: 18% peluang kedip ganda cepat, sisanya jeda acak 2.8-6.3 detik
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
 * Controller Gerakan Prosedural Berbasis Konteks (Context-Aware Motion Engine).
 * Menyesuaikan gerakan dengan emosi dan teks yang sedang diucapkan Mooie.
 * Terikat langsung dengan durasi pemutaran audio (isSpeaking).
 */
/**
 * DirectBoneController - Mengelola manipulasi langsung koordinat rotasi tulang VRM 1.0.
 * Mendukung input dinamis via WebSocket atau script eksternal tanpa memerlukan tag teks.
 * Dilengkapi anatomical clamping dan temporal lerp decay.
 */
const motionController = new ProceduralMotionController();
const idleController = new IdleMotionController();
const directBoneController = new DirectBoneController();
const roamingController = new DesktopRoamingController();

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

// -------------------------------------------------------------
// 3. PEMUATAN MODEL 3D VRM & WARDROBE SWITCHER (2 AVATAR)
// -------------------------------------------------------------
const loader = new GLTFLoader();
loader.register((parser) => new VRMLoaderPlugin(parser));

const isTauriRuntime = typeof window !== 'undefined' && Boolean(window.__TAURI_INTERNALS__ || window.__TAURI__);
const AVATAR_PRESETS = {
  main: {
    key: 'main',
    name: 'Baju Utama (Kimono)',
    paths: isTauriRuntime
      ? ['http://mooieasset.localhost/Mooie_Avatar.vrm', './assets/Mooie_Avatar.vrm', '../Mooie_Avatar.vrm']
      : ['./assets/Mooie_Avatar.vrm', '../Mooie_Avatar.vrm']
  },
  hangout: {
    key: 'hangout',
    name: 'Baju Santai (Hangout)',
    paths: isTauriRuntime
      ? ['http://mooieasset.localhost/Mooie_Hangout_Avatar.vrm', './assets/Mooie_Hangout_Avatar.vrm', '../Mooie_Hangout_Avatar.vrm']
      : ['./assets/Mooie_Hangout_Avatar.vrm', '../Mooie_Hangout_Avatar.vrm']
  }
};
let currentAvatarKey = 'main';
let isSwitchingAvatar = false;

// Fisika rambut & rok. Model VRoid menulis gravityPower 0 untuk semua rantai,
// jadi rambut/rok hanya bergerak karena inersia dan terlihat kaku. Panel coat
// belakang (CoatSkirt) juga tanpa collider, sehingga bebas menembus paha.
function configureSpringBones(vrm) {
  try {
    const manager = vrm.springBoneManager;
    if (!manager || !manager.joints) return;
    const legGroups = (manager.colliderGroups || []).filter((group) =>
      (group.colliders || []).some((c) => /UpperLeg/.test((c.parent && c.parent.name) || ''))
    );
    for (const joint of manager.joints) {
      const name = (joint.bone && joint.bone.name) || '';
      const settings = joint.settings;
      if (!settings) continue;
      if (name.includes('Hair')) {
        settings.gravityPower = 0.15;
      } else if (name.includes('CoatSkirt')) {
        // dragForce asli 0 membuat panel berosilasi terus; collider paha dipinjam
        // dari rantai rok supaya panel ikut terdorong saat duduk/berjalan.
        settings.dragForce = 0.15;
        settings.gravityPower = 0.15;
        for (const group of legGroups) {
          if (!joint.colliderGroups.includes(group)) joint.colliderGroups.push(group);
        }
      } else if (name.includes('Skirt')) {
        settings.dragForce = 0.15;
        settings.gravityPower = 0.20;
      }
    }
  } catch (e) {
    console.warn('[SpringBone] Gagal menyetel fisika rambut/rok:', e);
  }
}

function loadAvatar(presetKey = 'main', isInitial = false) {
  const normalizedKey = (presetKey === 'hangout' || presetKey === 'santai' || presetKey === 'casual') ? 'hangout' : 'main';
  const target = AVATAR_PRESETS[normalizedKey];

  if (!isInitial && currentAvatarKey === normalizedKey && currentVrm) {
    showSpeechBubble(`Mooie sudah memakai ${target.name} kok~ 😊`, 3000);
    return;
  }

  if (isSwitchingAvatar) return;
  isSwitchingAvatar = true;

  const loadingText = document.getElementById('loading-text');
  if (loadingText) {
    loadingText.style.display = 'block';
    loadingText.innerText = isInitial ? "Memuat Mooie 3D..." : `Ganti ke ${target.name}...`;
  }

  // Jika avatar lama masih ada di scene, lepaskan terlebih dahulu
  if (currentVrm && currentVrm.scene) {
    try {
      scene.remove(currentVrm.scene);
      if (typeof currentVrm.dispose === 'function') {
        currentVrm.dispose();
      }
    } catch (e) {
      console.warn("Peringatan saat melepas avatar lama:", e);
    }
    currentVrm = null;
  }

  function tryLoadPath(pathIndex) {
    if (pathIndex >= target.paths.length) {
      console.error(`Gagal memuat avatar dari semua kandidat path untuk ${target.name}`);
      if (loadingText) loadingText.innerText = `Gagal memuat ${target.name}!`;
      isSwitchingAvatar = false;
      return;
    }

    const currentPath = target.paths[pathIndex];
    loader.load(
      currentPath,
      (gltf) => {
        const vrm = gltf.userData.vrm;
        scene.add(vrm.scene);
        currentVrm = vrm;
        currentAvatarKey = normalizedKey;
        configureSpringBones(vrm);
        applyPoseDirect(POSES[0]);
        measureSleepPlacement(vrm);

        if (loadingText) loadingText.style.display = 'none';

        if (isInitial) {
          showSpeechBubble("Halo! Mooie siap nemenin kamu di layar monitor ya~ 🌸", 3000);
        } else {
          showSpeechBubble(`Tadaa! Mooie sudah berganti ke ${target.name}~ ✨`, 3000);
        }
        console.log(`Model ${target.name} (${currentPath}) berhasil dimuat.`);
        isSwitchingAvatar = false;
      },
      undefined,
      (err) => {
        console.warn(`Gagal memuat ${currentPath}, mencoba alternatif berikutnya...`, err);
        tryLoadPath(pathIndex + 1);
      }
    );
  }

  tryLoadPath(0);
}

// Inisialisasi pemuatan avatar pertama kali
loadAvatar('main', true);

// -------------------------------------------------------------
// 4. BALON PERCAKAPAN (SPEECH BUBBLE) & BALON PIKIRAN (THOUGHT BUBBLE)
// -------------------------------------------------------------
let bubbleTimeout = null;
let thoughtTimeout = null;
// Timer `display:none` setelah fade-out. Dulu tidak disimpan, sehingga hide yang
// belum tuntas (mis. dari `stop` atau thought) menutup balon yang baru muncul
// ~200ms kemudian: audio jalan tapi teks tidak pernah terlihat.
let bubbleHideTimer = null;
let thoughtHideTimer = null;

function isSpeechBubbleVisible() {
  const bubble = document.getElementById('speech-bubble');
  return !!bubble && bubble.style.display !== 'none' && bubble.style.opacity !== '0';
}

function hideSpeechBubble() {
  const bubble = document.getElementById('speech-bubble');
  if (bubble) {
    bubble.style.opacity = '0';
    if (bubbleHideTimer) clearTimeout(bubbleHideTimer);
    bubbleHideTimer = setTimeout(() => {
      bubble.style.display = 'none';
      bubbleHideTimer = null;
    }, 200);
  }
}

function hideThoughtBubble() {
  const thought = document.getElementById('thought-bubble');
  if (thought) {
    thought.style.opacity = '0';
    if (thoughtHideTimer) clearTimeout(thoughtHideTimer);
    thoughtHideTimer = setTimeout(() => {
      thought.style.display = 'none';
      thoughtHideTimer = null;
    }, 200);
  }
}

function showSpeechBubble(text, duration = 3000) {
  hideThoughtBubble();
  const bubble = document.getElementById('speech-bubble');
  if (!bubble) return;
  if (bubbleHideTimer) {
    clearTimeout(bubbleHideTimer);
    bubbleHideTimer = null;
  }
  bubble.innerText = text;
  bubble.style.display = 'block';
  bubble.style.opacity = '1';

  if (bubbleTimeout) clearTimeout(bubbleTimeout);
  bubbleTimeout = setTimeout(() => {
    bubble.style.opacity = '0';
    if (bubbleHideTimer) clearTimeout(bubbleHideTimer);
    bubbleHideTimer = setTimeout(() => {
      bubble.style.display = 'none';
      bubbleHideTimer = null;
    }, 300);
  }, duration);
}

function showThoughtBubble(text, duration = 4500) {
  hideSpeechBubble();
  const thought = document.getElementById('thought-bubble');
  if (!thought) return;
  if (thoughtHideTimer) {
    clearTimeout(thoughtHideTimer);
    thoughtHideTimer = null;
  }
  const clean = String(text ?? '').replace(/^💭\s*/, '');
  thought.textContent = '';
  const badge = document.createElement('span');
  badge.style.fontStyle = 'normal';
  badge.style.marginRight = '4px';
  badge.textContent = '💭';
  const textNode = document.createElement('span');
  textNode.textContent = clean;
  thought.appendChild(badge);
  thought.appendChild(textNode);
  thought.style.display = 'block';
  thought.style.opacity = '1';

  if (thoughtTimeout) clearTimeout(thoughtTimeout);
  thoughtTimeout = setTimeout(() => {
    thought.style.opacity = '0';
    if (thoughtHideTimer) clearTimeout(thoughtHideTimer);
    thoughtHideTimer = setTimeout(() => {
      thought.style.display = 'none';
      thoughtHideTimer = null;
    }, 350);
  }, duration);
}

// -------------------------------------------------------------
// 5. ATUR UKURAN AVATAR & ZOOM VIA IPC PRELOAD API
// -------------------------------------------------------------
let currentScale = 1.0;

function applyScale(scale, explicitW = null, explicitH = null) {
  // Kamera tidur dikelola sendiri; zoom/preset tidak boleh menimpanya.
  if (sleepStage === 'onBed') return;

  // Rentang zoom diperluas: 0.40 s.d. 2.0
  currentScale = THREE.MathUtils.clamp(scale, 0.40, 2.0);

  // Sesuaikan kamera dengan kalibrasi presisi agar kepala & kaki tidak pernah terpotong:
  // - Pada scale <= 0.72: Mode Full-Body, kaki grounded di lantai (-0.06m) dan kepala lapang di bawah batas atas
  // - Pada scale > 0.72: Mode Portrait / Dada ke atas, puncak kepala selalu memiliki headroom 18-22cm (target top 1.80 - 1.84m)
  const tanHalf = Math.tan((camera.fov / 2) * (Math.PI / 180));
  const camZ = DEFAULT_CAM_Z / currentScale;
  const frustumH = 2 * camZ * tanHalf;

  let camY;
  if (currentScale <= 0.72) {
    const bottomTarget = -0.06;
    camY = bottomTarget + frustumH / 2;
  } else {
    const t = Math.min((currentScale - 0.72) / (1.35 - 0.72), 1);
    const targetTop = 1.84 - t * 0.04;
    camY = targetTop - frustumH / 2;
  }

  camera.position.z = camZ;
  camera.position.y = camY;
  camPosTarget.set(0, camY, camZ);
  camLookTarget.set(0, camY, 0);

  // Ubah ukuran jendela native Electron melalui API preload
  const newW = explicitW || Math.round(BASE_WIN_W * currentScale);
  const newH = explicitH || Math.round(BASE_WIN_H * currentScale);

  if (window.mascotAPI && window.mascotAPI.setSize) {
    window.mascotAPI.setSize(newW, newH);
  }
}

// ===== FITUR 8: TOOLBAR MELAYANG OTOMATIS SAAT HOVER MOUSE =====
const toolbar = document.getElementById('toolbar');
let hideToolbarTimer = null;
let lastToolbarRefresh = 0;

function showToolbar() {
  if (!toolbar) return;
  if (!toolbar.classList.contains('visible')) toolbar.classList.add('visible');
  // Throttle: mousemove bisa ratusan event/detik. Menyegarkan timer 1x/detik
  // sudah cukup, dan tidak membebani main thread bersama render 3D.
  const now = performance.now();
  if (now - lastToolbarRefresh < 1000) return;
  lastToolbarRefresh = now;
  if (hideToolbarTimer) clearTimeout(hideToolbarTimer);
  hideToolbarTimer = setTimeout(() => {
    toolbar.classList.remove('visible');
    hideToolbarTimer = null;
  }, 2800);
}

function hideToolbarImmediately() {
  if (toolbar) {
    if (hideToolbarTimer) clearTimeout(hideToolbarTimer);
    hideToolbarTimer = null;
    lastToolbarRefresh = 0;
    toolbar.classList.remove('visible');
  }
}

window.addEventListener('mousemove', showToolbar);
window.addEventListener('mouseenter', showToolbar);
document.body.addEventListener('mouseenter', showToolbar);
document.body.addEventListener('mouseleave', hideToolbarImmediately);

// ===== FITUR 10: DRAG & DROP NATIVE BEBAS DI MONITOR =====
const dragOverlay = document.getElementById('drag-overlay');
let isDragging = false;
let startScreenX = 0;
let startScreenY = 0;

dragOverlay?.addEventListener('mousedown', (e) => {
  if (e.button === 0) { // Klik kiri
    isDragging = true;
    startScreenX = e.screenX;
    startScreenY = e.screenY;
    targetExpressionWeights.surprised = 0.45;
  }
});

window.addEventListener('mousemove', (e) => {
  if (isDragging) {
    const dx = e.screenX - startScreenX;
    const dy = e.screenY - startScreenY;
    if (dx !== 0 || dy !== 0) {
      startScreenX = e.screenX;
      startScreenY = e.screenY;
      if (window.mascotAPI && window.mascotAPI.moveBy) {
        window.mascotAPI.moveBy(dx, dy);
      }
    }
  }
});

window.addEventListener('mouseup', () => {
  if (isDragging) {
    isDragging = false;
    targetExpressionWeights.surprised = 0.0;
  }
});

// Scroll wheel mouse di atas avatar untuk perbesar/perkecil bertahap
window.addEventListener('wheel', (e) => {
  e.preventDefault();
  const delta = e.deltaY < 0 ? 0.08 : -0.08;
  applyScale(currentScale + delta);
}, { passive: false });

// Tombol kontrol toolbar
document.getElementById('btn-zoom-in')?.addEventListener('click', (e) => {
  e.stopPropagation();
  applyScale(currentScale + 0.15);
});

document.getElementById('btn-zoom-out')?.addEventListener('click', (e) => {
  e.stopPropagation();
  applyScale(currentScale - 0.15);
});

document.getElementById('btn-size-s')?.addEventListener('click', (e) => {
  e.stopPropagation();
  applyScale(0.72, 220, 380); // Kecil Full-Body (220x380) - kepala aman & seluruh tubuh terlihat sampai telapak kaki
});

document.getElementById('btn-size-m')?.addEventListener('click', (e) => {
  e.stopPropagation();
  applyScale(1.00, 300, 500); // Sedang (300x500) - kepala aman, proporsional dada ke atas
});

document.getElementById('btn-size-l')?.addEventListener('click', (e) => {
  e.stopPropagation();
  applyScale(1.35, 400, 660); // Besar Portrait (400x660) - kepala aman, close-up ekspresif
});

// Ganti Baju Avatar (Utama / Santai)
document.getElementById('btn-switch-avatar')?.addEventListener('click', (e) => {
  e.stopPropagation();
  const nextKey = currentAvatarKey === 'main' ? 'hangout' : 'main';
  loadAvatar(nextKey, false);
});

// Mode Tembus Pandang (Click-Through)
document.getElementById('btn-toggle-clickthrough')?.addEventListener('click', (e) => {
  e.stopPropagation();
  if (window.mascotAPI && window.mascotAPI.toggleClickThrough) {
    window.mascotAPI.toggleClickThrough();
  }
});

// Listener perubahan mode tembus pandang dari Electron
if (window.mascotAPI && window.mascotAPI.onClickThroughChanged) {
  window.mascotAPI.onClickThroughChanged((data) => {
    const btn = document.getElementById('btn-toggle-clickthrough');
    if (data && data.enabled) {
      if (btn) btn.style.background = '#e91e63';
      showSpeechBubble("Mode tembus pandang AKTIF! (Klik mouse tembus avatar, tekan Ctrl+Alt+T untuk mematikan)", 4500);
    } else {
      if (btn) btn.style.background = 'transparent';
      showSpeechBubble("Mode normal aktif! (Mooie bisa diklik dan digeser lagi)", 3500);
    }
  });
}

// Toggle Jalan-jalan di Layar (Desktop Roaming)
const btnToggleRoaming = document.getElementById('btn-toggle-roaming');
function handleToggleRoaming() {
  const isEnabled = roamingController.toggle();
  if (btnToggleRoaming) {
    btnToggleRoaming.style.background = isEnabled ? '#4caf50' : 'transparent';
    btnToggleRoaming.style.color = isEnabled ? '#ffffff' : '#aaaaaa';
  }
  showSpeechBubble(isEnabled ? "Mooie mulai jalan-jalan santai di layar ya! 🚶🌸" : "Mooie diam di sini dulu ya~ ✨", 3500);
}

btnToggleRoaming?.addEventListener('click', (e) => {
  e.stopPropagation();
  handleToggleRoaming();
});

// Listener shortcut global Ctrl+Alt+W dari Electron
if (window.mascotAPI && window.mascotAPI.onToggleRoamingShortcut) {
  window.mascotAPI.onToggleRoamingShortcut(() => {
    handleToggleRoaming();
  });
}

if (btnToggleRoaming) {
  btnToggleRoaming.style.background = '#4caf50';
}

document.getElementById('btn-close')?.addEventListener('click', (e) => {
  e.stopPropagation();
  if (window.mascotAPI && window.mascotAPI.close) {
    window.mascotAPI.close();
  } else {
    window.close();
  }
});

// Handle resize sudut kanan-bawah
const resizeGrip = document.getElementById('resize-grip');
let isResizingGrip = false;
let startX = 0, startY = 0, startW = 0, startH = 0;

resizeGrip?.addEventListener('mousedown', (e) => {
  e.stopPropagation();
  if (e.button === 0) {
    isResizingGrip = true;
    startX = e.screenX;
    startY = e.screenY;
    startW = window.innerWidth;
    startH = window.innerHeight;
  }
});

window.addEventListener('mousemove', (e) => {
  if (isResizingGrip) {
    const dx = e.screenX - startX;
    const dy = e.screenY - startY;
    const newW = Math.max(180, startW + dx);
    const newH = Math.max(270, startH + dy);
    if (window.mascotAPI && window.mascotAPI.setSize) {
      window.mascotAPI.setSize(newW, newH);
    }
  }
});

window.addEventListener('mouseup', () => {
  isResizingGrip = false;
});

// -------------------------------------------------------------
// 5c. MODE TIDUR (JADWAL DARI GAME WATCHER) — KASUR LOW-POLY 3D
// -------------------------------------------------------------
let sleepMode = false;
let sleepStage = 'awake';      // 'awake' | 'walking' | 'onBed'
let sleepRestore = null;       // skala & ukuran jendela sebelum tidur
let sleepZzzTimer = 0;
// Mode telentang: badan direbahkan penuh, kepala di bantal, kaki menjulur ke depan.
// Geometri kasur jadi satu-satunya sumber angka; posisi badan diukur dari bounding
// box VRM (measureSleepPlacement), bukan ditebak. Menebak "tebal badan" sebelumnya
// membuat torso terbenam 7-10 cm di matras.
const sleepPlacement = { rootY: BED_TOP + 0.12, rootZ: BED_FOOT_Z - 0.10 };

const zzzLayer = document.createElement('div');
zzzLayer.id = 'zzz-layer';
document.body.appendChild(zzzLayer);

const sleepBed = createSleepBed(scene);
const measureSleepPlacement = (vrm) => measureSleepPlacementImpl(vrm, sleepPlacement);
const sleepPoseOffsets = (t) => computeSleepPoseOffsets(t, prefersReducedMotion);
const spawnZzz = () => spawnZzzImpl(currentVrm, camera, zzzLayer);

function enterSleepMode() {
  if (sleepMode) return;
  sleepMode = true;
  sleepStage = 'walking';
  sleepZzzTimer = 0;
  sleepRestore = { scale: currentScale, w: window.innerWidth, h: window.innerHeight };
  hideThoughtBubble();
  roamingController.startSleepWalk();
  console.log('[Tidur] Mooie berjalan ke kasur...');
}

async function enterBed() {
  if (sleepStage !== 'walking') return;
  sleepStage = 'onBed';
  sleepBed.visible = true;
  // Jendela melebar agar badan telentang masuk frame; posisi dijaga tetap di tengah.
  if (window.mascotAPI && window.mascotAPI.setSize) {
    try {
      const b = await window.mascotAPI.getBounds();
      window.mascotAPI.setPosition(
        Math.round(b.x - (SLEEP_WIN_W - b.width) / 2),
        Math.round(b.y - (SLEEP_WIN_H - b.height) / 2),
      );
    } catch (e) {}
    window.mascotAPI.setSize(SLEEP_WIN_W, SLEEP_WIN_H);
  }
  sleepZzzTimer = 4.0; // Zzz pertama ~1 detik setelah berbaring
  document.body.classList.add('sleeping');
  console.log('[Tidur] Mooie berbaring di kasur.');
}

function exitSleepMode() {
  if (!sleepMode) return;
  sleepMode = false;
  sleepStage = 'awake';
  sleepBed.visible = false;
  zzzLayer.innerHTML = '';
  roamingController.stopSleepWalk();
  document.body.classList.remove('sleeping');
  if (sleepRestore) {
    applyScale(sleepRestore.scale, sleepRestore.w, sleepRestore.h);
    sleepRestore = null;
  }
  console.log('[Tidur] Mooie bangun.');
}

function setSleepingState(asleep) {
  if (asleep) enterSleepMode();
  else exitSleepMode();
  // Kunci shortcut aksi di main process selama Mooie tidur.
  if (window.mascotAPI && window.mascotAPI.setSleeping) {
    window.mascotAPI.setSleeping(!!asleep);
  }
}

// -------------------------------------------------------------
// 5b. INDIKATOR PRIVASI MIKROFON
// -------------------------------------------------------------
const privacyDot = document.getElementById('privacy-dot');
const btnMic = document.getElementById('btn-mic');
let micMuted = false;

async function refreshVoiceStatus() {
  try {
    const res = await fetch('http://127.0.0.1:8001/api/voice_status', { cache: 'no-store' });
    if (!res.ok) throw new Error('status');
    const data = await res.json();
    micMuted = !!data.mic_muted;
    const sleepingNow = !!data.sleeping;
    if (sleepingNow !== sleepMode) setSleepingState(sleepingNow);
    if (btnMic) btnMic.textContent = micMuted ? '🔇' : '🎤';
    if (privacyDot) {
      privacyDot.classList.remove('offline');
      privacyDot.classList.toggle('muted', micMuted);
      privacyDot.classList.toggle('processing', !micMuted && !data.listening && !!data.processing);
      privacyDot.classList.toggle('listening', !micMuted && !!data.listening);
      privacyDot.classList.toggle('sleeping', sleepingNow);
      privacyDot.title = sleepingNow
        ? 'Mooie sedang tidur, mikrofon mati'
        : (micMuted
            ? 'Mikrofon mati'
            : (data.listening
                ? 'Mendengar...'
                : (data.processing
                    ? 'Mooie sedang berpikir, mic ditahan sebentar'
                    : 'Mikrofon aktif, menunggu suara')));
    }
  } catch (e) {
    if (privacyDot) {
      privacyDot.classList.remove('listening', 'muted', 'processing');
      privacyDot.classList.add('offline');
      privacyDot.title = 'Game Watcher tidak terjangkau, mikrofon tidak aktif';
    }
  }
}

btnMic?.addEventListener('click', async (e) => {
  e.stopPropagation();
  try {
    await fetch('http://127.0.0.1:8001/api/toggle_voice', { method: 'POST', cache: 'no-store' });
  } catch (e) {}
  refreshVoiceStatus();
});

refreshVoiceStatus();
setInterval(refreshVoiceStatus, 2000);

// -------------------------------------------------------------
// 6. KONEKSI WEBSOCKET & LIP-SYNC (PORT 8000 & 8765 FALLBACK)
// -------------------------------------------------------------
const statusDot = document.getElementById('status-dot');
let socket = null;
let currentAudio = null;
const WS_PORTS = [8000, 8765];
let currentPortIndex = 0;

function connectWebSocket() {
  const port = WS_PORTS[currentPortIndex];
  const wsUrl = `ws://localhost:${port}/ws`;

  try {
    socket = new WebSocket(wsUrl);

    socket.onopen = () => {
      if (statusDot) {
        statusDot.classList.remove('disconnected');
        statusDot.title = `Terhubung ke server Mooie (${wsUrl})`;
      }
      console.log(`Terhubung ke WebSocket: ${wsUrl}`);
      try {
        socket.send(JSON.stringify({ type: 'register', client: 'desktop_pet' }));
      } catch (e) {}
    };

    socket.onclose = () => {
      if (statusDot) {
        statusDot.classList.add('disconnected');
        statusDot.title = 'Terputus dari server Mooie. Mencoba ulang...';
      }
      // Ganti port bergantian jika gagal
      currentPortIndex = (currentPortIndex + 1) % WS_PORTS.length;
      setTimeout(connectWebSocket, 3000);
    };

    socket.onerror = () => {
      if (statusDot) statusDot.classList.add('disconnected');
    };

    socket.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        // Instant Barge-in: hentikan audio & animasi seketika
        if (data.type === 'stop') {
          stopSpeaking();
          return;
        }
        // Ganti Avatar Dinamis via WebSocket
        if (data.type === 'switch_avatar') {
          loadAvatar(data.avatar || 'main', false);
          return;
        }
        // Toggle Click-Through via WebSocket
        if (data.type === 'toggle_clickthrough' || data.type === 'click_through') {
          if (window.mascotAPI && window.mascotAPI.toggleClickThrough) {
            window.mascotAPI.toggleClickThrough();
          }
          return;
        }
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
        // Balon Pikiran Bawah Sadar / Sinyal Berpikir Instan (Thought Bubble 💭)
        if (data.type === 'thought') {
          // Saat tidur, balon pikiran tidak boleh muncul di atas Mooie.
          if (sleepMode) return;
          // Jangan timpa balon ucapan: selama jeda sintesis TTS antrean kosong
          // (isQueuePlaying=false) padahal Mooie masih di tengah jawaban.
          if (!isQueuePlaying && !isSpeaking && !isSpeechBubbleVisible()) {
            showThoughtBubble(data.text || "...", data.duration || 4500);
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

        // Penanganan Audio dengan Strict FIFO Audio Queue
        if (data.audio) {
          enqueueSpeechItem({
            audioSrc: "data:audio/mp3;base64," + data.audio,
            text: data.text || "",
            motion: data.motion || "talk",
            expression: data.expression || "relaxed"
          });
        } else if (data.text) {
          // Teks murni tanpa audio (fallback / interaksi teks)
          showSpeechBubble(data.text, 3500);
          if (data.motion) {
            motionController.setMotion(data.motion);
          }
          if (data.expression) {
            setExpression(data.expression);
          }
        }
      } catch (e) {
        console.warn("Gagal parse pesan WebSocket:", e);
      }
    };
  } catch (e) {
    if (statusDot) statusDot.classList.add('disconnected');
    currentPortIndex = (currentPortIndex + 1) % WS_PORTS.length;
    setTimeout(connectWebSocket, 3000);
  }
}

connectWebSocket();

let mouthWeight = 0.0;
let currentVocalEnergy = 0.0; // 0.0 s/d 1.0

// Web Audio API & Persistent Audio Element (Menghindari memory leak & mendukung visualizer frekuensi)
let persistentAudio = null;
let audioContext = null;
let audioAnalyser = null;
let audioDataArray = null;

// Strict FIFO Audio Queue untuk pemutaran kalimat gapless & tersinkronisasi
let audioQueue = [];
let isQueuePlaying = false;
let queueFinishedTimeout = null;

function notifySpeakingState(speaking) {
  if (socket && socket.readyState === WebSocket.OPEN) {
    try {
      socket.send(JSON.stringify({
        type: 'pet_status',
        is_speaking: speaking,
        queue_length: audioQueue.length
      }));
    } catch (e) {}
  }
}

function enqueueSpeechItem(item) {
  if (!item || !item.audioSrc) return;
  audioQueue.push(item);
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
    notifySpeakingState(false);
    motionController.stopMotion();
    queueFinishedTimeout = setTimeout(() => {
      if (!isQueuePlaying) {
        setExpression('relaxed');
        hideSpeechBubble();
      }
    }, 1500);
    return;
  }

  isQueuePlaying = true;
  notifySpeakingState(true);
  const currentItem = audioQueue.shift();

  // 1. Tampilkan teks balon percakapan khusus untuk kalimat yang sedang diucapkan
  if (currentItem.text) {
    showSpeechBubble(currentItem.text, 60000);
  }

  // 2. Terapkan ekspresi wajah
  if (currentItem.expression) {
    setExpression(currentItem.expression);
  }

  // 3. Putar audio dan sinkronkan gerakan bibir & pose
  playAudioChunkWithLipSync(currentItem.audioSrc, currentItem.motion || 'talk');
}

function initAudioSystem() {
  if (persistentAudio) return persistentAudio;
  persistentAudio = new Audio();
  persistentAudio.crossOrigin = "anonymous";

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

function stopSpeaking() {
  audioQueue = [];
  isQueuePlaying = false;
  if (queueFinishedTimeout) {
    clearTimeout(queueFinishedTimeout);
    queueFinishedTimeout = null;
  }
  if (persistentAudio) {
    try {
      persistentAudio.pause();
      persistentAudio.currentTime = 0;
    } catch (e) {}
  }
  isSpeaking = false;
  currentVocalEnergy = 0.0;
  notifySpeakingState(false);
  motionController.stopMotion();
  setExpression('relaxed');
  hideSpeechBubble();
  hideThoughtBubble();
}

function playAudioChunkWithLipSync(audioSrc, motionTag) {
  const audio = initAudioSystem();
  if (audioContext && audioContext.state === 'suspended') {
    audioContext.resume().catch(() => {});
  }

  try {
    audio.pause();
    audio.currentTime = 0;
  } catch (e) {}

  audio.src = audioSrc;
  currentAudio = audio;
  isSpeaking = true;
  motionController.setMotion(motionTag || 'talk');

  const playPromise = audio.play();
  if (playPromise !== undefined) {
    playPromise.catch((err) => {
      console.warn("Audio playback error / blocked:", err);
      // Fallback: Jika audio terkendala driver/sistem, lewati ke antrean berikutnya setelah 2 detik
      setTimeout(() => {
        if (isQueuePlaying && currentAudio === audio) {
          playNextInQueue();
        }
      }, 2000);
    });
  }

  audio.onended = () => {
    // Kalimat tuntas 100% -> Segera sambung ke kalimat berikutnya di antrean tanpa jeda & tanpa reset pose
    playNextInQueue();
  };
}

function playAudioWithLipSync(audioSrc, motionTag) {
  enqueueSpeechItem({ audioSrc: audioSrc, text: '', motion: motionTag || 'talk', expression: 'relaxed' });
}

// -------------------------------------------------------------
// 7. ANIMATION LOOP UTAMA (ADAPTIVE FPS CAP: 60 / 30 / 12 FPS)
// -------------------------------------------------------------
const FPS_ACTIVE = 60;
const FPS_IDLE = 30;
const FPS_SLEEP = 12;

// Normalisasi koefisien lerp 60 FPS agar kecepatan transisi konsisten di 60/30/12 FPS
function lerpAlpha(k60, dt) {
  return 1 - Math.pow(1 - k60, Math.min(dt, 0.1) * 60);
}

function getTargetFps() {
  if (sleepStage === 'onBed') {
    const settling = currentVrm && currentVrm.scene &&
      Math.abs(currentVrm.scene.rotation.x - SLEEP_ROOT_TILT) > 0.02;
    return settling ? FPS_ACTIVE : FPS_SLEEP;
  }
  const wakingUp = currentVrm && currentVrm.scene &&
    Math.abs(currentVrm.scene.rotation.x) > 0.02;
  const spinning = Math.abs(idleController.spinRotationY) > 0.001;
  const isActive = isSpeaking || isQueuePlaying || isDragging || isResizingGrip
    || roamingController.state === 'WALKING'
    || roamingController.state === 'TURNING'
    || sleepStage === 'walking'
    || wakingUp
    || spinning;
  return isActive ? FPS_ACTIVE : FPS_IDLE;
}

const clock = new THREE.Clock();
let lastRenderMs = 0;

function scheduleNextFrame() {
  const targetFps = getTargetFps();
  if (targetFps >= 60) {
    // 60 FPS langsung ikuti vsync requestAnimationFrame tanpa jitter setTimeout
    requestAnimationFrame(animate);
    return;
  }
  const targetInterval = 1000 / targetFps;
  const elapsed = performance.now() - lastRenderMs;
  const delay = Math.max(0, targetInterval - elapsed);
  if (delay <= 6) {
    requestAnimationFrame(animate);
  } else {
    // Biarkan thread renderer tidur saat jeda frame 30 FPS idle / 12 FPS tidur untuk menekan CPU & GPU
    setTimeout(() => requestAnimationFrame(animate), Math.max(0, delay - 4));
  }
}

function animate(now) {
  const frameNow = (typeof now === 'number') ? now : performance.now();
  const targetFps = getTargetFps();
  const minInterval = (1000 / targetFps) - 2.0;
  // Jaga pacing 60 FPS stabil di layar 120/144Hz tanpa memajukan clock.getDelta()
  if (lastRenderMs > 0 && (frameNow - lastRenderMs) < minInterval) {
    scheduleNextFrame();
    return;
  }
  lastRenderMs = frameNow;

  // Jangan render jika WebGL context sedang lost akibat GPU spike
  if (isContextLost) {
    scheduleNextFrame();
    return;
  }

  const rawDelta = clock.getDelta();
  const deltaTime = Math.min(rawDelta, 0.1);
  const time = clock.getElapsedTime();

  if (currentVrm) {
    updatePoseTimer(deltaTime);

    // Pernapasan alami saat terjaga (saat tidur digantikan napas dalam pelan di sleepPoseOffsets)
    const breathWave = Math.sin(time * 1.6) * 0.7 + Math.sin(time * 0.7) * 0.3;
    const breathScale = (sleepStage === 'onBed') ? 0.0 : (prefersReducedMotion ? 0.4 : 1.0);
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
        currentVocalEnergy = THREE.MathUtils.lerp(currentVocalEnergy, rawEnergy, lerpAlpha(0.35, deltaTime));
      } catch (e) {
        currentVocalEnergy = THREE.MathUtils.lerp(currentVocalEnergy, 0.25, lerpAlpha(0.1, deltaTime));
      }
    } else if (!isSpeaking) {
      currentVocalEnergy = THREE.MathUtils.lerp(currentVocalEnergy, 0.0, lerpAlpha(0.15, deltaTime));
    }

    // Update Roaming & Orientasi Tubuh 3D (Desktop Roaming Opsi 2)
    // Reduced motion memperlakukan "sedang di jalan" seperti bicara: berhenti, tidak berjalan-jalan.
    const roamingStatus = roamingController.update(deltaTime, time, isSpeaking || prefersReducedMotion || sleepStage === 'onBed', isDragging, isResizingGrip);
    if (sleepStage === 'walking' && roamingController.sleepArrived) {
      enterBed();
    }
    const smooth06 = lerpAlpha(0.06, deltaTime);
    if (currentVrm && currentVrm.scene) {
      const onBed = sleepStage === 'onBed';
      // Saat berbaring, hadap badan diluruskan ke sumbu kasur supaya hitungan
      // penempatan (rootY/rootZ) dari bounding box tetap valid.
      if (onBed) {
        currentVrm.scene.rotation.y = THREE.MathUtils.lerp(currentVrm.scene.rotation.y, 0, smooth06);
      } else {
        currentVrm.scene.rotation.y = roamingStatus.rotationY + idleController.spinRotationY;
      }
      // Mode tidur: berbaring telentang di kasur (lerp halus saat mulai bangun).
      currentVrm.scene.position.y = THREE.MathUtils.lerp(currentVrm.scene.position.y, onBed ? sleepPlacement.rootY : 0, smooth06);
      currentVrm.scene.position.z = THREE.MathUtils.lerp(currentVrm.scene.position.z, onBed ? sleepPlacement.rootZ : 0, smooth06);
      currentVrm.scene.rotation.x = THREE.MathUtils.lerp(currentVrm.scene.rotation.x, onBed ? SLEEP_ROOT_TILT : 0, smooth06);
    }

    // Kamera: lerp ke posisi tidur (menunduk ke kasur) lalu kembali normal saat bangun.
    camera.position.lerp(sleepStage === 'onBed' ? SLEEP_CAM_POS : camPosTarget, smooth06);
    camLookCurrent.lerp(sleepStage === 'onBed' ? SLEEP_CAM_LOOK : camLookTarget, smooth06);
    camera.lookAt(camLookCurrent);

    // Gerakan prosedural kontekstual (saat berbicara) + siklus idle dinamis (saat diam/jalan/drag) + direct bone manual
    const onBedPose = sleepStage === 'onBed';
    const motionOffsets = onBedPose ? {} : motionController.update(deltaTime, time, isSpeaking, currentVocalEnergy);
    const idleOffsets = onBedPose ? {} : idleController.update(deltaTime, time, isSpeaking, isDragging, roamingStatus.isWalking);
    const directOffsets = directBoneController.update(deltaTime);
    const motionAndIdle = scaleOffsets(combineOffsets(motionOffsets, idleOffsets), MOTION_SCALE);
    const combinedOffsets = combineOffsets(motionAndIdle, directOffsets);
    const finalOffsets = onBedPose ? combineOffsets(combinedOffsets, sleepPoseOffsets(time)) : combinedOffsets;
    applyPoseWithOffsets(currentBasePose, finalOffsets, breathingOffset);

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
      mouthWeight = THREE.MathUtils.lerp(mouthWeight, targetMouth, lerpAlpha(0.35, deltaTime));
      try {
        currentVrm.expressionManager.setValue('aa', mouthWeight);
      } catch (e) {}
    } else if (mouthWeight > 0.01 && currentVrm.expressionManager) {
      mouthWeight = THREE.MathUtils.lerp(mouthWeight, 0, lerpAlpha(0.25, deltaTime));
      try {
        currentVrm.expressionManager.setValue('aa', mouthWeight);
      } catch (e) {}
    }

    // Kedipan mata alami dengan peredam benturan morph target
    updateBlink(deltaTime);
    if (sleepStage === 'onBed') {
      // Mata terpejam tenang, senyum tidur halus, embusan napas lembut, bintang kasur mengambang, lalu Zzz tiap ~4.5 detik.
      const exhalePhase = Math.max(0, -Math.sin(time * 0.72));
      const sleepSmile = 0.28 + 0.10 * (0.5 + 0.5 * Math.sin(time * 0.36));
      try {
        currentVrm.expressionManager.setValue('blink', 1);
        currentVrm.expressionManager.setValue('relaxed', sleepSmile);
        currentVrm.expressionManager.setValue('aa', prefersReducedMotion ? 0 : exhalePhase * 0.032);
      } catch (e) {}
      updateSleepStar(sleepBed, time, prefersReducedMotion);
      sleepZzzTimer += Math.min(rawDelta, 0.25);
      if (sleepZzzTimer >= 4.5) {
        sleepZzzTimer = 0;
        spawnZzz();
      }
    }
    try {
      // Batasi step fisika SpringBone maksimal 50ms agar rambut/rok stabil di 12-60 FPS
      currentVrm.update(Math.min(deltaTime, 0.05));
    } catch (e) {}
  }

  try {
    renderer.render(scene, camera);
  } catch (err) {
    console.warn('[Render Warning] Frame dilewati saat GPU sedang reset/sibuk:', err);
  }

  scheduleNextFrame();
}

animate();

// Penyesuaian saat ukuran jendela diubah
window.addEventListener('resize', () => {
  camera.aspect = window.innerWidth / window.innerHeight;
  camera.updateProjectionMatrix();
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, MAX_PIXEL_RATIO));
  renderer.setSize(window.innerWidth, window.innerHeight);
});
