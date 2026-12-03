/**
 * Mooie Desktop Mascot - Tauri v2 IPC Bridge
 *
 * Meniru kontrak `window.mascotAPI` milik Electron `preload.js` secara 100% kompatibel
 * saat dijalankan di dalam Tauri v2 (`withGlobalTauri: true`).
 * Jika dijalankan di Electron, `window.mascotAPI` sudah tersedia dari preload.js
 * sehingga file ini otomatis menjadi no-op.
 */
(function initTauriMascotBridge() {
  if (typeof window === 'undefined') return;
  if (window.mascotAPI) return;

  const tauri = window.__TAURI__;
  if (!tauri || !tauri.core || typeof tauri.core.invoke !== 'function') return;

  const invoke = tauri.core.invoke;
  const listen = tauri.event && typeof tauri.event.listen === 'function'
    ? tauri.event.listen
    : null;

  window.mascotAPI = {
    close: () => {
      invoke('close_window').catch(() => {});
    },

    setSize: (width, height) => {
      return invoke('set_size', { width: Number(width), height: Number(height) });
    },

    setSleeping: (asleep) => {
      invoke('set_sleeping', { asleep: !!asleep }).catch(() => {});
    },

    getSize: () => {
      return invoke('get_size');
    },

    moveBy: (dx, dy) => {
      invoke('move_by', { dx: Number(dx), dy: Number(dy) }).catch(() => {});
    },

    getDisplays: () => {
      return invoke('get_displays');
    },

    getBounds: () => {
      return invoke('get_bounds');
    },

    setPosition: (x, y) => {
      invoke('set_position', { x: Number(x), y: Number(y) }).catch(() => {});
    },

    onToggleRoamingShortcut: (callback) => {
      if (!listen || typeof callback !== 'function') return;
      listen('window:toggle-roaming-shortcut', () => {
        callback();
      }).catch(() => {});
    },

    toggleClickThrough: () => {
      return invoke('toggle_click_through');
    },

    setClickThrough: (enable) => {
      return invoke('set_click_through', { enable: !!enable });
    },

    getClickThrough: () => {
      return invoke('get_click_through');
    },

    onClickThroughChanged: (callback) => {
      if (!listen || typeof callback !== 'function') return;
      listen('window:click-through-changed', (event) => {
        callback(event && event.payload ? event.payload : { enabled: false });
      }).catch(() => {});
    }
  };
})();
