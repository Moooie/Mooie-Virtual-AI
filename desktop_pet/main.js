/**
 * Mooie Desktop Mascot - Electron Main Process
 *
 * Konfigurasi:
 * - transparent: true (True DWM transparency, no solid background box)
 * - frame: false
 * - alwaysOnTop: true (screen-saver level, di atas game & aplikasi)
 * - hasShadow: false (Mencegah bayangan DWM membentuk kotak gelap)
 * - skipTaskbar: true
 * - backgroundColor: '#00000000' (True ARGB 0-alpha)
 * - contextIsolation: true, nodeIntegration: false
 *
 * Menangani hybrid graphics (AMD iGPU + NVIDIA dGPU + virtual display adapter)
 * di laptop Windows yang sering menyebabkan GPU crash (exit_code=34).
 */

const { app, BrowserWindow, ipcMain, screen, globalShortcut, Tray, Menu, nativeImage, session } = require('electron');
const path = require('path');
const http = require('http');
const { pathToFileURL } = require('url');

function notifyGameWatcher(endpoint) {
  try {
    const req = http.get(`http://127.0.0.1:8001${endpoint}`, () => {});
    req.on('error', () => {});
  } catch (e) {}
}

function notifyAllEndpoints(endpoint) {
  notifyGameWatcher(endpoint);
  try {
    const req = http.get(`http://127.0.0.1:8000${endpoint}`, () => {});
    req.on('error', () => {});
  } catch (e) {}
}

// Cegah multiple instance
const gotTheLock = app.requestSingleInstanceLock();
if (!gotTheLock) {
  app.quit();
}

// -------------------------------------------------------------
// Flag kompatibilitas GPU & Audio untuk game berat (Genshin + OBS)
// -------------------------------------------------------------
// 1. Matikan GPU Watchdog agar Chromium tidak membunuh proses GPU (exit_code=34) saat lag/teleport
app.commandLine.appendSwitch('disable-gpu-watchdog');
// 2. Cegah limitasi crash GPU agar WebGL & transparansi tidak dimatikan permanen
app.commandLine.appendSwitch('disable-gpu-process-crash-limit');
// 3. Gunakan backend DirectX 11 stabil via ANGLE di Windows
app.commandLine.appendSwitch('use-angle', 'd3d11');
// 4. Nonaktifkan compositor GPU Chromium (hanya untuk transparansi native DWM window)
app.commandLine.appendSwitch('disable-gpu-compositing');
app.commandLine.appendSwitch('ignore-gpu-blocklist');
// 5. Izinkan autoplay audio TTS seketika tanpa gesture klik mouse
app.commandLine.appendSwitch('autoplay-policy', 'no-user-gesture-required');

let mainWindow = null;
let tray = null;

function isAutoStartEnabled() {
  try {
    return !!app.getLoginItemSettings().openAtLogin;
  } catch (e) {
    return false;
  }
}

function setAutoStart(enabled) {
  try {
    app.setLoginItemSettings({ openAtLogin: !!enabled, args: ['--autostart'] });
  } catch (e) {
    console.warn('[Tray] Gagal mengubah autostart:', e);
  }
}

function showMainWindow() {
  if (!mainWindow || mainWindow.isDestroyed()) {
    createWindow();
    return;
  }
  mainWindow.show();
}

function buildTrayMenu() {
  return Menu.buildFromTemplate([
    { label: 'Tampilkan Mooie', click: () => showMainWindow() },
    { type: 'separator' },
    {
      label: 'Mute / Unmute Mikrofon',
      click: () => notifyGameWatcher('/api/toggle_voice'),
    },
    {
      label: 'Tidurkan / Bangunkan Mooie',
      click: () => notifyGameWatcher('/api/toggle_sleep'),
    },
    {
      label: 'Jalan otomatis saat login',
      type: 'checkbox',
      checked: isAutoStartEnabled(),
      click: (item) => {
        setAutoStart(item.checked);
        if (tray) tray.setContextMenu(buildTrayMenu());
      },
    },
    { type: 'separator' },
    { label: 'Keluar', click: () => app.quit() },
  ]);
}

