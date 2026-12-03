/**
 * Sistem Mode Tidur Desktop Pet: kasur 3D low-poly, penempatan bounding-box,
 * pose tidur dinamis (FPS rendah 12 FPS), bintang kasur, dan partikel Zzz.
 */

import * as THREE from 'three';

export const BED_TOP = 0.42;                  // puncak matras (world Y)
export const BED_FOOT_Z = 0.30;               // ujung kasur di sisi kaki (world Z)
export const SLEEP_ROOT_TILT = -Math.PI / 2;  // rebahkan badan: +Y model -> -Z dunia
export const SLEEP_WIN_W = 420;
export const SLEEP_WIN_H = 380;

const _zzzVec = new THREE.Vector3();

export function createSleepBed(scene) {
  const frameMat = new THREE.MeshStandardMaterial({ color: 0x3f3f6b, roughness: 0.9 });
  const mattressMat = new THREE.MeshStandardMaterial({ color: 0x5b5f9e, roughness: 0.9 });
  const blanketMat = new THREE.MeshStandardMaterial({ color: 0xe8a6b8, roughness: 0.95 });
  const pillowMat = new THREE.MeshStandardMaterial({ color: 0xf2e3cf, roughness: 0.95 });
  const starMat = new THREE.MeshStandardMaterial({ color: 0xf6e6a8, roughness: 0.7 });

  const group = new THREE.Group();
  const box = (w, h, d, mat, x, y, z) => {
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat);
    mesh.position.set(x, y, z);
    group.add(mesh);
    return mesh;
  };
  box(0.95, 0.28, 1.80, frameMat, 0, 0.14, 0);
  box(0.92, 0.14, 1.75, mattressMat, 0, BED_TOP - 0.07, 0);
  box(0.90, 0.03, 1.70, blanketMat, 0, BED_TOP + 0.015, 0);
  box(0.44, 0.08, 0.24, pillowMat, 0, BED_TOP + 0.02, -0.66);
  box(0.95, 0.32, 0.06, frameMat, 0, 0.44, -0.88);

  const star = new THREE.Mesh(new THREE.OctahedronGeometry(0.055), starMat);
  star.position.set(0.30, 0.63, -0.82);
  star.rotation.z = Math.PI / 4;
  group.add(star);
  group.userData.star = star;

  group.position.set(0, 0, -0.55);
  group.visible = false;
  scene.add(group);
  return group;
}

export function measureSleepPlacement(vrm, sleepPlacement) {
  if (!vrm || !vrm.scene) return;
  const node = vrm.scene;
  const keepPos = node.position.clone();
  const keepRot = node.rotation.clone();
  node.position.set(0, 0, 0);
  node.rotation.set(0, 0, 0);
  node.updateMatrixWorld(true);
  const bounds = new THREE.Box3().setFromObject(node);
  node.position.copy(keepPos);
  node.rotation.copy(keepRot);
  node.updateMatrixWorld(true);
  if (bounds.isEmpty() || !Number.isFinite(bounds.min.z)) return;

  const backZ = Math.max(bounds.min.z, -0.18);
  sleepPlacement.rootY = BED_TOP - backZ;
  sleepPlacement.rootZ = BED_FOOT_Z - 0.10 + bounds.min.y;
  console.log(`[Tidur] Penempatan badan rootY=${sleepPlacement.rootY.toFixed(3)} rootZ=${sleepPlacement.rootZ.toFixed(3)} (backZ=${backZ.toFixed(3)})`);
}

export function sleepPoseOffsets(t, prefersReducedMotion = false) {
  const s = prefersReducedMotion ? 0.35 : 1.0;
  const deepBreath = (Math.sin(t * 0.72) * 0.72 + Math.sin(t * 1.44 - 0.6) * 0.28) * s;
  const breathLift = deepBreath + 0.35 * s;
  const pillowDrift = (Math.sin(t * 0.19) * 0.68 + Math.sin(t * 0.075 + 1.2) * 0.32) * s;
  const limbWave = Math.sin(t * 0.28 + 0.8) * s;
  const cozyShift = Math.pow(Math.max(0, Math.sin(t * 0.195 - 0.7)), 4) * s;

  return {
    hips: { x: 0, y: pillowDrift * 0.018, z: pillowDrift * 0.022 },
    spine: { x: -0.02 + deepBreath * 0.016, y: 0, z: pillowDrift * 0.015 },
    chest: { x: -0.02 + deepBreath * 0.034, y: 0, z: -pillowDrift * 0.010 },
    neck: { x: 0.04 - deepBreath * 0.010, y: pillowDrift * 0.035, z: pillowDrift * 0.020 },
    head: { x: 0.10 - deepBreath * 0.014, y: 0.06 + pillowDrift * 0.095, z: pillowDrift * 0.055 },
    leftShoulder: { x: 0, y: 0, z: breathLift * 0.022 },
    rightShoulder: { x: 0, y: 0, z: -breathLift * 0.022 },
    leftUpperLeg: { x: 0.12 + cozyShift * 0.045, y: 0, z: 0.05 + limbWave * 0.016 },
    rightUpperLeg: { x: 0.10 - cozyShift * 0.025, y: 0, z: -0.05 - limbWave * 0.014 },
    leftLowerLeg: { x: -0.08 - cozyShift * 0.065, y: 0, z: 0 },
    rightLowerLeg: { x: -0.06 + limbWave * 0.022, y: 0, z: 0 },
    leftFoot: { x: 0.06 + limbWave * 0.035, y: 0, z: 0 },
    rightFoot: { x: 0.05 - limbWave * 0.030, y: 0, z: 0 },
    leftUpperArm: { x: -0.02 + deepBreath * 0.014, y: 0, z: 0.12 + breathLift * 0.020 },
    rightUpperArm: { x: -0.02 + deepBreath * 0.014, y: 0, z: -0.12 - breathLift * 0.020 },
    leftLowerArm: { x: 0, y: -0.12 - limbWave * 0.045, z: 0 },
    rightLowerArm: { x: 0, y: 0.12 + limbWave * 0.045, z: 0 },
    leftHand: { x: limbWave * 0.04, y: 0, z: deepBreath * 0.03 },
    rightHand: { x: -limbWave * 0.04, y: 0, z: -deepBreath * 0.03 },
  };
}

export function updateSleepStar(sleepBed, time, prefersReducedMotion = false) {
  if (!sleepBed || !sleepBed.userData || !sleepBed.userData.star) return;
  const star = sleepBed.userData.star;
  star.position.y = 0.63 + Math.sin(time * 0.9) * (prefersReducedMotion ? 0.008 : 0.025);
  star.rotation.y = time * 0.45;
}

export function spawnZzz(currentVrm, camera, zzzLayer) {
  if (!currentVrm || !currentVrm.humanoid || !zzzLayer) return;
  const headBone = currentVrm.humanoid.getNormalizedBoneNode('head');
  if (!headBone) return;
  headBone.getWorldPosition(_zzzVec);
  _zzzVec.y += 0.10;
  _zzzVec.project(camera);
  const el = document.createElement('div');
  el.className = 'zzz-particle';
  el.textContent = Math.random() < 0.5 ? 'z' : 'Z';
  el.style.left = `${(_zzzVec.x * 0.5 + 0.5) * window.innerWidth}px`;
  el.style.top = `${(-_zzzVec.y * 0.5 + 0.5) * window.innerHeight}px`;
  el.addEventListener('animationend', () => el.remove());
  zzzLayer.appendChild(el);
}
