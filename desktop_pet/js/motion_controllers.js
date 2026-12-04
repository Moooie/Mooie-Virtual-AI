/**
 * Kontroler Kinematika & Animasi Prosedural Three-VRM 1.0 (Desktop Pet).
 *
 * Berisi:
 * - damp, POSES, ALL_SUPPORTED_BONES, konstanta limit tulang & applyBoneLimits
 * - DirectBoneController (set_pose / reset_pose WebSocket)
 * - ProceduralMotionController (19 tag emosi & gestur bicara organik)
 * - IdleMotionController (siklus idle 3-fase, walk_cycle, dragged_dangle, spin_joy)
 * - DesktopRoamingController (roaming lintas monitor anti-moonwalk)
 * - combineOffsets & scaleOffsets
 */

import * as THREE from 'three';

export const damp = (current, target, rate, dt) =>
  current + (target - current) * (1 - Math.exp(-rate * Math.max(0, dt)));

const POSES = [
  { leftUpperArm: { x: 0, y: 0, z: -1.35 }, rightUpperArm: { x: 0, y: 0, z: 1.35 }, leftLowerArm: { x: 0, y: 0, z: 0 }, rightLowerArm: { x: 0, y: 0, z: 0 }, head: { x: 0, y: 0, z: 0 }, neck: { x: 0, y: 0, z: 0 }, spine: { x: 0, y: 0, z: 0 }, chest: { x: 0, y: 0, z: 0 } },
  { leftUpperArm: { x: 0.05, y: 0, z: -1.3 }, rightUpperArm: { x: 0.05, y: 0, z: 1.3 }, leftLowerArm: { x: 0, y: -0.10, z: 0 }, rightLowerArm: { x: 0, y: 0.10, z: 0 }, head: { x: 0.04, y: 0.12, z: 0.02 }, neck: { x: 0.02, y: 0.06, z: 0 }, spine: { x: 0, y: 0.02, z: 0 }, chest: { x: 0, y: 0.02, z: 0 } },
  { leftUpperArm: { x: 0.12, y: -0.08, z: -1.25 }, rightUpperArm: { x: 0.12, y: 0.08, z: 1.25 }, leftLowerArm: { x: 0, y: -0.16, z: 0 }, rightLowerArm: { x: 0, y: 0.16, z: 0 }, head: { x: 0.02, y: -0.08, z: -0.01 }, neck: { x: 0, y: -0.04, z: 0 }, spine: { x: 0, y: -0.01, z: 0 }, chest: { x: 0, y: 0.01, z: 0 } }
];

const ALL_SUPPORTED_BONES = [
  'hips', 'spine', 'chest', 'upperChest', 'neck', 'head', 'jaw',
  'leftShoulder', 'rightShoulder',
  'leftUpperArm', 'rightUpperArm', 'leftLowerArm', 'rightLowerArm',
  'leftHand', 'rightHand',
  // Tulang Kaki & Telapak Kaki (Walk Cycle & Resting Poses)
  'leftUpperLeg', 'rightUpperLeg',
  'leftLowerLeg', 'rightLowerLeg',
  'leftFoot', 'rightFoot',
  'leftToes', 'rightToes',
  // Jari Tangan Kanan
  'rightIndexProximal', 'rightIndexIntermediate', 'rightIndexDistal',
  'rightMiddleProximal', 'rightMiddleIntermediate', 'rightMiddleDistal',
  'rightRingProximal', 'rightRingIntermediate', 'rightRingDistal',
  'rightLittleProximal', 'rightLittleIntermediate', 'rightLittleDistal',
  'rightThumbMetacarpal', 'rightThumbProximal', 'rightThumbDistal',
  // Jari Tangan Kiri
  'leftIndexProximal', 'leftIndexIntermediate', 'leftIndexDistal',
  'leftMiddleProximal', 'leftMiddleIntermediate', 'leftMiddleDistal',
  'leftRingProximal', 'leftRingIntermediate', 'leftRingDistal',
  'leftLittleProximal', 'leftLittleIntermediate', 'leftLittleDistal',
  'leftThumbMetacarpal', 'leftThumbProximal', 'leftThumbDistal',
];

const ALLOWED_BONE_SET = new Set(ALL_SUPPORTED_BONES);

class DirectBoneController {
  constructor() {
    this.targets = Object.create(null);    // { [boneName]: { x: 0, y: 0, z: 0, weight: 1.0, duration: 3.0, elapsed: 0.0 } }
    this.current = Object.create(null);    // { [boneName]: { x: 0, y: 0, z: 0 } }
    this.activeBones = new Set();
  }

  setBones(boneMap, duration = 3.0, weight = 1.0) {
    if (!boneMap || typeof boneMap !== 'object') return;
    const dur = Math.max(0.4, Math.min(120.0, Number(duration) || 3.0));
    const wt = Math.max(0.0, Math.min(1.0, Number(weight) || 1.0));

    for (const [boneName, rot] of Object.entries(boneMap)) {
      if (!ALLOWED_BONE_SET.has(boneName)) continue;
      if (!rot || typeof rot !== 'object') continue;
      const x = Number(rot.x) || 0;
      const y = Number(rot.y) || 0;
      const z = Number(rot.z) || 0;

      if (!this.current[boneName]) {
        this.current[boneName] = { x: 0, y: 0, z: 0 };
      }

      this.targets[boneName] = {
        x: x,
        y: y,
        z: z,
        weight: wt,
        duration: dur,
        elapsed: 0.0,
      };
      this.activeBones.add(boneName);
    }
  }

  clear() {
    for (const boneName of this.activeBones) {
      if (this.targets[boneName]) {
        this.targets[boneName].weight = 0.0;
      }
    }
  }

  update(deltaTime) {
    const offsets = {};
    if (this.activeBones.size === 0) return offsets;

    const toRemove = [];
    for (const boneName of this.activeBones) {
      if (!ALLOWED_BONE_SET.has(boneName)) {
        toRemove.push(boneName);
        continue;
      }
      const tgt = this.targets[boneName];
      const cur = this.current[boneName];
      if (!tgt || !cur) {
        toRemove.push(boneName);
        continue;
      }

      tgt.elapsed += deltaTime;
      let activeWeight = tgt.weight;
      const remaining = tgt.duration - tgt.elapsed;

      if (remaining < 1.0 && remaining > 0) {
        activeWeight = tgt.weight * (remaining / 1.0);
      } else if (remaining <= 0) {
        activeWeight = 0.0;
      }

      const targetX = tgt.x * activeWeight;
      const targetY = tgt.y * activeWeight;
      const targetZ = tgt.z * activeWeight;

      cur.x = THREE.MathUtils.lerp(cur.x, targetX, 0.08);
      cur.y = THREE.MathUtils.lerp(cur.y, targetY, 0.08);
      cur.z = THREE.MathUtils.lerp(cur.z, targetZ, 0.08);

      offsets[boneName] = { x: cur.x, y: cur.y, z: cur.z };

      if (remaining <= 0 && Math.abs(cur.x) < 0.001 && Math.abs(cur.y) < 0.001 && Math.abs(cur.z) < 0.001) {
        toRemove.push(boneName);
      }
    }

    for (const b of toRemove) {
      this.activeBones.delete(b);
      delete this.targets[b];
      delete this.current[b];
    }

    applyBoneLimits(offsets);
    return offsets;
  }
}

/**
 * ProceduralMotionController - Pengontrol Gerak Prosedural Ekspresif & Anti-Looping.
 *
 * Menerapkan Arsitektur Berlapis (Layered Architecture):
 * 1. Transient Gesture Envelope (0 - 4.4s):
 *    Pose emosi awal (misal explain, wave, yay, thinking) aktif tajam di pembuka kalimat,
 *    lalu meluruh halus (decay) agar avatar tidak kaku/beku pada satu pose.
 * 2. Organic Multi-Phase Conversational Layer (4 - 120s+):
 *    Lapisan gerak bicara organik tanpa perulangan kaku, memanfaatkan Harmonic Multi-Frequency Noise
 *    dan 5 fase micro-body language yang berganti setiap 7 detik secara mulus.
 * 3. Audio-Driven Dynamics:
 *    Aksen anggukan kepala dan gerakan pergelangan tangan diperkuat oleh energi desibel vokal asli.
 */
class ProceduralMotionController {
  constructor() {
    this.currentMotion = 'talk';
    this.weight = 0.0;
    this.targetWeight = 0.0;
    this.speakingTime = 0.0;
    this.gestureTime = 0.0;
    this.isTransient = false;
  }

  setMotion(motionTag) {
    const valid = [
      'wave', 'playful', 'manja', 'pout', 'shy', 'excited', 'thinking',
      'explain', 'surprised', 'greeting', 'yay', 'determined',
      'embarrassed', 'awkward', 'hold_hands', 'sad', 'angry', 'hide_face', 'talk'
    ];
    const norm = (motionTag || 'talk').toLowerCase().trim();
    this.currentMotion = valid.includes(norm) ? norm : 'talk';
    this.targetWeight = 1.0;
    this.speakingTime = 0.0;
    this.gestureTime = 0.0;
    // Jika bukan 'talk', jadikan gestur transien (aktif tajam di pembuka, lalu luruh halus)
    this.isTransient = (this.currentMotion !== 'talk');
  }

  stopMotion() {
    this.targetWeight = 0.0;
    this.isTransient = false;
  }