function createTray() {
  try {
    const icon = nativeImage.createFromPath(path.join(__dirname, 'tray.png'));
    tray = new Tray(icon.isEmpty() ? nativeImage.createEmpty() : icon);
    tray.setToolTip('Mooie Desktop Mascot');
    tray.setContextMenu(buildTrayMenu());
    tray.on('click', () => showMainWindow());
  } catch (e) {
    console.warn('[Tray] Gagal membuat tray:', e);
  }
}

const DEFAULT_WIDTH = 300;
const DEFAULT_HEIGHT = 500;

// True selama Mooie tidur: shortcut aksi diabaikan, tapi wake (Ctrl+Alt+S), tray,
// click-through, dan killswitch browser tetap aktif.
let isMooieSleeping = false;

ipcMain.on('sleep:set-state', (event, asleep) => {
  isMooieSleeping = !!asleep;
  console.log(`[Tidur] Shortcut aksi ${isMooieSleeping ? 'dikunci' : 'aktif kembali'}.`);
});

function unlessSleeping(fn) {
  return () => {
    if (isMooieSleeping) {
      console.log('[Shortcut] Diabaikan: Mooie sedang tidur.');
      return;
    }
    fn();
  };
}

/**
 * Mendapatkan display target:
 * Mengutamakan Display 2 (Monitor kedua / main display di x=0, y=0 jika dual monitor)
 */
function getTargetDisplay() {
  const displays = screen.getAllDisplays();
  if (displays.length > 1) {
    const display2 = displays.find(d => d.bounds.x === 0 && d.bounds.y === 0);
    if (display2) return display2;
    return displays[1];
  }
  return screen.getPrimaryDisplay();
}

function createWindow() {
  const targetDisplay = getTargetDisplay();

  const initialX = Math.round(targetDisplay.bounds.x + targetDisplay.bounds.width - DEFAULT_WIDTH - 25);
  const initialY = Math.round(targetDisplay.bounds.y + targetDisplay.bounds.height - DEFAULT_HEIGHT - 60);

  mainWindow = new BrowserWindow({
    width: DEFAULT_WIDTH,
    height: DEFAULT_HEIGHT,
    x: initialX,
    y: initialY,
    minWidth: 120,
    minHeight: 180,
    maxWidth: 1200,
    maxHeight: 1600,
    transparent: true,
    frame: false,
    alwaysOnTop: true,
    hasShadow: false,
    resizable: true,
    skipTaskbar: true,
    backgroundColor: '#00000000',
    title: 'Mooie Desktop Mascot',
    show: false,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      webSecurity: true,
      backgroundThrottling: false,
    }
  });

  mainWindow.setAlwaysOnTop(true, 'screen-saver');

  // Tolak semua popup / window.open dan navigasi keluar dari index.html lokal
  mainWindow.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));

  const allowedIndexUrl = pathToFileURL(path.join(__dirname, 'index.html')).href;
  mainWindow.webContents.on('will-navigate', (event, navigationUrl) => {
    try {
      const target = new URL(navigationUrl);
      const allowed = new URL(allowedIndexUrl);
      if (target.protocol !== 'file:' || target.pathname.toLowerCase() !== allowed.pathname.toLowerCase()) {
        event.preventDefault();
      }
    } catch (e) {
      event.preventDefault();
    }
  });

  // Auto-recovery jika renderer crash akibat lonjakan VRAM saat game berat/teleport
  mainWindow.webContents.on('render-process-gone', (event, details) => {
    console.warn(`[Electron] Renderer process gone (${details.reason}, code: ${details.exitCode}). Memulihkan Mooie otomatis...`);
    if (details.reason !== 'clean-exit') {
      setTimeout(() => {
        if (mainWindow && !mainWindow.isDestroyed()) {
          console.log('[Electron] Memuat ulang tampilan Mooie...');
          mainWindow.reload();
        }
      }, 1000);
    }
  });

  mainWindow.webContents.on('unresponsive', () => {
    console.warn('[Electron] Window sementara tidak merespon (GPU sedang sibuk oleh game/OBS), menunggu pemulihan...');
  });

  mainWindow.webContents.on('responsive', () => {
    console.log('[Electron] Window kembali normal.');
  });

  // Tampilkan window setelah halaman selesai dimuat (mencegah flicker putih/hitam)
  mainWindow.once('ready-to-show', () => {
    mainWindow.show();
  });

  mainWindow.loadFile(path.join(__dirname, 'index.html'));

  mainWindow.on('closed', () => {
    mainWindow = null;
  });
}

