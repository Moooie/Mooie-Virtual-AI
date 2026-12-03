/**
 * 3-Point Adaptive Anime Lighting untuk Desktop Pet (Siang / Golden Hour / Malam / Fajar).
 */

import * as THREE from 'three';

const LIGHT_GAIN = 0.72;

export function setupAdaptiveLighting(scene) {
  const light = new THREE.DirectionalLight(0xffffff, 1.8 * LIGHT_GAIN);
  light.position.set(1.2, 1.6, 1.4).normalize();
  scene.add(light);

  const fillLight = new THREE.DirectionalLight(0xdfe8ff, 0.35 * LIGHT_GAIN);
  fillLight.position.set(-1.5, 0.4, 1.0).normalize();
  scene.add(fillLight);

  const rimLight = new THREE.DirectionalLight(0xfff1dd, 0.45 * LIGHT_GAIN);
  rimLight.position.set(0.0, 1.0, -1.5).normalize();
  scene.add(rimLight);

  const ambientLight = new THREE.AmbientLight(0xffffff, 0.75 * LIGHT_GAIN);
  scene.add(ambientLight);

  function updateAdaptiveLighting() {
    const now = new Date();
    const hours = now.getHours() + now.getMinutes() / 60;

    if (hours >= 7 && hours < 16.5) {
      // Siang Hari
      light.color.setHex(0xffffff);
      light.intensity = 1.8 * LIGHT_GAIN;
      fillLight.color.setHex(0xdfe8ff);
      fillLight.intensity = 0.35 * LIGHT_GAIN;
      rimLight.color.setHex(0xfff1dd);
      rimLight.intensity = 0.45 * LIGHT_GAIN;
      ambientLight.color.setHex(0xffffff);
      ambientLight.intensity = 0.75 * LIGHT_GAIN;
    } else if (hours >= 16.5 && hours < 18.75) {
      // Sore / Golden Hour
      light.color.setHex(0xffb870);
      light.intensity = 1.85 * LIGHT_GAIN;
      fillLight.color.setHex(0xffd9c4);
      fillLight.intensity = 0.38 * LIGHT_GAIN;
      rimLight.color.setHex(0xffc480);
      rimLight.intensity = 0.5 * LIGHT_GAIN;
      ambientLight.color.setHex(0xffd5b0);
      ambientLight.intensity = 0.72 * LIGHT_GAIN;
    } else if (hours >= 18.75 || hours < 5.0) {
      // Malam Hari
      light.color.setHex(0xffe6c2);
      light.intensity = 1.65 * LIGHT_GAIN;
      fillLight.color.setHex(0xc8d2f0);
      fillLight.intensity = 0.4 * LIGHT_GAIN;
      rimLight.color.setHex(0xffd9a8);
      rimLight.intensity = 0.5 * LIGHT_GAIN;
      ambientLight.color.setHex(0x9ca6c4);
      ambientLight.intensity = 0.78 * LIGHT_GAIN;
    } else {
      // Fajar / Pagi
      light.color.setHex(0xffd9e6);
      light.intensity = 1.75 * LIGHT_GAIN;
      fillLight.color.setHex(0xd8e0ff);
      fillLight.intensity = 0.38 * LIGHT_GAIN;
      rimLight.color.setHex(0xffe0ea);
      rimLight.intensity = 0.48 * LIGHT_GAIN;
      ambientLight.color.setHex(0xa8b0c8);
      ambientLight.intensity = 0.75 * LIGHT_GAIN;
    }
  }

  updateAdaptiveLighting();
  setInterval(updateAdaptiveLighting, 60000);

  return { light, fillLight, rimLight, ambientLight, updateAdaptiveLighting };
}