  createEmptyOffsets() {
    return {
      head: { x: 0, y: 0, z: 0 },
      neck: { x: 0, y: 0, z: 0 },
      spine: { x: 0, y: 0, z: 0 },
      chest: { x: 0, y: 0, z: 0 },
      upperChest: { x: 0, y: 0, z: 0 },
      hips: { x: 0, y: 0, z: 0 },
      leftShoulder: { x: 0, y: 0, z: 0 },
      rightShoulder: { x: 0, y: 0, z: 0 },
      leftUpperArm: { x: 0, y: 0, z: 0 },
      rightUpperArm: { x: 0, y: 0, z: 0 },
      leftLowerArm: { x: 0, y: 0, z: 0 },
      rightLowerArm: { x: 0, y: 0, z: 0 },
      rightHand: { x: 0, y: 0, z: 0 },
      leftHand: { x: 0, y: 0, z: 0 },
      // Tulang Kaki & Telapak Kaki (misal gestur angry stomp)
      leftUpperLeg: { x: 0, y: 0, z: 0 },
      rightUpperLeg: { x: 0, y: 0, z: 0 },
      leftLowerLeg: { x: 0, y: 0, z: 0 },
      rightLowerLeg: { x: 0, y: 0, z: 0 },
      leftFoot: { x: 0, y: 0, z: 0 },
      rightFoot: { x: 0, y: 0, z: 0 },
      // Jari Tangan Kanan
      rightIndexProximal: { x: 0, y: 0, z: 0 },
      rightIndexIntermediate: { x: 0, y: 0, z: 0 },
      rightIndexDistal: { x: 0, y: 0, z: 0 },
      rightMiddleProximal: { x: 0, y: 0, z: 0 },
      rightMiddleIntermediate: { x: 0, y: 0, z: 0 },
      rightMiddleDistal: { x: 0, y: 0, z: 0 },
      rightRingProximal: { x: 0, y: 0, z: 0 },
      rightRingIntermediate: { x: 0, y: 0, z: 0 },
      rightRingDistal: { x: 0, y: 0, z: 0 },
      rightLittleProximal: { x: 0, y: 0, z: 0 },
      rightLittleIntermediate: { x: 0, y: 0, z: 0 },
      rightLittleDistal: { x: 0, y: 0, z: 0 },
      rightThumbMetacarpal: { x: 0, y: 0, z: 0 },
      rightThumbProximal: { x: 0, y: 0, z: 0 },
      rightThumbDistal: { x: 0, y: 0, z: 0 },
      // Jari Tangan Kiri
      leftIndexProximal: { x: 0, y: 0, z: 0 },
      leftIndexIntermediate: { x: 0, y: 0, z: 0 },
      leftIndexDistal: { x: 0, y: 0, z: 0 },
      leftMiddleProximal: { x: 0, y: 0, z: 0 },
      leftMiddleIntermediate: { x: 0, y: 0, z: 0 },
      leftMiddleDistal: { x: 0, y: 0, z: 0 },
      leftRingProximal: { x: 0, y: 0, z: 0 },
      leftRingIntermediate: { x: 0, y: 0, z: 0 },
      leftRingDistal: { x: 0, y: 0, z: 0 },
      leftLittleProximal: { x: 0, y: 0, z: 0 },
      leftLittleIntermediate: { x: 0, y: 0, z: 0 },
      leftLittleDistal: { x: 0, y: 0, z: 0 },
      leftThumbMetacarpal: { x: 0, y: 0, z: 0 },
      leftThumbProximal: { x: 0, y: 0, z: 0 },
      leftThumbDistal: { x: 0, y: 0, z: 0 },
    };
  }

  /**
   * Menghitung kurva selubung gestur transien (Attack -> Hold -> Decay -> Settled).
   */
  calculateGestureEnvelope(tg = this.gestureTime) {
    if (!this.isTransient) return 0.0;
    if (tg < 0.35) {
      // Attack: 0 - 0.35 detik
      return Math.min(1.0, tg / 0.35);
    } else if (tg < 2.8) {
      // Hold: 0.35 - 2.8 detik (Gestur aktif penuh di pembuka kalimat)
      return 1.0;
    } else if (tg < 4.4) {
      // Decay: 2.8 - 4.4 detik (Tangan meluruh halus kembali ke posisi santai)
      const decayProgress = (tg - 2.8) / 1.6;
      return 0.5 * (1.0 + Math.cos(Math.PI * decayProgress));
    } else {
      // Settled: > 4.4 detik (Beralih penuh ke siklus bicara organik)
      return 0.0;
    }
  }

  update(deltaTime, time, speaking, vocalEnergy = 0.0) {
    if (speaking) {
      this.targetWeight = 1.0;
      this.speakingTime += deltaTime;
      this.gestureTime += deltaTime;
    } else {
      this.targetWeight = 0.0;
      this.gestureTime = 0.0;
    }

    // Interpolasi halus transisi masuk dan transisi keluar kembali ke santai
    this.weight = damp(this.weight, this.targetWeight, speaking ? 5.7 : 2.5, deltaTime);

    if (this.weight < 0.001) return this.createEmptyOffsets();

    const w = this.weight;
    const t = time;

    // ---------------------------------------------------------
    // 1. HITUNG ENVELOPE GESTUR TRANSIEN (Attack -> Hold -> Decay)
    // ---------------------------------------------------------
    const transientEnvelope = this.calculateGestureEnvelope();

    const transientWeight = w * transientEnvelope;
    const conversationalWeight = w * (1.0 - transientEnvelope);

    const finalOffsets = this.createEmptyOffsets();

    // ---------------------------------------------------------
    // 2. LAYER 1: GESTUR TRANSIEN AWAL
    // ---------------------------------------------------------
    if (transientWeight > 0.001) {
      const trOffsets = this.getTransientMotionOffsets(this.currentMotion, t, transientWeight);
      for (const b in trOffsets) {
        if (finalOffsets[b]) {
          finalOffsets[b].x += trOffsets[b].x;
          finalOffsets[b].y += trOffsets[b].y;
          finalOffsets[b].z += trOffsets[b].z;
        }
      }
    }

    // ---------------------------------------------------------
    // 3. LAYER 2: ORGANIC CONVERSATIONAL LAYER (Anti-Looping)
    // ---------------------------------------------------------
    if (conversationalWeight > 0.001) {
      const convOffsets = this.getConversationalOffsets(t, this.speakingTime, conversationalWeight, vocalEnergy);
      for (const b in convOffsets) {
        if (finalOffsets[b]) {
          finalOffsets[b].x += convOffsets[b].x;
          finalOffsets[b].y += convOffsets[b].y;
          finalOffsets[b].z += convOffsets[b].z;
        }
      }
    }

    applyBoneLimits(finalOffsets);
    return finalOffsets;
  }

  /**
   * Menghasilkan gerakan percakapan organik multi-fase dan multi-frekuensi non-periodik
   * sehingga percakapan panjang (hingga 120 detik) tidak pernah mengulang loop kaku.
   */
  getConversationalOffsets(t, speakingTime, w, vocalEnergy = 0.0) {
    const offsets = this.createEmptyOffsets();

    // Harmonic Multi-Frequency Noise (Non-Periodic Math)
    const nodWave = Math.sin(t * 1.37) * 0.030 + Math.cos(t * 0.73) * 0.015 + Math.sin(t * 3.14) * 0.010;
    const yawWave = Math.sin(t * 0.89) * 0.035 + Math.cos(t * 0.43) * 0.016;
    const rollWave = Math.sin(t * 1.12) * 0.022 + Math.cos(t * 0.58) * 0.010;
    const spineWave = Math.sin(t * 0.65) * 0.022;
    const chestWave = Math.sin(t * 1.45) * 0.016 + Math.cos(t * 0.82) * 0.008;

    // Dorongan aksen dari desibel vokal audio asli (Fish Audio Voice Sync)
    const energyBoost = THREE.MathUtils.clamp(vocalEnergy * 1.3, 0.0, 0.5);

    offsets.head.x = w * (nodWave * (1.0 + energyBoost));
    offsets.head.y = w * yawWave;
    offsets.head.z = w * rollWave;
    offsets.neck.x = w * (nodWave * 0.35);
    offsets.neck.z = w * (rollWave * 0.35);
    offsets.spine.y = w * spineWave;
    offsets.chest.x = w * (chestWave + energyBoost * 0.01);

    // Multi-Phase Shifting: Berganti bahasa tubuh santai setiap 7 detik
    const cycleDuration = 7.0;
    const cyclePos = speakingTime / cycleDuration;
    const currentPhase = Math.floor(cyclePos) % 5;
    const phaseProgress = cyclePos - Math.floor(cyclePos);
    const blendFactor = phaseProgress > 0.75 ? 0.5 * (1.0 - Math.cos(Math.PI * (phaseProgress - 0.75) / 0.25)) : 0.0;
    const nextPhase = (currentPhase + 1) % 5;

    const phaseOffsetsCurrent = this.getPhaseOffsets(currentPhase, t, w, energyBoost);
    const phaseOffsetsNext = this.getPhaseOffsets(nextPhase, t, w, energyBoost);

    for (const b in offsets) {
      if (phaseOffsetsCurrent[b]) {
        const curO = phaseOffsetsCurrent[b];
        const nxtO = phaseOffsetsNext[b] || curO;
        offsets[b].x += THREE.MathUtils.lerp(curO.x, nxtO.x, blendFactor);
        offsets[b].y += THREE.MathUtils.lerp(curO.y, nxtO.y, blendFactor);
        offsets[b].z += THREE.MathUtils.lerp(curO.z, nxtO.z, blendFactor);
      }
    }

    return offsets;
  }