// Pantau jika ada child process (GPU) yang tereset oleh Windows WDDM saat beban puncak
app.on('child-process-gone', (event, details) => {
  console.warn(`[Electron] Child process gone: type=${details.type}, reason=${details.reason}, exitCode=${details.exitCode}`);
  if (details.type === 'GPU' && mainWindow && !mainWindow.isDestroyed()) {
    console.log('[Electron] Proses GPU tereset oleh driver Windows saat beban grafis tinggi, menunggu pemulihan...');
    setTimeout(() => {
      if (mainWindow && !mainWindow.isDestroyed()) {
        try {
          mainWindow.webContents.invalidate();
        } catch (e) {}
      }
    }, 1200);
  }
});

// -------------------------------------------------------------
// IPC HANDLERS (Validasi Input Aman)
// -------------------------------------------------------------
ipcMain.on('window:close', () => {
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.close();
  }
});

ipcMain.handle('window:get-size', () => {
  if (mainWindow && !mainWindow.isDestroyed()) {
    const [width, height] = mainWindow.getSize();
    return { width, height };
  }
  return { width: DEFAULT_WIDTH, height: DEFAULT_HEIGHT };
});

ipcMain.handle('window:set-size', (event, { width, height }) => {
  if (mainWindow && !mainWindow.isDestroyed()) {
    const w = Math.round(Math.min(Math.max(Number(width) || DEFAULT_WIDTH, 120), 1200));
    const h = Math.round(Math.min(Math.max(Number(height) || DEFAULT_HEIGHT, 180), 1600));
    mainWindow.setSize(w, h);
    return { width: w, height: h };
  }
  return null;
});

ipcMain.on('window:move-by', (event, { dx, dy }) => {
  if (mainWindow && !mainWindow.isDestroyed()) {
    const deltaX = Math.round(Number(dx) || 0);
    const deltaY = Math.round(Number(dy) || 0);
    const [curX, curY] = mainWindow.getPosition();
    mainWindow.setPosition(curX + deltaX, curY + deltaY);
  }
});

ipcMain.on('window:set-position', (event, { x, y }) => {
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.setPosition(Math.round(Number(x) || 0), Math.round(Number(y) || 0));
  }
});

ipcMain.handle('window:get-bounds', () => {
  if (mainWindow && !mainWindow.isDestroyed()) {
    return mainWindow.getBounds();
  }
  return { x: 0, y: 0, width: DEFAULT_WIDTH, height: DEFAULT_HEIGHT };
});

ipcMain.handle('window:get-displays', () => {
  return screen.getAllDisplays().map(d => ({
    id: d.id,
    bounds: d.bounds,
    workArea: d.workArea,
    isPrimary: d.id === screen.getPrimaryDisplay().id
  }));
});

// Mode Tembus Pandang (Click-Through)
let isClickThrough = false;

function setClickThrough(enable) {
  isClickThrough = !!enable;
  if (mainWindow && !mainWindow.isDestroyed()) {
    // Windows: jika true, klik tembus ke jendela/game di bawahnya.
    // Tanpa `{ forward: true }`: mode tembus pandang membuat window benar-benar
    // buta mouse. Dengan forward, SETIAP gerakan mouse di atas avatar diteruskan
    // ke renderer; saat mengontrol game di bawahnya itu membanjiri main thread
    // Electron dan membuat animasi 3D tersendat/freeze.
    mainWindow.setIgnoreMouseEvents(isClickThrough);
    mainWindow.webContents.send('window:click-through-changed', { enabled: isClickThrough });
    console.log(`[Click-Through] Status diubah ke: ${isClickThrough}`);
  }
  return isClickThrough;
}

