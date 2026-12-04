/**
 * test_motion_system.js
 * Unit test komprehensif untuk sistem motion matematika prosedural Three-VRM 1.0 Mooie AI.
 * Menguji Desktop Pet (desktop_pet/renderer.js) dan Web Lokal (index.html).
 */

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const { pathToFileURL } = require('url');

const REPO_ROOT = path.resolve(__dirname, '..');

async function runTests() {
  console.log('--- STARTING COMPREHENSIVE MOTION TESTS (DESKTOP PET & WEB PARITY) ---');

  // Load Three.js ES Module (persis seperti yang digunakan di Desktop Pet)
  const threePath = path.join(REPO_ROOT, 'desktop_pet', 'node_modules', 'three', 'build', 'three.module.js');
  const THREE = await import(pathToFileURL(threePath).href);

  const rendererCode = fs.readFileSync(path.join(REPO_ROOT, 'desktop_pet', 'js', 'motion_controllers.js'), 'utf8');
  const indexHtmlCode = fs.readFileSync(path.join(REPO_ROOT, 'web', 'motion_controllers.js'), 'utf8');

  // =========================================================================
  // SUITE 1: DESKTOP PET (renderer.js)
  // =========================================================================
  console.log('\n[SUITE 1: DESKTOP PET (renderer.js)]');

  const rSliceStart = rendererCode.indexOf('class ProceduralMotionController');
  const rSliceEnd = rendererCode.indexOf('class IdleMotionController');
  const rClassAndLimits = rendererCode.slice(rSliceStart, rSliceEnd);

  const rEvalScript = `
const damp = (c, t, r, dt) => c + (t - c) * (1 - Math.exp(-r * Math.max(0, dt)));
${rClassAndLimits}
exports.ProceduralMotionController = ProceduralMotionController;
exports.ARM_UPPER_LIMIT = ARM_UPPER_LIMIT;
exports.ARM_LOWER_LIMIT = ARM_LOWER_LIMIT;
exports.LEG_UPPER_LIMIT = LEG_UPPER_LIMIT;
exports.LEG_LOWER_LIMIT = LEG_LOWER_LIMIT;
exports.FOOT_LIMIT = FOOT_LIMIT;
exports.HAND_LIMIT = HAND_LIMIT;
exports.applyBoneLimits = applyBoneLimits;
`;

  const rMod = {};
  new Function('exports', 'THREE', rEvalScript)(rMod, THREE);

  const {
    ProceduralMotionController: R_PMC,
    ARM_UPPER_LIMIT: R_AUL,
    ARM_LOWER_LIMIT: R_ALL,
    LEG_UPPER_LIMIT: R_LUL,
    LEG_LOWER_LIMIT: R_LLL,
    FOOT_LIMIT: R_FL,
    applyBoneLimits: rApplyBoneLimits
  } = rMod;

  // Test 1: ARM_UPPER_LIMIT harus memadai (>= 2.40 rad)
  assert.ok(R_AUL >= 2.40, 'ARM_UPPER_LIMIT harus >= 2.40 agar tidak memotong gerakan greeting/yay');
  assert.ok(R_ALL >= 2.40, 'ARM_LOWER_LIMIT harus >= 2.40 agar siku dapat ditekuk penuh');
  console.log('✔ Test 1 PASSED: Desktop Pet ARM Limits memadai (Upper: ' + R_AUL + ', Lower: ' + R_ALL + ')');

  // Test 2: Inisialisasi controller
  const rController = new R_PMC();
  assert.strictEqual(rController.currentMotion, 'talk');
  console.log('✔ Test 2 PASSED: Initial motion is talk');

  // Test 3: Pengujian semua 19 motion tags di Desktop Pet (termasuk sad, angry, hide_face)
  const allMotions = [
    'greeting', 'wave', 'yay', 'thinking', 'explain', 'embarrassed',
    'determined', 'hold_hands', 'surprised', 'manja', 'pout', 'shy',
    'excited', 'playful', 'awkward', 'talk'
  ];
  const desktopMotions = [...allMotions, 'sad', 'angry', 'hide_face'];

  desktopMotions.forEach((m) => {
    rController.setMotion(m);
    assert.strictEqual(rController.currentMotion, m);
    const offsets = rController.update(0.1, 1.0, true, 0.2);
    assert.ok(offsets, `Offsets for ${m} must exist`);
    assert.ok(offsets.head, `Head offset for ${m} must exist`);
    assert.ok(offsets.rightUpperArm, `rightUpperArm offset for ${m} must exist`);
    assert.ok(offsets.rightLowerArm, `rightLowerArm offset for ${m} must exist`);
    const trOffsets = rController.getTransientMotionOffsets(m, 1.0, 1.0);
    assert.ok(trOffsets && trOffsets.head, `Transient offsets for ${m} must compute cleanly`);
  });
  console.log('✔ Test 3 PASSED: All 19 motion tags verified & updated cleanly on Desktop Pet');

  // Test 4: Verifikasi khusus Matematika Pose 'greeting'
  rController.setMotion('greeting');
  const rGreetingOffsets = rController.getTransientMotionOffsets('greeting', 1.0, 1.0);
  const baseRightArmZ = 1.35;
  const totalRightArmZ = baseRightArmZ + rGreetingOffsets.rightUpperArm.z;
  assert.ok(totalRightArmZ < 0, `Greeting rightUpperArm total Z harus < 0 (terangkat tinggi). Aktual: ${totalRightArmZ.toFixed(2)}`);
  assert.ok(rGreetingOffsets.rightLowerArm.y > 1.0, `Greeting rightLowerArm.y harus > 1.0. Aktual: ${rGreetingOffsets.rightLowerArm.y.toFixed(2)}`);
  assert.ok(rGreetingOffsets.rightLowerArm.z < -1.0, `Greeting rightLowerArm.z harus < -1.0 (siku menekuk tajam ke atas pelipis/kepala). Aktual: ${rGreetingOffsets.rightLowerArm.z.toFixed(2)}`);
  assert.ok(Math.abs(rGreetingOffsets.leftUpperArm.z) < 0.2, 'Lengan kiri harus rileks di samping paha');
  console.log(`✔ Test 4 PASSED: Greeting pose math validated (Total RightArm Z: ${totalRightArmZ.toFixed(2)} rad, Forearm Y: ${rGreetingOffsets.rightLowerArm.y.toFixed(2)} rad, Forearm Z: ${rGreetingOffsets.rightLowerArm.z.toFixed(2)} rad)`);

  // Test 5: Verifikasi khusus Pose 'yay'
  rController.setMotion('yay');
  const rYayOffsets = rController.getTransientMotionOffsets('yay', 1.0, 1.0);
  const totalR_Z = baseRightArmZ + rYayOffsets.rightUpperArm.z;
  const totalL_Z = -1.35 + rYayOffsets.leftUpperArm.z;
  assert.ok(totalR_Z < 0, `Yay right arm harus terangkat ke atas. Aktual: ${totalR_Z.toFixed(2)}`);
  assert.ok(totalL_Z > 0, `Yay left arm harus terangkat ke atas. Aktual: ${totalL_Z.toFixed(2)}`);
  console.log(`✔ Test 5 PASSED: Yay pose math validated (Right Z: ${totalR_Z.toFixed(2)}, Left Z: ${totalL_Z.toFixed(2)})`);

  // Test 6: Verifikasi 5 fase Organic Conversational Layer
  for (let p = 0; p < 5; p++) {
    const pOffsets = rController.getPhaseOffsets(p, 1.0, 1.0, 0.2);
    assert.ok(pOffsets.rightLowerArm.y >= 0, `Phase ${p} right forearm Y harus >= 0`);
    assert.ok(pOffsets.leftLowerArm.y <= 0, `Phase ${p} left forearm Y harus <= 0`);
    assert.ok(!isNaN(pOffsets.rightUpperArm.z), `Phase ${p} rightUpperArm.z tidak boleh NaN`);
  }
  console.log('✔ Test 6 PASSED: All 5 Organic Conversational Phases use proper Y-axis elbow flexion');

  // Test 7: Transient Gesture Envelope Transition
  rController.setMotion('wave');
  rController.gestureTime = 0.1;
  rController.speakingTime = 0.1;
  const envAttack = rController.calculateGestureEnvelope();
  assert.ok(envAttack > 0.0 && envAttack < 1.0, 'Attack envelope harus naik');

  rController.gestureTime = 1.5;
  rController.speakingTime = 1.5;
  const envHold = rController.calculateGestureEnvelope();
  assert.strictEqual(envHold, 1.0, 'Hold envelope harus bernilai 1.0');

  rController.gestureTime = 3.5;
  rController.speakingTime = 3.5;
  const envDecay = rController.calculateGestureEnvelope();
  assert.ok(envDecay < 1.0 && envDecay > 0.0, 'Decay envelope harus meluruh');

  rController.gestureTime = 6.0;
  rController.speakingTime = 6.0;
  const envSettled = rController.calculateGestureEnvelope();
  assert.strictEqual(envSettled, 0.0, 'Settled envelope harus bernilai 0.0');
  console.log('✔ Test 7 PASSED: Transient Gesture Envelope verified');

  // =========================================================================
  // SUITE 2: WEB FRONTEND (index.html) PARITY TESTS
  // =========================================================================
  console.log('\n[SUITE 2: WEB FRONTEND (index.html) PARITY]');

  // Ekstrak blok motion controller dari index.html
  const wSliceStart = indexHtmlCode.indexOf('class ProceduralMotionController');
  const wSliceEnd = indexHtmlCode.indexOf('class IdleMotionController');
  assert.ok(wSliceStart !== -1, 'index.html harus memuat class ProceduralMotionController');
  assert.ok(wSliceEnd !== -1, 'index.html harus memuat class IdleMotionController');

  const wClassAndLimits = indexHtmlCode.slice(wSliceStart, wSliceEnd);

  const wEvalScript = `
const damp = (c, t, r, dt) => c + (t - c) * (1 - Math.exp(-r * Math.max(0, dt)));
${wClassAndLimits}
exports.ProceduralMotionController = ProceduralMotionController;
exports.ARM_UPPER_LIMIT = ARM_UPPER_LIMIT;
exports.ARM_LOWER_LIMIT = ARM_LOWER_LIMIT;
exports.applyBoneLimits = applyBoneLimits;
`;

  const wMod = {};
  new Function('exports', 'THREE', wEvalScript)(wMod, THREE);

  const {
    ProceduralMotionController: W_PMC,
    ARM_UPPER_LIMIT: W_AUL,
    ARM_LOWER_LIMIT: W_ALL,
    applyBoneLimits: wApplyBoneLimits
  } = wMod;

  // Test 8: Validasi ARM limits di index.html
  assert.strictEqual(W_AUL, R_AUL, 'ARM_UPPER_LIMIT di index.html harus identik dengan renderer.js');
  assert.strictEqual(W_ALL, R_ALL, 'ARM_LOWER_LIMIT di index.html harus identik dengan renderer.js');
  console.log(`✔ Test 8 PASSED: Web ARM Limits match Desktop Pet (${W_AUL} rad / ${W_ALL} rad)`);

  // Test 9: Validasi semua 16 motion di index.html
  const wController = new W_PMC();
  allMotions.forEach((m) => {
    wController.setMotion(m);
    assert.strictEqual(wController.currentMotion, m);
    const offsets = wController.update(0.1, 1.0, true, 0.2);
    assert.ok(offsets.head, `Web: Head offset for ${m} must exist`);
    assert.ok(offsets.rightUpperArm, `Web: rightUpperArm offset for ${m} must exist`);
    assert.ok(offsets.rightLowerArm, `Web: rightLowerArm offset for ${m} must exist`);
  });
  console.log('✔ Test 9 PASSED: All 16 motion tags verified & updated cleanly on Web');

  // Test 10: Validasi Greeting pose math di Web
  wController.setMotion('greeting');
  const wGreetingOffsets = wController.getTransientMotionOffsets('greeting', 1.0, 1.0);
  const wTotalRightArmZ = baseRightArmZ + wGreetingOffsets.rightUpperArm.z;
  assert.ok(wTotalRightArmZ < 0, `Web greeting right arm total Z < 0. Aktual: ${wTotalRightArmZ.toFixed(2)}`);
  assert.ok(wGreetingOffsets.rightLowerArm.y > 1.0, `Web greeting right lower arm Y > 1.0. Aktual: ${wGreetingOffsets.rightLowerArm.y.toFixed(2)}`);
  assert.ok(wGreetingOffsets.rightLowerArm.z < -1.0, `Web greeting right lower arm Z < -1.0 (siku menekuk ke atas pelipis/kepala). Aktual: ${wGreetingOffsets.rightLowerArm.z.toFixed(2)}`);
  console.log(`✔ Test 10 PASSED: Web Greeting pose math validated (Total RightArm Z: ${wTotalRightArmZ.toFixed(2)} rad, Forearm Y: ${wGreetingOffsets.rightLowerArm.y.toFixed(2)} rad, Forearm Z: ${wGreetingOffsets.rightLowerArm.z.toFixed(2)} rad)`);

  // Test 11: DirectBoneController di index.html
  const wDbStart = indexHtmlCode.indexOf('const ALL_SUPPORTED_BONES');
  assert.ok(wDbStart !== -1, 'index.html harus memuat ALL_SUPPORTED_BONES sebelum DirectBoneController');
  assert.ok(indexHtmlCode.indexOf('class DirectBoneController') !== -1, 'index.html harus memuat class DirectBoneController');

  const wDbScript = `
${indexHtmlCode.slice(wDbStart, indexHtmlCode.indexOf('class ProceduralMotionController'))}
${wClassAndLimits}
exports.DirectBoneController = DirectBoneController;
`;
  const wDbMod = {};
  new Function('exports', 'THREE', wDbScript)(wDbMod, THREE);
  const W_DBC = wDbMod.DirectBoneController;

  const directBoneCtrl = new W_DBC();
  directBoneCtrl.setBones({ rightUpperArm: { x: 0.1, y: 0.2, z: -0.5 } }, 2.0, 1.0);
  const dbOffsets = directBoneCtrl.update(0.1);
  assert.ok(dbOffsets.rightUpperArm, 'Direct bone offset for rightUpperArm must exist');
  assert.ok(Math.abs(dbOffsets.rightUpperArm.z) > 0.0, 'Direct bone offset rightUpperArm.z must be non-zero');
  console.log('✔ Test 11 PASSED: DirectBoneController functional and integrated into Web');

  // Test 12: Validasi POSES idle di index.html (bebas dari twist sumbu X lama)
  const posesMatch = indexHtmlCode.match(/const POSES = (\[[\s\S]*?\]);/);
  assert.ok(posesMatch, 'index.html harus memuat definisi const POSES');
  const posesData = eval(posesMatch[1]);
  posesData.forEach((pose, idx) => {
    assert.strictEqual(pose.leftLowerArm.x, 0, `Pose ${idx} leftLowerArm.x harus 0 (tidak ada twist)`);
    assert.strictEqual(pose.rightLowerArm.x, 0, `Pose ${idx} rightLowerArm.x harus 0 (tidak ada twist)`);
  });
  console.log('✔ Test 12 PASSED: All idle POSES in index.html use anatomical Y-axis flexion without X-axis twist');

  // Test 13: Validasi ALL_SUPPORTED_BONES di index.html
  assert.ok(indexHtmlCode.includes('ALL_SUPPORTED_BONES'), 'index.html harus memuat ALL_SUPPORTED_BONES');
  assert.ok(indexHtmlCode.includes('rightThumbDistal'), 'index.html harus mendukung rightThumbDistal');
  assert.ok(indexHtmlCode.includes('leftThumbDistal'), 'index.html harus mendukung leftThumbDistal');
  console.log('✔ Test 13 PASSED: Full bone hierarchy (ALL_SUPPORTED_BONES) verified in Web');

  // =========================================================================
  // SUITE 3: DESKTOP ROAMING & EXPANDED IDLE KINEMATICS (OPSI 2)
  // =========================================================================
  console.log('\n[SUITE 3: DESKTOP ROAMING & EXPANDED IDLE KINEMATICS (OPSI 2)]');

  // Test 14: Validasi Batas Tulang Kaki (Leg & Foot Limits)
  assert.ok(R_LUL >= 1.30, `LEG_UPPER_LIMIT harus >= 1.30 rad. Aktual: ${R_LUL}`);
  assert.ok(R_LLL >= 1.50, `LEG_LOWER_LIMIT harus >= 1.50 rad. Aktual: ${R_LLL}`);
  assert.ok(R_FL >= 0.60, `FOOT_LIMIT harus >= 0.60 rad. Aktual: ${R_FL}`);
  console.log(`✔ Test 14 PASSED: Leg & Foot Limits memadai (UpperLeg: ${R_LUL}, LowerLeg: ${R_LLL}, Foot: ${R_FL})`);

  // Test 15: Validasi Tulang Kaki di ALL_SUPPORTED_BONES (Desktop Pet & Web)
  const legBones = ['leftUpperLeg', 'rightUpperLeg', 'leftLowerLeg', 'rightLowerLeg', 'leftFoot', 'rightFoot'];
  legBones.forEach((b) => {
    assert.ok(rendererCode.includes(`'${b}'`), `renderer.js ALL_SUPPORTED_BONES harus mendukung '${b}'`);
    assert.ok(indexHtmlCode.includes(`'${b}'`), `index.html ALL_SUPPORTED_BONES harus mendukung '${b}'`);
  });
  console.log('✔ Test 15 PASSED: Full leg bone hierarchy (upperLeg, lowerLeg, foot) verified in Desktop Pet & Web');

  // Test 16: Evaluasi IdleMotionController & Siklus Langkah Berjalan (walk_cycle) & Drag Dangle
  const idleSliceStart = rendererCode.indexOf('class IdleMotionController');
  const idleSliceEnd = rendererCode.indexOf('function combineOffsets');
  assert.ok(idleSliceStart !== -1 && idleSliceEnd !== -1, 'motion_controllers.js harus memuat IdleMotionController & combineOffsets');
  const idleEvalScript = `
const damp = (c, t, r, dt) => c + (t - c) * (1 - Math.exp(-r * Math.max(0, dt)));
${rClassAndLimits}
${rendererCode.slice(idleSliceStart, idleSliceEnd)}
exports.IdleMotionController = IdleMotionController;
exports.DesktopRoamingController = DesktopRoamingController;
`;
  const idleMod = {};
  new Function('exports', 'THREE', idleEvalScript)(idleMod, THREE);
  const R_IMC = idleMod.IdleMotionController;
  const R_DRC = idleMod.DesktopRoamingController;

  const idleCtrl = new R_IMC();
  // Uji mode berjalan: isWalking = true
  const walkOffsets = idleCtrl.update(0.1, 1.0, false, false, true);
  assert.ok(walkOffsets.leftUpperLeg, 'walk_cycle must produce leftUpperLeg offsets');
  assert.ok(walkOffsets.rightUpperLeg, 'walk_cycle must produce rightUpperLeg offsets');
  assert.ok(walkOffsets.hips, 'walk_cycle must produce hips bobbing');
  assert.ok(walkOffsets.rightUpperArm, 'walk_cycle must produce counter-arm swing');
  console.log('✔ Test 16 PASSED: Procedural walk_cycle kinematics validated (leg swing, counter-arm, hips bobbing)');

  // Test 17: Evaluasi Drag Dangle & DesktopRoamingController Interruption
  const dragOffsets = idleCtrl.update(0.1, 1.0, false, true, false);
  assert.ok(dragOffsets.leftLowerLeg.x > 0, 'dragged_dangle must bend knees');
  assert.ok(dragOffsets.leftUpperArm.z > 0, 'dragged_dangle must raise arms');

  const roamingCtrl = new R_DRC();
  assert.strictEqual(roamingCtrl.enabled, true, 'Roaming should be enabled by default');
  assert.strictEqual(roamingCtrl.walkDirection, -1, 'Initial walk direction should be -1 (towards screen center from right corner)');

  // Uji keselarasan vektor rotasi tubuh saat melangkah (anti-moonwalk parity)
  roamingCtrl.state = 'WALKING';
  roamingCtrl.walkDirection = 1; // Melangkah ke kanan (+X)
  roamingCtrl.update(0.1, 1.0, false, false, false);
  assert.ok(roamingCtrl.targetRotationY > 0, `Melangkah ke kanan (+1) harus merotasi tubuh ke kanan (> 0 rad). Aktual: ${roamingCtrl.targetRotationY}`);

  roamingCtrl.walkDirection = -1; // Melangkah ke kiri (-X)
  roamingCtrl.update(0.1, 1.0, false, false, false);
  assert.ok(roamingCtrl.targetRotationY < 0, `Melangkah ke kiri (-1) harus merotasi tubuh ke kiri (< 0 rad). Aktual: ${roamingCtrl.targetRotationY}`);

  // Uji interupsi bicara: saat speaking = true, roaming harus menghentikan langkah
  const speakInterrupt = roamingCtrl.update(0.1, 1.0, true, false, false);
  assert.strictEqual(speakInterrupt.isWalking, false, 'Speaking must immediately stop walking');
  assert.strictEqual(roamingCtrl.state, 'STATIONARY', 'State must return to STATIONARY when speaking');
  assert.strictEqual(roamingCtrl.targetRotationY, 0.0, 'Speaking must rotate avatar to face user directly (0 rad)');

  // Uji toggle roaming
  const toggledOff = roamingCtrl.toggle();
  assert.strictEqual(toggledOff, false, 'Toggle should disable roaming');
  const toggledOn = roamingCtrl.toggle();
  assert.strictEqual(toggledOn, true, 'Toggle should re-enable roaming');
  console.log('✔ Test 17 PASSED: Desktop Roaming controller, rotation vector parity (anti-moonwalk) & vocal interruption validated');

  // =========================================================================
  // SUITE 4: STATIC CONTROLLER INSTANTIATION & MODULE REGRESSION CHECKS
  // =========================================================================
  console.log('\n[SUITE 4: STATIC CONTROLLER INSTANTIATION & IMPORT AUDIT]');

  const desktopRendererSrc = fs.readFileSync(path.join(REPO_ROOT, 'desktop_pet', 'renderer.js'), 'utf8');
  const webAppSrc = fs.readFileSync(path.join(REPO_ROOT, 'web', 'app.js'), 'utf8');

  function assertControllersWired(label, source, expectedControllers) {
    const importMatch = source.match(/import\s*\{([^}]+)\}\s*from\s*['"]\.\/(?:js\/)?motion_controllers\.js['"]\s*;/);
    assert.ok(importMatch, `${label} harus mengimpor kontroler dari motion_controllers.js`);
    const importedNames = importMatch[1]
      .split(',')
      .map((s) => s.trim().split(/\s+as\s+/)[0].trim())
      .filter(Boolean);

    for (const { className, varName } of expectedControllers) {
      assert.ok(
        importedNames.includes(className),
        `${label} harus mengimpor ${className}`
      );
      const declRegex = new RegExp(`\\b(?:const|let|var)\\s+${varName}\\s*=\\s*new\\s+${className}\\s*\\(`);
      assert.ok(
        declRegex.test(source),
        `${label} harus mendeklarasikan & menginstansiasi '${varName} = new ${className}(...)'`
      );
      const usageRegex = new RegExp(`\\b${varName}\\.`);
      assert.ok(
        usageRegex.test(source),
        `${label} harus menggunakan '${varName}' di loop/handler`
      );
    }

    // Pastikan setiap identifier *Controller yang dipakai punya deklarasi const/let/var
    const usedControllerVars = new Set(
      [...source.matchAll(/\b([a-z][A-Za-z0-9_]*Controller)\s*\./g)].map((m) => m[1])
    );
    for (const ctrlVar of usedControllerVars) {
      const anyDeclRegex = new RegExp(`\\b(?:const|let|var)\\s+${ctrlVar}\\s*=`);
      assert.ok(
        anyDeclRegex.test(source),
        `${label} mereferensikan '${ctrlVar}' tanpa deklarasi!`
      );
    }
  }

  // Test 18: Verifikasi semua controller diimpor & diinstansiasi di desktop_pet/renderer.js dan web/app.js
  assertControllersWired('desktop_pet/renderer.js', desktopRendererSrc, [
    { className: 'IdleMotionController', varName: 'idleController' },
    { className: 'ProceduralMotionController', varName: 'motionController' },
    { className: 'DirectBoneController', varName: 'directBoneController' },
    { className: 'DesktopRoamingController', varName: 'roamingController' },
  ]);
  assertControllersWired('web/app.js', webAppSrc, [
    { className: 'IdleMotionController', varName: 'idleController' },
    { className: 'ProceduralMotionController', varName: 'motionController' },
    { className: 'DirectBoneController', varName: 'directBoneController' },
  ]);
  // Pastikan file modul motion_controllers.js tidak meninggalkan instansiasi liar
  assert.ok(
    !/new\s+(?:IdleMotionController|ProceduralMotionController|DirectBoneController|DesktopRoamingController)\s*\(/.test(rendererCode),
    'desktop_pet/js/motion_controllers.js tidak boleh menyimpan instance controller liar di module scope'
  );
  assert.ok(
    !/new\s+(?:IdleMotionController|ProceduralMotionController|DirectBoneController)\s*\(/.test(indexHtmlCode),
    'web/motion_controllers.js tidak boleh menyimpan instance controller liar di module scope'
  );
  console.log('✔ Test 18 PASSED: All imported controllers instantiated & declared in desktop_pet/renderer.js and web/app.js');

  // Test 19: Verifikasi deklarasi sleepBed & sleepPlacement serta semua simbol impor relatif
  assert.ok(/\bconst\s+sleepBed\s*=\s*createSleepBed\s*\(/.test(desktopRendererSrc), 'desktop_pet/renderer.js harus mendeklarasikan sleepBed');
  assert.ok(/\bconst\s+sleepPlacement\s*=\s*\{/.test(desktopRendererSrc), 'desktop_pet/renderer.js harus mendeklarasikan sleepPlacement');

  function assertRelativeExportsExist(entryRelPath) {
    const entryAbs = path.join(REPO_ROOT, entryRelPath);
    const entryDir = path.dirname(entryAbs);
    const src = fs.readFileSync(entryAbs, 'utf8');
    for (const m of src.matchAll(/import\s*\{([^}]+)\}\s*from\s*['"](\.[^'"]+)['"]\s*;/g)) {
      const targetPath = path.resolve(entryDir, m[2]);
      assert.ok(fs.existsSync(targetPath), `${entryRelPath}: target import '${m[2]}' tidak ditemukan`);
      const targetSrc = fs.readFileSync(targetPath, 'utf8');
      const names = m[1]
        .split(',')
        .map((s) => s.trim().split(/\s+as\s+/)[0].trim())
        .filter(Boolean);
      for (const name of names) {
        const exported =
          new RegExp(`export\\s+(?:const|let|var|function|class)\\s+${name}\\b`).test(targetSrc) ||
          new RegExp(`export\\s*\\{[\\s\\S]*?\\b${name}\\b[\\s\\S]*?\\}`).test(targetSrc);
        assert.ok(exported, `${entryRelPath}: simbol '${name}' tidak diekspor oleh '${m[2]}'`);
      }
    }
  }
  assertRelativeExportsExist(path.join('desktop_pet', 'renderer.js'));
  assertRelativeExportsExist(path.join('web', 'app.js'));
  console.log('✔ Test 19 PASSED: All relative ES module imports & sleep bindings verified in Desktop Pet and Web');

  // Test 20: Regression check — Prototype Pollution guard in DirectBoneController (Web & Desktop Pet)
  const rDbStart = rendererCode.indexOf('const ALL_SUPPORTED_BONES');
  assert.ok(rDbStart !== -1, 'desktop_pet motion_controllers.js harus memuat ALL_SUPPORTED_BONES sebelum DirectBoneController');
  const rDbScript = `
${rendererCode.slice(rDbStart, rendererCode.indexOf('class ProceduralMotionController'))}
${rClassAndLimits}
exports.DirectBoneController = DirectBoneController;
`;
  const rDbMod = {};
  new Function('exports', 'THREE', rDbScript)(rDbMod, THREE);
  const R_DBC = rDbMod.DirectBoneController;

  for (const [label, DBC] of [['Web', W_DBC], ['Desktop Pet', R_DBC]]) {
    const ctrl = new DBC();
    assert.strictEqual(Object.getPrototypeOf(ctrl.targets), null, `${label}: targets must use null-prototype dictionary`);
    assert.strictEqual(Object.getPrototypeOf(ctrl.current), null, `${label}: current must use null-prototype dictionary`);

    const maliciousPayload = JSON.parse('{"__proto__":{"x":9},"constructor":{"y":9},"prototype":{"z":9},"invalidBone":{"x":1},"head":{"x":0.25,"y":0,"z":0}}');
    ctrl.setBones(maliciousPayload, 2.0, 1.0);
    const offsets = ctrl.update(0.1);

    assert.strictEqual(({}).x, undefined, `${label}: Object.prototype.x must NOT be polluted`);
    assert.strictEqual(({}).y, undefined, `${label}: Object.prototype.y must NOT be polluted`);
    assert.strictEqual(({}).z, undefined, `${label}: Object.prototype.z must NOT be polluted`);
    assert.strictEqual(Object.prototype.x, undefined, `${label}: Object.prototype.x must remain undefined`);
    assert.strictEqual(Object.y, undefined, `${label}: Object.y must remain undefined`);
    assert.strictEqual(ctrl.activeBones.has('__proto__'), false, `${label}: __proto__ must be rejected`);
    assert.strictEqual(ctrl.activeBones.has('constructor'), false, `${label}: constructor must be rejected`);
    assert.strictEqual(ctrl.activeBones.has('prototype'), false, `${label}: prototype must be rejected`);
    assert.strictEqual(ctrl.activeBones.has('invalidBone'), false, `${label}: unknown bone must be rejected`);
    assert.strictEqual(ctrl.activeBones.has('head'), true, `${label}: valid bone 'head' must still be accepted`);
    assert.ok(offsets.head && Math.abs(offsets.head.x) > 0, `${label}: valid bone 'head' must animate`);
  }
  console.log('✔ Test 20 PASSED: Prototype pollution blocked in DirectBoneController.setBones (Web & Desktop Pet)');

  console.log('\n=========================================================');
  console.log('🎉 ALL 20 UNIT TESTS PASSED SUCCESSFULLY! (100% PARITY) 🎉');
  console.log('=========================================================');
}

runTests().catch((err) => {
  console.error('❌ TEST FAILED:', err);
  process.exit(1);
});