  /**
   * Menghasilkan 5 variasi bahasa tubuh santai saat percakapan panjang:
   * Menggunakan matematika sendi Three-VRM 1.0 (fleksi siku sumbu Y, tangan ke depan).
   * Phase 0: Bicara santai seimbang
   * Phase 1: Gestur tangan kanan terbuka + torso condong santai ke kiri
   * Phase 2: Sikap menyimak & empati lembut dengan tangan merapat
   * Phase 3: Gestur tangan kiri terbuka + torso condong santai ke kanan
   * Phase 4: Sikap terbuka percaya diri dengan dada tegak rileks
   */
  getPhaseOffsets(phase, t, w, energyBoost) {
    const o = this.createEmptyOffsets();
    const pulse = Math.sin(t * 2.2);

    switch (phase) {
      case 0: {
        // Phase 0: Bicara santai seimbang di kedua tangan
        o.rightUpperArm.z = w * (-0.08 - pulse * 0.02);
        o.leftUpperArm.z = w * (0.08 + pulse * 0.02);
        o.rightUpperArm.x = w * -0.12;
        o.leftUpperArm.x = w * -0.12;
        o.rightLowerArm.y = w * (0.35 + Math.abs(pulse) * 0.08 + energyBoost * 0.08);
        o.leftLowerArm.y = w * (-0.35 - Math.abs(pulse) * 0.08 - energyBoost * 0.08);
        break;
      }
      case 1: {
        // Phase 1: Tangan kanan sedikit aktif memberi gestur obrolan santai, tumpuan ke kiri
        o.spine.y = w * -0.025;
        o.rightUpperArm.z = w * (-0.22 - pulse * 0.04);
        o.rightUpperArm.x = w * -0.20;
        o.rightLowerArm.y = w * (0.65 + Math.abs(pulse) * 0.10 + energyBoost * 0.08);
        o.rightHand.z = w * (pulse * 0.12);
        o.leftUpperArm.z = w * 0.05;
        o.leftLowerArm.y = w * -0.22;
        break;
      }
      case 2: {
        // Phase 2: Kedua tangan santai merapat di depan pinggang, anggukan lebih aktif
        o.head.x = w * 0.03;
        o.head.z = w * 0.03;
        o.rightUpperArm.x = w * -0.18;
        o.leftUpperArm.x = w * -0.18;
        o.rightUpperArm.z = w * -0.14;
        o.leftUpperArm.z = w * 0.14;
        o.rightLowerArm.y = w * (0.50 + pulse * 0.04);
        o.leftLowerArm.y = w * (-0.50 - pulse * 0.04);
        break;
      }
      case 3: {
        // Phase 3: Tangan kiri bergantian memberi aksen santai, tumpuan ke kanan
        o.spine.y = w * 0.025;
        o.leftUpperArm.z = w * (0.22 + pulse * 0.04);
        o.leftUpperArm.x = w * -0.20;
        o.leftLowerArm.y = w * (-0.65 - Math.abs(pulse) * 0.10 - energyBoost * 0.08);
        o.leftHand.z = w * (-pulse * 0.12);
        o.rightUpperArm.z = w * -0.05;
        o.rightLowerArm.y = w * 0.22;
        break;
      }
      case 4:
      default: {
        // Phase 4: Dada tegak rileks, kedua tangan terbuka santai
        o.chest.x = w * -0.025;
        o.rightUpperArm.x = w * -0.15;
        o.leftUpperArm.x = w * -0.15;
        o.rightUpperArm.z = w * (-0.16 - pulse * 0.02);
        o.leftUpperArm.z = w * (0.16 + pulse * 0.02);
        o.rightLowerArm.y = w * (0.42 + pulse * 0.05);
        o.leftLowerArm.y = w * (-0.42 - pulse * 0.05);
        break;
      }
    }
    return o;
  }