ipcMain.handle('window:toggle-click-through', () => {
  return setClickThrough(!isClickThrough);
});

ipcMain.handle('window:set-click-through', (event, enable) => {
  return setClickThrough(enable);
});

ipcMain.handle('window:get-click-through', () => {
  return isClickThrough;
});

app.whenReady().then(() => {
  // Pembatasan izin renderer: hanya izinkan media jika diperlukan; tolak geolocation/notifications/openExternal/dll.
  if (session && session.defaultSession) {
    const allowedPermissions = new Set(['media']);
    session.defaultSession.setPermissionRequestHandler((webContents, permission, callback) => {
      callback(allowedPermissions.has(permission));
    });
  }

  createWindow();
  createTray();

  // Daftarkan shortcut global OS-level via Electron (bekerja 100% andal in-game tanpa Alt-Tab)
  try {
    if (globalShortcut.register('CommandOrControl+Alt+T', () => setClickThrough(!isClickThrough))) {
      console.log('[Shortcut] Ctrl+Alt+T terdaftar untuk Toggle Click-Through.');
    }
    if (globalShortcut.register('CommandOrControl+Alt+V', unlessSleeping(() => notifyGameWatcher('/api/toggle_voice')))) {
      console.log('[Shortcut] Ctrl+Alt+V terdaftar untuk Toggle Voice/Mic (In-Game Ready).');
    }
    if (globalShortcut.register('CommandOrControl+Alt+M', unlessSleeping(() => notifyGameWatcher('/api/manual_capture')))) {
      console.log('[Shortcut] Ctrl+Alt+M terdaftar untuk Amati Layar Manual (In-Game Ready).');
    }
    if (globalShortcut.register('CommandOrControl+Alt+S', () => notifyGameWatcher('/api/toggle_sleep'))) {
      console.log('[Shortcut] Ctrl+Alt+S terdaftar untuk Tidurkan / Bangunkan Mooie.');
    }
    if (globalShortcut.register('CommandOrControl+Alt+R', unlessSleeping(() => notifyGameWatcher('/api/toggle_realtime')))) {
      console.log('[Shortcut] Ctrl+Alt+R terdaftar untuk Toggle Real-Time Monitor 2 (In-Game Ready).');
    }
    if (globalShortcut.register('CommandOrControl+Alt+G', unlessSleeping(() => notifyGameWatcher('/api/toggle_game_agent')))) {
      console.log('[Shortcut] Ctrl+Alt+G terdaftar untuk Toggle Auto-Play Genshin Impact (In-Game Ready).');
    }
    if (globalShortcut.register('CommandOrControl+Alt+K', unlessSleeping(() => notifyGameWatcher('/api/stop_game_agent')))) {
      console.log('[Shortcut] Ctrl+Alt+K terdaftar untuk Emergency Killswitch Game (In-Game Ready).');
    }
    if (globalShortcut.register('CommandOrControl+Alt+X', () => {
      notifyAllEndpoints('/api/browser_abort');
      console.log('[Shortcut] Ctrl+Alt+X dipicu: Browser Emergency Abort dikirim.');
    })) {
      console.log('[Shortcut] Ctrl+Alt+X terdaftar untuk Emergency Killswitch Browser.');
    }
    if (globalShortcut.register('CommandOrControl+Alt+W', unlessSleeping(() => {
      if (mainWindow && !mainWindow.isDestroyed()) {
        mainWindow.webContents.send('window:toggle-roaming-shortcut');
      }
    }))) {
      console.log('[Shortcut] Ctrl+Alt+W terdaftar untuk Toggle Roaming (Jalan-jalan).');
    }
  } catch (err) {
    console.warn('[Shortcut] Gagal mendaftarkan shortcut global:', err);
  }

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createWindow();
    }
  });
});

app.on('will-quit', () => {
  try {
    globalShortcut.unregisterAll();
  } catch (e) {}
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') {
    app.quit();
  }
});
