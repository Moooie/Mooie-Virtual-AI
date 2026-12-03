/**
 * Mooie Desktop Mascot - Preload Script
 * 
 * Mengekspos API terbatas dan aman ke renderer process via contextBridge.
 * Mencegah akses langsung ke require, process, atau ipcRenderer.
 */

const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('mascotAPI', {
  /**
   * Menutup jendela mascot
   */
  close: () => {
    ipcRenderer.send('window:close');
  },

  /**
   * Mengubah ukuran jendela secara proporsional
   * @param {number} width 
   * @param {number} height 
   */
  setSize: (width, height) => {
    return ipcRenderer.invoke('window:set-size', { width, height });
  },

  /**
   * Kabari main process bahwa Mooie sedang tidur (mengunci shortcut aksi).
   */
  setSleeping: (asleep) => {
    ipcRenderer.send('sleep:set-state', !!asleep);
  },

  /**
   * Mengambil ukuran jendela terkini
   */
  getSize: () => {
    return ipcRenderer.invoke('window:get-size');
  },

  /**
   * Menggeser posisi jendela secara relatif
   * @param {number} dx 
   * @param {number} dy 
   */
  moveBy: (dx, dy) => {
    ipcRenderer.send('window:move-by', { dx, dy });
  },

  /**
   * Mendapatkan daftar monitor yang terhubung
   */
  getDisplays: () => {
    return ipcRenderer.invoke('window:get-displays');
  },

  /**
   * Mengambil posisi & ukuran jendela terkini di desktop
   */
  getBounds: () => {
    return ipcRenderer.invoke('window:get-bounds');
  },

  /**
   * Menetapkan posisi absolut jendela
   * @param {number} x
   * @param {number} y
   */
  setPosition: (x, y) => {
    ipcRenderer.send('window:set-position', { x, y });
  },

  /**
   * Menerima event shortcut toggle roaming dari Electron (Ctrl+Alt+W)
   * @param {function} callback
   */
  onToggleRoamingShortcut: (callback) => {
    ipcRenderer.on('window:toggle-roaming-shortcut', () => {
      if (typeof callback === 'function') callback();
    });
  },

  /**
   * Toggle mode tembus pandang (Click-Through)
   */
  toggleClickThrough: () => {
    return ipcRenderer.invoke('window:toggle-click-through');
  },

  /**
   * Set status mode tembus pandang secara spesifik
   * @param {boolean} enable
   */
  setClickThrough: (enable) => {
    return ipcRenderer.invoke('window:set-click-through', enable);
  },

  /**
   * Mengambil status mode tembus pandang saat ini
   */
  getClickThrough: () => {
    return ipcRenderer.invoke('window:get-click-through');
  },

  /**
   * Menerima notifikasi perubahan status mode tembus pandang
   * @param {function} callback
   */
  onClickThroughChanged: (callback) => {
    ipcRenderer.on('window:click-through-changed', (event, data) => {
      if (typeof callback === 'function') callback(data);
    });
  }
});