  /**
   * Menghasilkan offset gestur emosional spesifik (dipanggil saat pembuka kalimat)
   * Menggunakan matematika sudut sendi Three-VRM 1.0 yang presisi dan anatomis.
   */
  getTransientMotionOffsets(motionName, t, w) {
    const offsets = this.createEmptyOffsets();

    switch (motionName) {
      case 'greeting': {
        // [motion: greeting] Tangan kanan melambai ramah di samping kepala menyambut user
        const wave = Math.sin(t * 6.5);
        // Lengan atas kanan diangkat ke samping-atas rileks
        offsets.rightUpperArm.z = w * (-1.50 + wave * 0.04); // Total Z = 1.35 - 1.50 = -0.15 rad (bahu rileks ke samping)
        offsets.rightUpperArm.x = w * -0.20; // Lengan sedikit maju ke depan
        offsets.rightUpperArm.y = w * 0.05;

        // Siku kanan ditekuk tajam ke atas & depan (menempatkan telapak tepat di samping pelipis/kepala)
        offsets.rightLowerArm.z = w * (-1.25 + wave * 0.08); // Tekuk siku ke atas samping kepala
        offsets.rightLowerArm.y = w * 1.15; // Bawa lengan bawah sedikit ke depan agar tidak menembus rambut/kepala

        // Telapak tangan menghadap ke depan (ke arah kamera/user) dan melambai ceria kiri-kanan
        offsets.rightHand.z = w * (wave * 0.25);
        offsets.rightHand.y = w * (wave * 0.20);
        offsets.rightHand.x = w * 0.10;
        offsets.rightThumbProximal.x = w * 0.15;

        // Lengan kiri santai rileks di samping paha
        offsets.leftUpperArm.z = w * -0.05;
        offsets.leftLowerArm.y = w * -0.10;

        // Kepala miring menyambut ramah
        offsets.head.z = w * (0.08 + Math.sin(t * 2.0) * 0.02);
        offsets.head.y = w * (0.06 + Math.sin(t * 2.5) * 0.02);
        offsets.head.x = w * -0.02;
        offsets.neck.z = w * 0.04;
        offsets.spine.y = w * (Math.sin(t * 2.0) * 0.025);
        break;
      }
      case 'wave': {
        // [motion: wave] Melambaikan tangan kanan ramah setinggi dada / bahu
        const waveArm = Math.sin(t * 6.0);
        // Lengan atas kanan terangkat setinggi dada
        offsets.rightUpperArm.z = w * (-1.20 + waveArm * 0.04); // Total Z = 1.35 - 1.20 = +0.15 rad
        offsets.rightUpperArm.x = w * -0.35;
        offsets.rightUpperArm.y = w * 0.05;

        // Siku kanan ditekuk ke atas setinggi dada/bahu
        offsets.rightLowerArm.z = w * (-0.75 + waveArm * 0.08);
        offsets.rightLowerArm.y = w * 1.60;

        // Telapak tangan menghadap kamera melambai ramah
        offsets.rightHand.z = w * (-0.35 + waveArm * 0.25);
        offsets.rightHand.y = w * (waveArm * 0.15);

        // Lengan kiri santai
        offsets.leftUpperArm.z = w * -0.05;
        offsets.leftLowerArm.y = w * -0.10;

        offsets.head.z = w * (Math.sin(t * 2.0) * 0.05);
        offsets.head.x = w * (Math.sin(t * 3.2) * 0.02);
        offsets.spine.y = w * (Math.sin(t * 2.0) * 0.03);
        break;
      }
      case 'yay': {
        // [motion: yay] Kedua tangan terangkat tinggi ke atas kepala gembira + hop bersorak
        const hop = Math.abs(Math.sin(t * 3.2));
        // Lengan kanan terangkat tinggi ke atas kepala
        offsets.rightUpperArm.z = w * (-2.25 - hop * 0.10); // Total Z = 1.35 - 2.25 = -0.90 rad (ke atas langit!)
        offsets.rightUpperArm.x = w * -0.20;
        offsets.rightLowerArm.y = w * (0.75 + hop * 0.15);

        // Lengan kiri terangkat tinggi ke atas kepala
        offsets.leftUpperArm.z = w * (2.25 + hop * 0.10); // Total Z = -1.35 + 2.25 = +0.90 rad (ke atas langit!)
        offsets.leftUpperArm.x = w * -0.20;
        offsets.leftLowerArm.y = w * (-0.75 - hop * 0.15);

        offsets.spine.x = w * (hop * 0.04);
        offsets.chest.x = w * (-hop * 0.03);
        offsets.head.x = w * (-0.05 - hop * 0.02);
        offsets.head.z = w * (Math.sin(t * 3.2) * 0.05);
        offsets.spine.y = w * (Math.sin(t * 1.5) * 0.04);
        break;
      }
      case 'thinking': {
        // [motion: thinking] Berpikir / menganalisis (tangan kanan di dekat dagu/pipi)
        offsets.rightUpperArm.x = w * -0.80;
        offsets.rightUpperArm.y = w * 0.20;
        offsets.rightUpperArm.z = w * -0.80;
        offsets.rightLowerArm.y = w * 1.80;
        offsets.rightLowerArm.z = w * 0.40;

        // Telapak tangan santai dekat dagu
        offsets.rightHand.x = w * 0.35;
        offsets.rightHand.z = w * -0.45;

        // Lengan kiri santai
        offsets.leftUpperArm.z = w * -0.05;
        offsets.leftLowerArm.y = w * -0.10;

        // Kepala miring penasaran / berpikir
        offsets.head.x = w * -0.05;
        offsets.head.y = w * (-0.12 + Math.sin(t * 1.6) * 0.02);
        offsets.head.z = w * (0.08 + Math.sin(t * 1.4) * 0.02);
        offsets.neck.z = w * 0.04;
        offsets.spine.y = w * (Math.sin(t * 1.4) * 0.02);
        break;
      }
      case 'explain': {
        // [motion: explain] Pose menunjuk satu jari ke atas (Index Finger Pointing Up)
        const accent = Math.sin(t * 3.6);
        offsets.rightUpperArm.x = w * (-0.75 + accent * 0.02);
        offsets.rightUpperArm.y = w * -0.35;
        offsets.rightUpperArm.z = w * -0.80;

        offsets.rightLowerArm.x = 0;
        offsets.rightLowerArm.y = w * (1.95 + accent * 0.04);
        offsets.rightLowerArm.z = w * -0.10;

        offsets.rightHand.x = w * 0.30;
        offsets.rightHand.y = w * 0.20;
        offsets.rightHand.z = w * -0.50;

        offsets.rightIndexProximal.z = 0;
        offsets.rightIndexIntermediate.z = 0;
        offsets.rightIndexDistal.z = 0;

        offsets.rightMiddleProximal.z = w * 1.25;
        offsets.rightMiddleIntermediate.z = w * 1.15;
        offsets.rightMiddleProximal.x = w * 0.10;

        offsets.rightRingProximal.z = w * 1.28;
        offsets.rightRingIntermediate.z = w * 1.20;
        offsets.rightRingProximal.x = w * 0.12;

        offsets.rightLittleProximal.z = w * 1.30;
        offsets.rightLittleIntermediate.z = w * 1.22;
        offsets.rightLittleProximal.x = w * 0.15;

        offsets.rightThumbProximal.x = w * 0.40;
        offsets.rightThumbProximal.y = w * -0.35;
        offsets.rightThumbProximal.z = w * 0.30;
        offsets.rightThumbDistal.z = w * 0.35;

        offsets.leftUpperArm.z = w * -0.05;
        offsets.leftLowerArm.y = w * -0.12;

        offsets.head.z = w * (0.07 + Math.sin(t * 1.8) * 0.02);
        offsets.head.y = w * (0.04 + Math.sin(t * 2.2) * 0.02);
        offsets.head.x = w * (-0.03 + accent * 0.025);
        offsets.neck.z = w * 0.03;

        offsets.chest.x = w * -0.02;
        offsets.spine.y = w * (Math.sin(t * 1.8) * 0.025);
        break;
      }
      case 'embarrassed': {
        // [motion: embarrassed] Tangan kanan menyentuh belakang kepala / menggaruk tengkuk malu
        offsets.rightUpperArm.z = w * -2.15;
        offsets.rightUpperArm.x = w * 0.20;
        offsets.rightUpperArm.y = 0;
        offsets.rightLowerArm.y = w * 2.30; // Siku menekuk tajam ke samping/belakang telinga
        offsets.rightLowerArm.z = w * 0.20;

        const scratch = Math.sin(t * 4.2) * 0.08;
        offsets.rightHand.x = w * scratch;

        offsets.leftUpperArm.z = w * -0.05;
        offsets.leftLowerArm.y = w * -0.10;

        offsets.head.x = w * 0.10;
        offsets.head.z = w * 0.08;
        offsets.head.y = w * -0.08;
        offsets.neck.x = w * 0.05;
        offsets.spine.y = w * (Math.sin(t * 1.8) * 0.025);
        break;
      }
      case 'determined': {
        // [motion: determined] Kedua tangan mengepal di depan dada, bahu tegap mantap
        offsets.rightUpperArm.x = w * -0.50;
        offsets.rightUpperArm.z = w * -0.50;
        offsets.rightLowerArm.y = w * 1.80;
        offsets.rightLowerArm.z = w * 0.20;
        offsets.rightIndexProximal.z = w * 1.15;
        offsets.rightMiddleProximal.z = w * 1.25;
        offsets.rightRingProximal.z = w * 1.25;
        offsets.rightLittleProximal.z = w * 1.25;

        offsets.leftUpperArm.x = w * -0.50;
        offsets.leftUpperArm.z = w * 0.50;
        offsets.leftLowerArm.y = w * -1.80;
        offsets.leftLowerArm.z = w * -0.20;
        offsets.leftIndexProximal.z = w * 1.15;
        offsets.leftMiddleProximal.z = w * 1.25;
        offsets.leftRingProximal.z = w * 1.25;
        offsets.leftLittleProximal.z = w * 1.25;

        offsets.chest.x = w * -0.04;
        const nod = Math.sin(t * 3.4) * 0.04;
        offsets.head.x = w * (0.05 + nod);
        offsets.neck.x = w * 0.02;
        break;
      }
      case 'hold_hands': {
        // [motion: hold_hands] Kedua tangan menengadah manis di depan dada
        offsets.rightUpperArm.x = w * -0.45;
        offsets.rightUpperArm.z = w * -0.30;
        offsets.rightLowerArm.y = w * 1.60;
        offsets.rightLowerArm.z = w * 0.15;
        offsets.rightHand.x = w * 0.35;

        offsets.leftUpperArm.x = w * -0.45;
        offsets.leftUpperArm.z = w * 0.30;
        offsets.leftLowerArm.y = w * -1.60;
        offsets.leftLowerArm.z = w * -0.15;
        offsets.leftHand.x = w * 0.35;

        offsets.head.x = w * -0.03;
        offsets.spine.x = w * 0.025;
        break;
      }
      case 'surprised': {
        // [motion: surprised] Kaget spontan
        offsets.spine.x = w * -0.06;
        offsets.chest.x = w * -0.03;
        offsets.head.x = w * -0.06;
        offsets.rightUpperArm.x = w * -0.45;
        offsets.rightUpperArm.z = w * -0.35;
        offsets.rightLowerArm.y = w * 1.35;
        offsets.leftUpperArm.x = w * -0.45;
        offsets.leftUpperArm.z = w * 0.35;
        offsets.leftLowerArm.y = w * -1.35;
        break;
      }
      case 'manja': {
        // [motion: manja] Merajuk manis / bersandar condong ke depan
        offsets.spine.x = w * 0.08;
        offsets.chest.x = w * 0.04;
        offsets.head.z = w * (0.12 + Math.sin(t * 1.8) * 0.025);
        offsets.head.x = w * -0.04;
        offsets.neck.z = w * 0.05;
        offsets.rightUpperArm.x = w * -0.20;
        offsets.rightUpperArm.z = w * -0.15;
        offsets.rightLowerArm.y = w * 0.65;
        offsets.leftUpperArm.x = w * -0.20;
        offsets.leftUpperArm.z = w * 0.15;
        offsets.leftLowerArm.y = w * -0.65;
        break;
      }
      case 'pout': {
        // [motion: pout] Pura-pura ngambek / cemberut imut membuang muka
        offsets.chest.x = w * -0.03;
        offsets.head.y = w * 0.24;
        offsets.head.z = w * -0.06;
        offsets.head.x = w * 0.04;
        offsets.rightUpperArm.z = w * 0.10;
        offsets.leftUpperArm.z = w * -0.10;
        offsets.rightLowerArm.y = w * 0.45;
        offsets.leftLowerArm.y = w * -0.45;
        break;
      }
      case 'shy': {
        // [motion: shy] Tersipu / malu-malu menunduk
        offsets.head.x = w * 0.10;
        offsets.head.z = w * 0.06;
        offsets.neck.x = w * 0.04;
        offsets.rightUpperArm.x = w * -0.18;
        offsets.rightUpperArm.z = w * -0.15;
        offsets.rightLowerArm.y = w * 0.75;
        offsets.leftUpperArm.x = w * -0.18;
        offsets.leftUpperArm.z = w * 0.15;
        offsets.leftLowerArm.y = w * -0.75;
        offsets.spine.y = w * (Math.sin(t * 2.0) * 0.02);
        break;
      }
      case 'excited': {
        // [motion: excited] Heboh / antusias gembira
        offsets.chest.x = w * (Math.sin(t * 5.0) * 0.04);
        offsets.spine.y = w * (Math.sin(t * 3.8) * 0.06);
        offsets.head.x = w * (Math.sin(t * 6.0) * 0.04);
        offsets.head.z = w * (Math.sin(t * 3.2) * 0.04);
        offsets.rightUpperArm.x = w * -0.30;
        offsets.rightUpperArm.z = w * (-0.35 + Math.sin(t * 4.2) * 0.10);
        offsets.rightLowerArm.y = w * (1.25 + Math.abs(Math.sin(t * 4.8)) * 0.15);
        offsets.leftUpperArm.x = w * -0.30;
        offsets.leftUpperArm.z = w * (0.35 - Math.sin(t * 4.2 + 1.2) * 0.10);
        offsets.leftLowerArm.y = w * (-1.25 - Math.abs(Math.sin(t * 4.8 + 1.2)) * 0.15);
        break;
      }
      case 'playful': {
        // [motion: playful] Lincah / banyak tingkah / playful bounce
        const sway = Math.sin(t * 3.2);
        offsets.spine.y = w * (sway * 0.06);
        offsets.chest.z = w * (Math.cos(t * 3.2) * 0.04);
        offsets.head.z = w * (sway * 0.08);
        offsets.head.y = w * (sway * 0.06);
        offsets.head.x = w * (Math.sin(t * 6.4) * 0.025);
        offsets.rightUpperArm.x = w * -0.25;
        offsets.rightUpperArm.z = w * (-0.25 + Math.sin(t * 3.6) * 0.08);
        offsets.leftUpperArm.x = w * -0.25;
        offsets.leftUpperArm.z = w * (0.25 - Math.sin(t * 3.6) * 0.08);
        offsets.rightLowerArm.y = w * (0.95 + Math.abs(sway) * 0.15);
        offsets.leftLowerArm.y = w * (-0.95 - Math.abs(sway) * 0.15);
        break;
      }
      case 'awkward': {
        // [motion: awkward] Menoleh menghindari tatapan, tangan gelisah
        offsets.head.y = w * 0.22;
        offsets.head.x = w * 0.04;
        offsets.neck.y = w * 0.06;
        offsets.rightUpperArm.x = w * -0.25;
        offsets.rightUpperArm.z = w * -0.20;
        offsets.rightLowerArm.y = w * 1.10;
        offsets.leftUpperArm.x = w * -0.25;
        offsets.leftUpperArm.z = w * 0.20;
        offsets.leftLowerArm.y = w * -1.10;
        offsets.chest.x = w * -0.03;
        break;
      }
      case 'sad': {
        // [motion: sad] Murung: bahu turun, kepala menunduk, memeluk lengan sendiri
        const breathe = Math.sin(t * 0.9);
        offsets.spine.x = w * 0.06;
        offsets.chest.x = w * 0.05;
        offsets.neck.x = w * 0.10;
        offsets.head.x = w * (0.14 + breathe * 0.01);
        offsets.head.y = w * 0.05;
        // Lengan dilipat ke depan dada, bukan ke dalam badan
        offsets.rightUpperArm.x = w * -0.35;
        offsets.rightUpperArm.z = w * 0.08;
        offsets.rightLowerArm.y = w * 0.95;
        offsets.leftUpperArm.x = w * -0.35;
        offsets.leftUpperArm.z = w * -0.08;
        offsets.leftLowerArm.y = w * -0.95;
        break;
      }
      case 'angry': {
        // [motion: angry] Kesal: siku keluar, tangan di depan pinggang, kaki hentak kecil
        const stomp = Math.max(0, Math.sin(t * 4.2));
        offsets.spine.x = w * -0.03;
        offsets.chest.x = w * -0.04;
        offsets.head.x = w * (0.02 - stomp * 0.03);
        offsets.head.y = w * (Math.sin(t * 0.8) * 0.10);
        offsets.head.z = w * (Math.sin(t * 0.8) * 0.04);
        offsets.rightUpperArm.z = w * -0.35;
        offsets.rightUpperArm.x = w * -0.15;
        offsets.rightLowerArm.y = w * 1.20;
        offsets.leftUpperArm.z = w * 0.35;
        offsets.leftUpperArm.x = w * -0.15;
        offsets.leftLowerArm.y = w * -1.20;
        offsets.rightFoot.x = w * (-stomp * 0.10);
        offsets.hips.y = w * (stomp * 0.01);
        break;
      }
      case 'hide_face': {
        // [motion: hide_face] Malu berat: kedua telapak menutup wajah
        const peek = Math.sin(t * 0.6);
        offsets.head.x = w * 0.10;
        offsets.head.z = w * (peek * 0.03);
        offsets.chest.x = w * -0.04;
        offsets.rightUpperArm.x = w * -0.45;
        offsets.rightUpperArm.z = w * -0.85;
        offsets.rightLowerArm.y = w * 1.85;
        offsets.rightLowerArm.z = w * 0.25;
        offsets.leftUpperArm.x = w * -0.45;
        offsets.leftUpperArm.z = w * 0.85;
        offsets.leftLowerArm.y = w * -1.85;
        offsets.leftLowerArm.z = w * -0.25;
        break;
      }
      case 'talk':
      default: {
        break;
      }
    }
    return offsets;
  }
}

// Batas rotasi per-tulang (mengizinkan pose angkat tangan ekspresif sambil mencegah mesh clipping)
const ARM_UPPER_LIMIT = 2.45;
const ARM_LOWER_LIMIT = 2.45;
const LEG_UPPER_LIMIT = 1.40;
const LEG_LOWER_LIMIT = 1.55;
const FOOT_LIMIT = 0.65;
const HAND_LIMIT = 1.10;
const FINGER_LIMIT = 1.45;
const TORSO_LIMIT = 0.35;
const HEAD_LIMIT = 0.55;
const SHOULDER_LIMIT = 0.30;

function applyBoneLimits(offsets) {
  for (const b in offsets) {
    if (!offsets[b]) continue;
    let lim = TORSO_LIMIT;
    if (b === 'leftUpperArm' || b === 'rightUpperArm') lim = ARM_UPPER_LIMIT;
    else if (b === 'leftLowerArm' || b === 'rightLowerArm') lim = ARM_LOWER_LIMIT;
    else if (b === 'leftUpperLeg' || b === 'rightUpperLeg') lim = LEG_UPPER_LIMIT;
    else if (b === 'leftLowerLeg' || b === 'rightLowerLeg') lim = LEG_LOWER_LIMIT;
    else if (b === 'leftFoot' || b === 'rightFoot' || b === 'leftToes' || b === 'rightToes') lim = FOOT_LIMIT;
    else if (b === 'leftHand' || b === 'rightHand') lim = HAND_LIMIT;
    else if (b === 'head' || b === 'neck') lim = HEAD_LIMIT;
    else if (b === 'leftShoulder' || b === 'rightShoulder') lim = SHOULDER_LIMIT;
    else if (b.includes('Thumb') || b.includes('Index') || b.includes('Middle') || b.includes('Ring') || b.includes('Little')) lim = FINGER_LIMIT;
    offsets[b].x = THREE.MathUtils.clamp(offsets[b].x, -lim, lim);
    offsets[b].y = THREE.MathUtils.clamp(offsets[b].y, -lim, lim);
    offsets[b].z = THREE.MathUtils.clamp(offsets[b].z, -lim, lim);
  }
}

/**
 * IdleMotionController - Siklus Animasi Idle Dinamis & Gerak Berjalan (Idle State Machine).
 *
 * Pola gerak yang diadopsi (anti-glitch):
 *   IDLE 1 -> kembali ke NETRAL -> jeda netral -> IDLE 2 -> NETRAL -> ...
 *
 * Setiap gerakan memakai 3 fase:
 *   ACTIVE    : gerakan dipentaskan, bobot naik mulus (fade-in)
 *   RETURNING : bobot turun mulus kembali ke postur netral (fade-out)
 *   NEUTRAL   : diam sejenak di postur netral sebelum gerakan berikutnya
 *
 * Dilengkapi integrasi:
 * - Siklus jalan penuh (walk_cycle): paha, lutut, counter-arm swing, pelvis bobbing
 * - Siklus melayang saat drag (dragged_dangle)
 * - Koleksi idle kaya: curious_peek, stretching_yawn, tiptoe_look, sitting_rest, humming_sway, dll.
 */
class IdleMotionController {
  constructor() {
    this.weight = 0.0;        // gerbang utama: memudar saat Mooie berbicara
    this.phase = 'NEUTRAL';   // 'ACTIVE' | 'RETURNING' | 'NEUTRAL'
    this.phaseWeight = 0.0;   // 0 = netral, 1 = ekspresi penuh
    this.timer = 0;
    this.activeDuration = 8.0;
    this.neutralDuration = 3.0;
    this.currentState = 'curious_peek';
    this.lastState = '';
    this.stateTime = 0;
    this.lookDir = 1;
    // Rotasi tubuh tambahan (radian) dari state spin_joy; dibaca animate().
    this.spinRotationY = 0;

    this.smoothedOffsets = {
      head: { x: 0, y: 0, z: 0 },
      neck: { x: 0, y: 0, z: 0 },
      spine: { x: 0, y: 0, z: 0 },
      chest: { x: 0, y: 0, z: 0 },
      hips: { x: 0, y: 0, z: 0 },
      leftUpperArm: { x: 0, y: 0, z: 0 },
      rightUpperArm: { x: 0, y: 0, z: 0 },
      leftLowerArm: { x: 0, y: 0, z: 0 },
      rightLowerArm: { x: 0, y: 0, z: 0 },
      leftHand: { x: 0, y: 0, z: 0 },
      rightHand: { x: 0, y: 0, z: 0 },
      leftUpperLeg: { x: 0, y: 0, z: 0 },
      rightUpperLeg: { x: 0, y: 0, z: 0 },
      leftLowerLeg: { x: 0, y: 0, z: 0 },
      rightLowerLeg: { x: 0, y: 0, z: 0 },
      leftFoot: { x: 0, y: 0, z: 0 },
      rightFoot: { x: 0, y: 0, z: 0 },
    };
  }

  pickNextState() {
    const hour = new Date().getHours();
    const pool = [
      'curious_peek',
      'stretching_yawn',
      'tiptoe_look',
      'sitting_rest',
      'humming_sway',
      'weight_shift',
      'deep_breath',
      'curious_look',
      'fix_hair',
      'play_hem',
      'look_around',
      'lean_rest',
      'small_wave',
      'nod_beat',
      'tilt_think',
      'stretch_neck',
      'spin_joy',
      'sit_lean',
      'bob_hello',
    ];
    if (hour >= 23 || hour < 6) {
      // Larut malam: lebih sering mengantuk
      pool.push('drowsy', 'drowsy');
    }
    // Hindari pengulangan state yang sama berturut-turut agar variatif
    const available = pool.filter((s) => s !== this.lastState);
    const candidates = available.length > 0 ? available : pool;
    this.currentState = candidates[Math.floor(Math.random() * candidates.length)];
    this.lastState = this.currentState;
    this.stateTime = 0;
    this.lookDir = (Math.random() < 0.5) ? -1 : 1;
    this.activeDuration = 7 + Math.random() * 5;      // Aktif 7 - 12 detik
    this.neutralDuration = 2.0 + Math.random() * 2.5; // Netral 2 - 4.5 detik
  }

  update(deltaTime, time, speaking, isDragging = false, isWalking = false) {
    // Gerbang utama: idle meredup mulus ketika Mooie sedang berbicara
    const targetW = speaking ? 0.0 : 1.0;
    this.weight = damp(this.weight, targetW, speaking ? 5.7 : 1.8, deltaTime);

    // Jika mulai berbicara, kembalikan state ke netral agar tidak menyentak saat selesai
    if (speaking && this.phase !== 'NEUTRAL') {
      this.phase = 'NEUTRAL';
      this.phaseWeight = 0.0;
      this.timer = 0;
    }

    this.timer += deltaTime;
    this.stateTime += deltaTime;

    // Putaran gembira 360° dihitung di sini, lalu ditambahkan ke rotasi tubuh
    // di animate(). Pakai ease-in-out agar tidak menyentak; 2π = kembali ke 0.
    if (this.currentState === 'spin_joy' && this.phase === 'ACTIVE') {
      const p = Math.min(1, this.stateTime / 3.6);
      const eased = p < 0.5 ? 2 * p * p : 1 - Math.pow(-2 * p + 2, 2) / 2;
      this.spinRotationY = eased * Math.PI * 2;
    } else {
      this.spinRotationY = 0;
    }

    const targetOffsets = {
      head: { x: 0, y: 0, z: 0 },
      neck: { x: 0, y: 0, z: 0 },
      spine: { x: 0, y: 0, z: 0 },
      chest: { x: 0, y: 0, z: 0 },
      hips: { x: 0, y: 0, z: 0 },
      leftUpperArm: { x: 0, y: 0, z: 0 },
      rightUpperArm: { x: 0, y: 0, z: 0 },
      leftLowerArm: { x: 0, y: 0, z: 0 },
      rightLowerArm: { x: 0, y: 0, z: 0 },
      leftHand: { x: 0, y: 0, z: 0 },
      rightHand: { x: 0, y: 0, z: 0 },
      leftUpperLeg: { x: 0, y: 0, z: 0 },
      rightUpperLeg: { x: 0, y: 0, z: 0 },
      leftLowerLeg: { x: 0, y: 0, z: 0 },
      rightLowerLeg: { x: 0, y: 0, z: 0 },
      leftFoot: { x: 0, y: 0, z: 0 },
      rightFoot: { x: 0, y: 0, z: 0 },
    };

    // Mode Khusus 1: Sedang Diseret Mouse (Dragged Dangle)
    if (isDragging) {
      const dangle = Math.sin(time * 5.2);
      targetOffsets.leftUpperLeg.z = 0.08;
      targetOffsets.rightUpperLeg.z = -0.08;
      targetOffsets.leftUpperLeg.x = dangle * 0.20;
      targetOffsets.rightUpperLeg.x = -dangle * 0.20;
      targetOffsets.leftLowerLeg.x = 0.32 + dangle * 0.14;
      targetOffsets.rightLowerLeg.x = 0.32 - dangle * 0.14;
      targetOffsets.leftUpperArm.z = 0.50;
      targetOffsets.rightUpperArm.z = -0.50;
      targetOffsets.leftLowerArm.y = -0.22;
      targetOffsets.rightLowerArm.y = 0.22;
      targetOffsets.head.y = Math.sin(time * 3.2) * 0.12;
      targetOffsets.head.z = Math.sin(time * 2.5) * 0.06;
    }
    // Mode Khusus 2: Sedang Berjalan di Layar (Walk Cycle)
    else if (isWalking && !speaking) {
      const walkPhase = time * 4.4;
      const legWave = Math.sin(walkPhase);
      const counterLegWave = -legWave;

      // Paha & Lutut melangkah dinamis
      targetOffsets.leftUpperLeg.x = legWave * 0.32;
      targetOffsets.rightUpperLeg.x = counterLegWave * 0.32;
      targetOffsets.leftLowerLeg.x = Math.max(0, -legWave) * 0.48;
      targetOffsets.rightLowerLeg.x = Math.max(0, -counterLegWave) * 0.48;
      targetOffsets.leftFoot.x = legWave * 0.12;
      targetOffsets.rightFoot.x = counterLegWave * 0.12;

      // Ayunan tangan kontra (kiri kaki maju -> kanan tangan maju)
      targetOffsets.rightUpperArm.x = legWave * 0.22;
      targetOffsets.leftUpperArm.x = counterLegWave * 0.22;
      targetOffsets.rightLowerArm.y = 0.18 + Math.max(0, legWave) * 0.14;
      targetOffsets.leftLowerArm.y = -0.18 - Math.max(0, counterLegWave) * 0.14;

      // Pelvis bobbing & goyangan tubuh langkah
      targetOffsets.hips.y = Math.abs(Math.sin(walkPhase)) * 0.02;
      targetOffsets.hips.z = Math.sin(walkPhase) * 0.03;
      targetOffsets.spine.y = -Math.sin(walkPhase) * 0.03;
      targetOffsets.chest.x = -0.04;
    }
    // Mode 3: Siklus Idle Statis Dinamis (Saat Berhenti/Singgah di Desktop)
    else {
      if (this.phase === 'ACTIVE') {
        this.phaseWeight = damp(this.phaseWeight, 1.0, 3.1, deltaTime);
        if (this.timer >= this.activeDuration) {
          this.phase = 'RETURNING';
          this.timer = 0;
        }
      } else if (this.phase === 'RETURNING') {
        this.phaseWeight = damp(this.phaseWeight, 0.0, 3.7, deltaTime);
        if (this.phaseWeight <= 0.01) {
          this.phaseWeight = 0.0;
          this.phase = 'NEUTRAL';
          this.timer = 0;
        }
      } else { // NEUTRAL
        this.phaseWeight = 0.0;
        if (this.timer >= this.neutralDuration && !speaking) {
          this.pickNextState();
          this.phase = 'ACTIVE';
          this.timer = 0;
        }
      }

      const w = this.weight * this.phaseWeight;
      const t = this.stateTime; // Waktu lokal state

      if (w > 0.0001) {
        switch (this.currentState) {
          case 'curious_peek': {
            // Mengintip aktivitas user di monitor: badan condong ke depan, senyum manis penasaran
            const peek = Math.sin(t * 0.6);
            targetOffsets.chest.x = w * (0.10 + peek * 0.03);
            targetOffsets.spine.x = w * (0.06 + peek * 0.02);
            targetOffsets.neck.x = w * 0.03;
            targetOffsets.head.x = w * -0.06; // Mendongak halus agar mata tertuju ke layar
            targetOffsets.head.z = w * (this.lookDir * (0.04 + peek * 0.03));
            targetOffsets.leftUpperArm.z = w * 0.05;
            targetOffsets.rightUpperArm.z = w * -0.05;
            break;
          }
          case 'stretching_yawn': {
            // Peregangan santai: kedua tangan terangkat ke atas, badan melengkung rileks
            const stretch = Math.max(0, Math.sin(t * 0.5));
            targetOffsets.leftUpperArm.z = w * (stretch * 0.65);
            targetOffsets.rightUpperArm.z = w * (-stretch * 0.65);
            targetOffsets.leftLowerArm.y = w * (-stretch * 0.35);
            targetOffsets.rightLowerArm.y = w * (stretch * 0.35);
            targetOffsets.chest.x = w * (-stretch * 0.08);
            targetOffsets.spine.x = w * (-stretch * 0.04);
            targetOffsets.head.x = w * (-stretch * 0.06);
            targetOffsets.head.z = w * (Math.sin(t * 0.8) * 0.03);
            break;
          }
          case 'tiptoe_look': {
            // Berjinjit dengan kedua tangan di belakang punggung, menoleh sekeliling
            const look = Math.sin(t * 0.5) * this.lookDir;
            targetOffsets.leftUpperArm.x = w * -0.20;
            targetOffsets.leftUpperArm.z = w * -0.18;
            targetOffsets.rightUpperArm.x = w * -0.20;
            targetOffsets.rightUpperArm.z = w * 0.18;
            targetOffsets.leftLowerArm.y = w * 0.30;
            targetOffsets.rightLowerArm.y = w * -0.30;
            targetOffsets.hips.y = w * 0.03;
            targetOffsets.leftFoot.x = w * 0.22;
            targetOffsets.rightFoot.x = w * 0.22;
            targetOffsets.head.y = w * (look * 0.22);
            targetOffsets.neck.y = w * (look * 0.08);
            targetOffsets.head.z = w * (look * 0.04);
            break;
          }
          case 'sitting_rest': {
            // Duduk santai di batas atas taskbar, kedua kaki berayun pelan
            const swing = Math.sin(t * 1.4);
            targetOffsets.hips.y = w * -0.15;
            targetOffsets.leftUpperLeg.x = w * -0.75;
            targetOffsets.rightUpperLeg.x = w * -0.75;
            targetOffsets.leftLowerLeg.x = w * 0.85;
            targetOffsets.rightLowerLeg.x = w * 0.85;
            targetOffsets.leftFoot.x = w * (swing * 0.15);
            targetOffsets.rightFoot.x = w * (-swing * 0.15);
            targetOffsets.leftUpperArm.z = w * 0.08;
            targetOffsets.rightUpperArm.z = w * -0.08;
            targetOffsets.head.z = w * (Math.sin(t * 0.7) * 0.04);
            targetOffsets.spine.x = w * 0.04;
            break;
          }
          case 'weight_shift': {
            // Memindahkan tumpuan berat badan ke kiri/kanan secara perlahan
            const shift = Math.sin(t * 0.7);
            targetOffsets.hips.y = w * (shift * 0.05);
            targetOffsets.spine.y = w * (shift * 0.05);
            targetOffsets.spine.z = w * (-shift * 0.03);
            targetOffsets.chest.z = w * (shift * 0.02);
            targetOffsets.head.z = w * (shift * 0.03);
            targetOffsets.head.y = w * (Math.sin(t * 0.45) * 0.04);
            // Bias keluar (kanan negatif, kiri positif) agar lengan tidak masuk ke rok
            const armOut = w * (Math.abs(shift) * 0.03);
            targetOffsets.rightUpperArm.z = -armOut;
            targetOffsets.leftUpperArm.z = armOut;
            targetOffsets.leftUpperLeg.x = w * (shift * 0.05);
            targetOffsets.rightUpperLeg.x = w * (-shift * 0.05);
            break;
          }
          case 'curious_look': {
            // Menoleh perlahan ke kiri/kanan mengamati sekitar, lalu kembali ke depan
            const look = Math.sin(t * 0.5) * this.lookDir;
            targetOffsets.head.y = w * (look * 0.20);
            targetOffsets.neck.y = w * (look * 0.08);
            targetOffsets.head.x = w * (Math.sin(t * 0.7) * 0.03);
            targetOffsets.head.z = w * (look * 0.05);
            targetOffsets.spine.y = w * (Math.sin(t * 0.3) * 0.02);
            break;
          }
          case 'humming_sway': {
            // Berayun lembut seolah bersenandung santai (dua frekuensi harmonik)
            const sway = Math.sin(t * 1.0);
            const sway2 = Math.sin(t * 1.8);
            targetOffsets.spine.y = w * (sway * 0.06);
            targetOffsets.chest.z = w * (sway * 0.03);
            targetOffsets.head.y = w * (sway * 0.06);
            targetOffsets.head.z = w * (sway2 * 0.04);
            targetOffsets.hips.y = w * (sway * 0.04);
            // Bias keluar tetap (kanan negatif, kiri positif): ayunan hanya
            // menambah/mengurangi jarak, tidak pernah menarik lengan ke rok.
            targetOffsets.rightUpperArm.z = w * (-0.05 + sway * 0.04);
            targetOffsets.leftUpperArm.z = w * (0.05 - sway * 0.04);
            break;
          }
          case 'deep_breath': {
            // Napas dalam & peregangan ringan bahu (mulai dari posisi rileks)
            const pos = Math.max(0, Math.sin(t * 0.8));
            targetOffsets.chest.x = w * (-pos * 0.06);
            targetOffsets.spine.x = w * (-pos * 0.03);
            targetOffsets.neck.x = w * (pos * 0.03);
            targetOffsets.head.x = w * (-pos * 0.03);
            targetOffsets.rightUpperArm.z = w * (-pos * 0.12);
            targetOffsets.leftUpperArm.z = w * (pos * 0.12);
            targetOffsets.head.z = w * (Math.sin(t * 0.5) * 0.03);
            break;
          }
          case 'fix_hair': {
            // Merapikan rambut di samping pelipis dengan tangan kanan
            const reach = Math.max(0, Math.sin(t * 0.7));
            targetOffsets.rightUpperArm.x = w * (-0.55 * reach);
            targetOffsets.rightUpperArm.z = w * (-0.55 * reach);
            targetOffsets.rightLowerArm.y = w * (1.35 * reach);
            targetOffsets.rightHand.z = w * (0.18 * reach);
            targetOffsets.head.z = w * (0.06 * reach * this.lookDir);
            targetOffsets.head.x = w * (0.03 * reach);
            targetOffsets.leftUpperArm.z = w * 0.05;
            break;
          }
          case 'play_hem': {
            // Menunduk memainkan ujung baju, tangan di depan agar tidak menembus rok
            const play = Math.sin(t * 1.3);
            targetOffsets.head.x = w * 0.16;
            targetOffsets.neck.x = w * 0.08;
            targetOffsets.chest.x = w * 0.05;
            targetOffsets.rightUpperArm.x = w * -0.30;
            targetOffsets.leftUpperArm.x = w * -0.30;
            targetOffsets.rightUpperArm.z = w * -0.04;
            targetOffsets.leftUpperArm.z = w * 0.04;
            targetOffsets.rightLowerArm.y = w * (0.30 + play * 0.04);
            targetOffsets.leftLowerArm.y = w * (-0.30 - play * 0.04);
            targetOffsets.chest.z = w * (play * 0.02);
            break;
          }
          case 'look_around': {
            // Menoleh pelan kiri lalu kanan seperti mencari sesuatu
            const look = Math.sin(t * 0.4) * this.lookDir;
            targetOffsets.head.y = w * (look * 0.28);
            targetOffsets.neck.y = w * (look * 0.12);
            targetOffsets.chest.y = w * (look * 0.05);
            targetOffsets.head.z = w * (look * 0.03);
            targetOffsets.head.x = w * (Math.sin(t * 0.9) * 0.02);
            break;
          }
          case 'lean_rest': {
            // Bersandar santai, kedua tangan ke belakang, tumpuan pindah ke satu kaki
            const breathe = Math.sin(t * 0.6);
            targetOffsets.spine.x = w * -0.05;
            targetOffsets.chest.x = w * -0.06;
            targetOffsets.hips.x = w * 0.03;
            targetOffsets.head.x = w * (-0.02 + breathe * 0.01);
            targetOffsets.rightUpperArm.x = w * 0.30;
            targetOffsets.leftUpperArm.x = w * 0.30;
            targetOffsets.rightUpperArm.z = w * -0.06;
            targetOffsets.leftUpperArm.z = w * 0.06;
            targetOffsets.rightUpperLeg.x = w * 0.06;
            targetOffsets.leftUpperLeg.x = w * -0.04;
            break;
          }
          case 'small_wave': {
            // Lambaian kecil ke arah user setinggi dada, lalu tersipu
            const wave = Math.sin(t * 5.5);
            targetOffsets.rightUpperArm.x = w * -0.30;
            targetOffsets.rightUpperArm.z = w * -0.55;
            targetOffsets.rightLowerArm.y = w * 1.05;
            targetOffsets.rightHand.z = w * (wave * 0.20);
            targetOffsets.rightHand.y = w * (wave * 0.12);
            targetOffsets.head.z = w * (0.05 * this.lookDir + Math.sin(t * 0.9) * 0.02);
            targetOffsets.head.y = w * 0.05;
            targetOffsets.leftUpperArm.z = w * 0.05;
            break;
          }
          case 'nod_beat': {
            // Mengangguk ritmis pelan seperti mendengar musik
            const beat = Math.max(0, Math.sin(t * 2.6));
            targetOffsets.head.x = w * (beat * 0.10);
            targetOffsets.neck.x = w * (beat * 0.05);
            targetOffsets.chest.x = w * (beat * 0.01);
            targetOffsets.head.y = w * (Math.sin(t * 0.7) * 0.03);
            targetOffsets.rightUpperArm.z = w * -0.03;
            targetOffsets.leftUpperArm.z = w * 0.03;
            break;
          }
          case 'tilt_think': {
            // Kepala miring dan pandangan ke atas, seperti sedang kepikiran
            const tilt = Math.sin(t * 0.5);
            targetOffsets.head.z = w * (tilt * 0.14 * this.lookDir);
            targetOffsets.head.x = w * -0.05;
            targetOffsets.head.y = w * (tilt * 0.05);
            targetOffsets.neck.z = w * (tilt * 0.06 * this.lookDir);
            targetOffsets.chest.x = w * 0.02;
            break;
          }
          case 'stretch_neck': {
            // Mengangkat bahu bergantian sambil menoleh, melepas kaku
            const roll = Math.sin(t * 0.8);
            const lift = Math.max(0, roll) * 0.10;
            targetOffsets.leftUpperArm.z = w * lift;
            targetOffsets.rightUpperArm.z = w * -lift;
            targetOffsets.head.y = w * (roll * 0.14 * this.lookDir);
            targetOffsets.neck.y = w * (roll * 0.06);
            targetOffsets.head.z = w * (roll * 0.03);
            targetOffsets.chest.x = w * -0.02;
            break;
          }
          case 'spin_joy': {
            // Berputar 360° gembira (rotasi tubuh dari spinRotationY) dengan tangan terbuka
            const sway = Math.sin(t * 1.6);
            targetOffsets.rightUpperArm.z = w * (-0.18 - Math.abs(sway) * 0.06);
            targetOffsets.leftUpperArm.z = w * (0.18 + Math.abs(sway) * 0.06);
            targetOffsets.rightLowerArm.y = w * 0.30;
            targetOffsets.leftLowerArm.y = w * -0.30;
            targetOffsets.head.z = w * (sway * 0.05);
            targetOffsets.chest.x = w * -0.02;
            break;
          }
          case 'sit_lean': {
            // Duduk seperti di kursi, badan bersandar dan dagu ditopang tangan kanan
            const breathe = Math.sin(t * 0.6);
            targetOffsets.hips.y = w * -0.15;
            targetOffsets.leftUpperLeg.x = w * -0.75;
            targetOffsets.rightUpperLeg.x = w * -0.75;
            targetOffsets.leftLowerLeg.x = w * 0.85;
            targetOffsets.rightLowerLeg.x = w * 0.85;
            targetOffsets.spine.x = w * -0.04;
            targetOffsets.chest.x = w * -0.05;
            targetOffsets.head.z = w * (0.06 + breathe * 0.01);
            targetOffsets.head.x = w * -0.02;
            targetOffsets.rightUpperArm.x = w * -0.60;
            targetOffsets.rightUpperArm.z = w * -0.55;
            targetOffsets.rightLowerArm.y = w * 1.45;
            targetOffsets.leftUpperArm.x = w * -0.10;
            targetOffsets.leftUpperArm.z = w * 0.10;
            targetOffsets.leftLowerArm.y = w * -0.55;
            break;
          }
          case 'bob_hello': {
            // Menyapa ringan: badan naik-turun kecil, tangan sedikit terbuka
            const bob = Math.sin(t * 2.2);
            const lift = Math.max(0, bob);
            targetOffsets.hips.y = w * (0.015 + lift * 0.015);
            targetOffsets.chest.x = w * (bob * 0.02);
            targetOffsets.head.x = w * (bob * 0.03);
            targetOffsets.rightUpperArm.z = w * (-0.12 - lift * 0.05);
            targetOffsets.leftUpperArm.z = w * (0.12 + lift * 0.05);
            targetOffsets.rightLowerArm.y = w * 0.20;
            targetOffsets.leftLowerArm.y = w * -0.20;
            break;
          }
          case 'drowsy': {
            // Mengantuk larut malam: kepala terkulai perlahan lalu tersadar
            const pos = Math.max(0, Math.sin(t * 0.7));
            targetOffsets.head.x = w * (pos * 0.20);
            targetOffsets.neck.x = w * (pos * 0.10);
            targetOffsets.spine.x = w * (pos * 0.04);
            targetOffsets.head.z = w * (Math.sin(t * 0.5) * 0.05);
            targetOffsets.head.y = w * (Math.sin(t * 0.3) * 0.04);
            // Bias keluar: sebaliknya lengan tertuck ke rok saat mengantuk
            targetOffsets.rightUpperArm.z = w * -0.05;
            targetOffsets.leftUpperArm.z = w * 0.05;
            break;
          }
        }
      }
    }

    applyBoneLimits(targetOffsets);

    // Peredaman akhir: jaring pengaman agar transisi antar-state selalu mulus
    const lerpRate = isDragging || isWalking ? 11.9 : 5.7;
    for (const b in this.smoothedOffsets) {
      const tgt = targetOffsets[b] || { x: 0, y: 0, z: 0 };
      this.smoothedOffsets[b].x = damp(this.smoothedOffsets[b].x, tgt.x, lerpRate, deltaTime);
      this.smoothedOffsets[b].y = damp(this.smoothedOffsets[b].y, tgt.y, lerpRate, deltaTime);
      this.smoothedOffsets[b].z = damp(this.smoothedOffsets[b].z, tgt.z, lerpRate, deltaTime);
    }

    const result = {};
    for (const b in this.smoothedOffsets) {
      result[b] = {
        x: this.smoothedOffsets[b].x,
        y: this.smoothedOffsets[b].y,
        z: this.smoothedOffsets[b].z,
      };
    }
    return result;
  }
}

/**
 * DesktopRoamingController - Pengendali Gerak Menjelajah & Berjalan di Layar Desktop (Opsi 2).
 *
 * Bertanggung jawab atas:
 * 1. Menjaga batas area kerja monitor (workArea di atas taskbar) agar Mooie tidak keluar layar.
 * 2. Menggeser jendela Electron secara fraksional halus (smooth floating window translation).
 * 3. Mengontrol rotasi tubuh avatar (Y-axis lerp) saat melangkah ke kiri, kanan, atau menatap user.
 * 4. Siklus transisi dinamis: Berjalan santai (6-10s) -> Singgah/istirahat (8-16s) -> Berbalik arah -> Berjalan.
 * 5. Interupsi instan: Jika Mooie berbicara (TTS), diseret mouse (dragging), atau di-resize, langkah berhenti seketika.
 */
class DesktopRoamingController {
  constructor() {
    this.enabled = true;
    this.state = 'STATIONARY'; // 'STATIONARY' | 'WALKING' | 'TURNING'
    this.walkDirection = -1;    // Default ke kiri menuju tengah layar (karena spawn di kanan bawah)
    this.moveSpeed = 24.0;      // piksel per detik (kecepatan jalan santai)
    this.walkDuration = 7.5;
    this.restDuration = 10.0;
    this.timer = 0.0;
    this.currentRotationY = 0.0;
    this.targetRotationY = 0.0;
    this.accumulatedDx = 0.0;
    this.workArea = { x: 0, y: 0, width: 1920, height: 1040 };
    this.windowBounds = { x: 1000, y: 500, width: 300, height: 460 };
    this.lastBoundsCheck = 0;
    // Mode tidur: berjalan ke pojok kanan sampai tiba, lalu berhenti.
    this.sleepWalk = false;
    this.sleepArrived = false;
  }

  async refreshBounds() {
    try {
      if (typeof window !== 'undefined' && window.mascotAPI && window.mascotAPI.getDisplays && window.mascotAPI.getBounds) {
        const [displays, b] = await Promise.all([
          window.mascotAPI.getDisplays(),
          window.mascotAPI.getBounds(),
        ]);
        if (b) this.windowBounds = b;
        if (Array.isArray(displays) && displays.length > 0) {
          const winMidX = this.windowBounds.x + this.windowBounds.width / 2;
          const matched = displays.find((d) => {
            const bx = d.bounds;
            return winMidX >= bx.x && winMidX <= (bx.x + bx.width);
          }) || displays[0];
          if (matched && matched.workArea) {
            this.workArea = matched.workArea;
          } else if (matched && matched.bounds) {
            this.workArea = matched.bounds;
          }

          // Deteksi cerdas arah awal: jika berada di sisi kanan monitor, melangkah ke kiri (-1)
          if (this.state === 'STATIONARY' && this.timer === 0.0) {
            const midX = this.workArea.x + this.workArea.width / 2;
            this.walkDirection = this.windowBounds.x > midX ? -1 : 1;
          }
        }
      }
    } catch (e) {}
  }

  toggle() {
    this.enabled = !this.enabled;
    if (!this.enabled) {
      this.state = 'STATIONARY';
      this.targetRotationY = 0.0;
      this.timer = 0;
    }
    return this.enabled;
  }

  // Jalan menuju pojok kiri (posisi kasur) lalu berhenti. Dipakai mode tidur.
  startSleepWalk() {
    this.enabled = true;
    this.sleepWalk = true;
    this.sleepArrived = false;
    this.state = 'WALKING';
    this.walkDirection = -1;
    this.timer = 0;
  }

  stopSleepWalk() {
    this.sleepWalk = false;
    this.sleepArrived = false;
    this.state = 'STATIONARY';
    this.targetRotationY = 0.0;
    this.timer = 0;
  }

  update(deltaTime, time, speaking, isDragging, isResizing) {
    if (time - this.lastBoundsCheck > 5.0) {
      this.lastBoundsCheck = time;
      this.refreshBounds();
    }

    // Interupsi darurat: Jika berbicara, diseret kursor, diubah ukuran, atau roaming nonaktif
    if (!this.enabled || speaking || isDragging || isResizing) {
      this.state = 'STATIONARY';
      this.targetRotationY = 0.0;
      this.currentRotationY = THREE.MathUtils.lerp(this.currentRotationY, 0.0, 0.08);
      return { isWalking: false, rotationY: this.currentRotationY };
    }

    this.timer += deltaTime;

    const margin = 35;
    const minX = this.workArea.x + margin;
    const maxX = this.workArea.x + this.workArea.width - this.windowBounds.width - margin;

    if (this.sleepWalk) {
      // Berjalan santai ke pojok kiri monitor, lalu berhenti dan menandai tiba.
      this.targetRotationY = -0.80;
      const deltaX = this.walkDirection * this.moveSpeed * deltaTime;
      this.accumulatedDx += deltaX;
      if (Math.abs(this.accumulatedDx) >= 1.0) {
        const step = Math.trunc(this.accumulatedDx);
        this.accumulatedDx -= step;
        if (typeof window !== 'undefined' && window.mascotAPI && window.mascotAPI.moveBy) {
          window.mascotAPI.moveBy(step, 0);
          this.windowBounds.x += step;
        }
      }
      if (this.windowBounds.x <= minX) {
        this.sleepWalk = false;
        this.sleepArrived = true;
        this.state = 'STATIONARY';
        this.targetRotationY = 0.0;
      }
      this.currentRotationY = THREE.MathUtils.lerp(this.currentRotationY, this.targetRotationY, 0.06);
      return { isWalking: this.sleepWalk, rotationY: this.currentRotationY };
    }

    if (this.state === 'WALKING') {
      // Rotasi tubuh serong menghadap arah jalan (+1 kanan -> +0.80 rad, -1 kiri -> -0.80 rad)
      this.targetRotationY = this.walkDirection > 0 ? 0.80 : -0.80;

      const deltaX = this.walkDirection * this.moveSpeed * deltaTime;
      this.accumulatedDx += deltaX;

      if (Math.abs(this.accumulatedDx) >= 1.0) {
        const step = Math.trunc(this.accumulatedDx);
        this.accumulatedDx -= step;
        if (typeof window !== 'undefined' && window.mascotAPI && window.mascotAPI.moveBy) {
          window.mascotAPI.moveBy(step, 0);
          this.windowBounds.x += step;
        }
      }

      if (this.windowBounds.x <= minX && this.walkDirection < 0) {
        this.state = 'TURNING';
        this.walkDirection = 1;
        this.timer = 0;
      } else if (this.windowBounds.x >= maxX && this.walkDirection > 0) {
        this.state = 'TURNING';
        this.walkDirection = -1;
        this.timer = 0;
      } else if (this.timer >= this.walkDuration) {
        this.state = 'STATIONARY';
        this.timer = 0;
        this.restDuration = 8.0 + Math.random() * 8.0;
        this.targetRotationY = 0.0;
      }
    } else if (this.state === 'TURNING') {
      // Menghadap arah baru sebelum mulai melangkah
      this.targetRotationY = this.walkDirection > 0 ? 0.80 : -0.80;
      if (this.timer >= 1.0) {
        this.state = 'WALKING';
        this.timer = 0;
        this.walkDuration = 5.0 + Math.random() * 5.0;
      }
    } else { // STATIONARY
      this.targetRotationY = 0.0;
      if (this.timer >= this.restDuration) {
        this.state = 'WALKING';
        this.timer = 0;
        this.walkDuration = 6.0 + Math.random() * 5.0;
        if (this.windowBounds.x <= minX + 50) {
          this.walkDirection = 1;
        } else if (this.windowBounds.x >= maxX - 50) {
          this.walkDirection = -1;
        } else {
          this.walkDirection = Math.random() < 0.5 ? -1 : 1;
        }
      }
    }

    this.currentRotationY = THREE.MathUtils.lerp(this.currentRotationY, this.targetRotationY, 0.06);

    return {
      isWalking: this.state === 'WALKING',
      rotationY: this.currentRotationY,
    };
  }
}

// Menggabungkan offset gerakan berbicara dengan offset idle & direct bone secara aditif.
function combineOffsets(a, b) {
  const out = {};
  const keys = new Set([...Object.keys(a || {}), ...Object.keys(b || {})]);
  for (const k of keys) {
    const av = (a && a[k]) || { x: 0, y: 0, z: 0 };
    const bv = (b && b[k]) || { x: 0, y: 0, z: 0 };
    out[k] = { x: av.x + bv.x, y: av.y + bv.y, z: av.z + bv.z };
  }
  return out;
}

function scaleOffsets(offsets, scale) {
  if (scale === 1.0 || !offsets) return offsets;
  const out = {};
  for (const k in offsets) {
    out[k] = { x: offsets[k].x * scale, y: offsets[k].y * scale, z: offsets[k].z * scale };
  }
  return out;
}

export {
  POSES,
  DirectBoneController,
  ProceduralMotionController,
  IdleMotionController,
  DesktopRoamingController,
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
};
