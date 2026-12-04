"""Skill Otomasi Browser Playwright dengan Isolasi Privasi dan Killswitch (Fitur No. 5).

Catatan arsitektur:
- Seluruh objek Playwright dibuat dan dipakai di satu dedicated event-loop thread.
  Playwright (sync maupun async) terikat pada thread/loop pembuatnya, sehingga
  pemanggilan dari thread lain akan gagal dengan TargetClosedError.
- API publik tetap sinkron agar mudah dipakai dari server/aiohttp (via to_thread),
  tetapi setiap operasi dijadwalkan ke loop khusus tersebut.
"""
import asyncio
import logging
import os
import shutil
import threading
from typing import Optional, Dict, Any, List
from urllib.parse import quote_plus

from skills.base import SkillBase, SkillContext, SkillResult, SkillPermission
from skills.browser.privacy import (
    is_domain_forbidden,
    is_subresource_forbidden,
    is_safe_input_selector,
    redact_pii,
    register_preview_origin,
    unregister_preview_origin,
)
from skills.browser.killswitch import get_browser_killswitch

logger = logging.getLogger("BrowserSkill")

# Lokasi umum Brave di Windows
BRAVE_CANDIDATES = [
    r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
    r"C:\Program Files (x86)\BraveSoftware\Brave-Browser\Application\brave.exe",
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
]


class BrowserSkill(SkillBase):
    """Skill automasi browser menggunakan Playwright dengan sandboxing privasi ketat."""

    name: str = "browser"
    version: str = "1.1.0"
    description: str = "Otomasi penjelajahan web lokal dengan sensor privasi dan killswitch Ctrl+Alt+X"
    permissions = {SkillPermission.BROWSER, SkillPermission.NETWORK}
    enabled: bool = True

    def __init__(
        self,
        profile_dir: Optional[str] = None,
        browsers_path: Optional[str] = None,
        ephemeral: bool = True,
        headless: bool = False,
        engine: str = "auto",
        executable_path: Optional[str] = None,
        fallback_chromium: bool = True,
        killswitch_hotkey: str = "ctrl+alt+x",
    ):
        super().__init__()
        project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self.profile_dir = os.path.abspath(profile_dir or os.path.join(project_root, ".browser_profile"))
        self.browsers_path = os.path.abspath(browsers_path or os.path.join(project_root, ".playwright_browsers"))
        self.ephemeral = ephemeral
        self.headless = headless
        self.engine = (engine or "auto").strip().lower()
        self.executable_path = executable_path
        self.fallback_chromium = fallback_chromium

        # Pastikan environment path Playwright menunjuk ke Drive D
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = self.browsers_path
        os.makedirs(self.profile_dir, exist_ok=True)

        # Cache browser juga di Drive D (bukan Drive C)
        self._disk_cache_dir = os.path.join(os.path.dirname(self.profile_dir), ".browser_cache")
        os.makedirs(self._disk_cache_dir, exist_ok=True)

        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._loop_thread: Optional[threading.Thread] = None
        self._loop_ready = threading.Event()
        self._loop_lock = threading.Lock()

        self._playwright = None
        self._context = None
        self._page = None
        self._launch_lock = None  # asyncio.Lock dibuat di dalam loop

        self.killswitch = get_browser_killswitch(hotkey=killswitch_hotkey)
        self.killswitch.register_callback(self._on_emergency_abort)

    # -------------------------------------------------------------
    # EVENT LOOP THREAD & KILLSWITCH
    # -------------------------------------------------------------
    def _ensure_loop(self) -> asyncio.AbstractEventLoop:
        """Memastikan dedicated event-loop thread untuk Playwright sudah berjalan."""
        if self._loop is not None and self._loop.is_running():
            return self._loop

        with self._loop_lock:
            if self._loop is not None and self._loop.is_running():
                return self._loop

            self._loop_ready.clear()

            def _runner():
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                self._loop = loop
                self._loop_ready.set()
                try:
                    loop.run_forever()
                finally:
                    try:
                        pending = asyncio.all_tasks(loop)
                        for task in pending:
                            task.cancel()
                        if pending:
                            loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
                    except Exception:
                        pass
                    try:
                        loop.close()
                    except Exception:
                        pass

            self._loop_thread = threading.Thread(
                target=_runner, name="MooieBrowserLoop", daemon=True
            )
            self._loop_thread.start()

            if not self._loop_ready.wait(timeout=10.0):
                raise RuntimeError("Gagal memulai event loop khusus Playwright.")

        return self._loop

    def _submit(self, coro, timeout: float = 45.0):
        """Menjalankan coroutine di event-loop thread dan menunggu hasilnya."""
        loop = self._ensure_loop()
        future = asyncio.run_coroutine_threadsafe(coro, loop)
        return future.result(timeout=timeout)

    def _on_emergency_abort(self):
        """Dipanggil dari thread hotkey. Tidak boleh memblokir; jadwalkan close ke loop."""
        logger.warning("[BrowserSkill] Menutup browser darurat karena sinyal abort!")
        loop = self._loop
        if loop is not None and loop.is_running():
            try:
                asyncio.run_coroutine_threadsafe(self._close_async(), loop)
            except Exception as e:
                logger.warning("[BrowserSkill] Gagal menjadwalkan abort: %s", e)
        else:
            # Belum ada browser/loop: cukup reset referensi.
            self._context = None
            self._page = None

    # -------------------------------------------------------------
    # BROWSER LIFECYCLE (ASYNC, HANYA DI LOOP THREAD)
    # -------------------------------------------------------------
    def _find_brave(self) -> Optional[str]:
        """Mencari executable Brave yang terpasang."""
        candidates: List[str] = []
        if self.executable_path:
            candidates.append(self.executable_path)
        env_exe = os.environ.get("BROWSER_EXECUTABLE", "").strip()
        if env_exe:
            candidates.append(env_exe)
        candidates.extend(BRAVE_CANDIDATES)

        for path in candidates:
            if path and os.path.isfile(path):
                return os.path.abspath(path)

        found = shutil.which("brave") or shutil.which("brave.exe")
        return os.path.abspath(found) if found else None

    def _resolve_executable(self) -> Optional[str]:
        """Menentukan executable browser sesuai konfigurasi engine."""
        if self.engine == "chromium":
            return None
        brave = self._find_brave()
        if self.engine == "brave":
            if not brave:
                raise RuntimeError("Brave tidak ditemukan. Atur BROWSER_EXECUTABLE ke lokasi brave.exe.")
            return brave
        # engine == "auto": utamakan Brave, fallback ke Chromium bawaan Playwright
        return brave

    async def _ensure_browser_async(self):
        """Membuka instance Playwright dengan profil terisolasi (di loop thread)."""
        if self.killswitch.is_aborted:
            raise RuntimeError(
                "Browser dalam status abort (Ctrl+Alt+X). Reset sebelum menggunakan kembali."
            )

        if self._page is not None and not self._page.is_closed():
            return

        if self._launch_lock is None:
            self._launch_lock = asyncio.Lock()

        async with self._launch_lock:
            if self._page is not None and not self._page.is_closed():
                return

            from playwright.async_api import async_playwright

            if self._playwright is None:
                self._playwright = await async_playwright().start()

            executable = self._resolve_executable()
            launch_kwargs: Dict[str, Any] = dict(
                user_data_dir=self.profile_dir,
                headless=self.headless,
                viewport={"width": 1280, "height": 800},
                locale="id-ID",
                timezone_id="Asia/Jakarta",
                # Argumen privasi & penyimpanan cache di Drive D
                args=[
                    f"--disk-cache-dir={self._disk_cache_dir}",
                    "--disable-background-networking",
                    "--disable-component-update",
                    "--no-first-run",
                    "--no-default-browser-check",
                ],
            )

            def _launch_with(exe: Optional[str]):
                kwargs = dict(launch_kwargs)
                if exe:
                    kwargs["executable_path"] = exe
                return self._playwright.chromium.launch_persistent_context(**kwargs)

            try:
                self._context = await _launch_with(executable)
            except Exception as first_error:
                # Fallback ke Chromium bawaan Playwright bila Brave gagal diluncurkan
                if executable and self.fallback_chromium:
                    logger.warning(
                        "[BrowserSkill] Gagal meluncurkan Brave (%s). Fallback ke Chromium Playwright.",
                        str(first_error)[:200],
                    )
                    self._context = await _launch_with(None)
                else:
                    raise

            # Guard seluruh request/redirect/subresource halaman
            await self._context.route("**/*", self._route_guard)
            if hasattr(self._context, "route_web_socket"):
                try:
                    await self._context.route_web_socket("**/*", self._ws_route_guard)
                except Exception as ws_err:
                    logger.debug("[BrowserSkill] route_web_socket tidak aktif: %s", ws_err)

            if len(self._context.pages) > 0:
                self._page = self._context.pages[0]
            else:
                self._page = await self._context.new_page()

    async def _route_guard(self, route):
        """Memblokir request halaman yang mengarah ke situs sensitif/lokal."""
        url = route.request.url
        blocked, reason = is_subresource_forbidden(url)
        if blocked:
            logger.warning("[BrowserSkill] Request diblokir: %s (%s)", url[:160], reason)
            try:
                await route.abort()
            except Exception:
                pass
        else:
            try:
                await route.continue_()
            except Exception:
                pass

    async def _ws_route_guard(self, ws_route):
        """Memblokir koneksi WebSocket ke host lokal/privat atau domain terlarang."""
        url = ws_route.url or ""
        lower = url.strip().lower()
        if lower.startswith("ws://"):
            check_url = "http://" + url.strip()[5:]
        elif lower.startswith("wss://"):
            check_url = "https://" + url.strip()[6:]
        else:
            check_url = url

        blocked, reason = is_subresource_forbidden(check_url)
        if blocked:
            logger.warning("[BrowserSkill] WebSocket diblokir: %s (%s)", url[:160], reason)
            try:
                await ws_route.close(code=1008, reason="Blocked by privacy guard")
            except Exception:
                pass
        else:
            try:
                ws_route.connect_to_server()
            except Exception:
                pass

    async def _close_async(self):
        """Menutup browser di loop yang sama dengan pembuatnya."""
        try:
            if self._context is not None:
                try:
                    await self._context.close()
                except Exception:
                    pass
        finally:
            self._context = None
            self._page = None

            if self._playwright is not None:
                try:
                    await self._playwright.stop()
                except Exception:
                    pass
                self._playwright = None

            if self.ephemeral:
                await asyncio.to_thread(self._cleanup_profile)

    def _cleanup_profile(self):
        """Membersihkan profil/cache sementara agar sesi berikutnya benar-benar baru."""
        for target in (self.profile_dir, self._disk_cache_dir):
            try:
                if os.path.isdir(target):
                    shutil.rmtree(target, ignore_errors=True)
            except Exception:
                pass
        try:
            os.makedirs(self.profile_dir, exist_ok=True)
            os.makedirs(self._disk_cache_dir, exist_ok=True)
        except Exception:
            pass

    def close(self):
        """Menutup browser secara sinkron dari thread mana pun."""
        loop = self._loop
        if loop is not None and loop.is_running():
            try:
                future = asyncio.run_coroutine_threadsafe(self._close_async(), loop)
                future.result(timeout=20.0)
                return
            except Exception as e:
                logger.warning("[BrowserSkill] Close via loop gagal: %s", e)
        # Fallback bila loop belum/tidak aktif
        self._context = None
        self._page = None
        self._playwright = None

    # -------------------------------------------------------------
    # OPERASI HALAMAN (ASYNC)
    # -------------------------------------------------------------
    async def _navigate_async(self, url: str) -> SkillResult:
        forbidden, reason = is_domain_forbidden(url)
        if forbidden:
            return SkillResult(
                success=False,
                error=f"Akses ditolak: {reason}",
                data={"url": url, "blocked": True},
            )

        clean_url = url.strip()
        if not clean_url.lower().startswith(("http://", "https://")):
            clean_url = f"https://{clean_url}"

        try:
            await self._ensure_browser_async()
            response = await self._page.goto(clean_url, wait_until="domcontentloaded", timeout=25000)

            # Cek ulang setelah redirect: jangan pernah mengekstrak halaman terlarang.
            final_url = self._page.url
            blocked, blocked_reason = is_domain_forbidden(final_url)
            if blocked:
                try:
                    await self._page.goto("about:blank")
                except Exception:
                    pass
                return SkillResult(
                    success=False,
                    error=f"Redirect ditolak: {blocked_reason}",
                    data={"url": final_url, "blocked": True},
                )

            status = response.status if response else 200
            title = await self._page.title()
            return SkillResult(
                success=True,
                message=f"Berhasil membuka {final_url}",
                data={"url": final_url, "status": status, "title": title},
            )
        except Exception as e:
            return SkillResult(success=False, error=f"Gagal memuat {clean_url}: {e}")

    async def _extract_text_async(self, selector: Optional[str], max_chars: int) -> SkillResult:
        if self._page is None or self._page.is_closed():
            return SkillResult(success=False, error="Tidak ada halaman aktif.")

        try:
            if selector:
                element = await self._page.query_selector(selector)
                raw_text = await element.inner_text() if element else ""
            else:
                raw_text = await self._page.inner_text("body")

            # Sensor PII demi privasi pengguna
            clean_text = redact_pii(raw_text.strip())
            if len(clean_text) > max_chars:
                clean_text = clean_text[:max_chars] + "... [dipotong]"

            return SkillResult(
                success=True,
                message="Teks halaman berhasil diekstrak.",
                data={"text": clean_text, "char_count": len(clean_text)},
            )
        except Exception as e:
            return SkillResult(success=False, error=f"Gagal mengekstrak teks: {e}")

    async def _fill_input_async(self, selector: str, value: str) -> SkillResult:
        safe, reason = is_safe_input_selector(selector)
        if not safe:
            return SkillResult(success=False, error=f"Operasi ditolak: {reason}")

        if self._page is None or self._page.is_closed():
            return SkillResult(success=False, error="Tidak ada halaman aktif.")

        try:
            # Verifikasi tipe input di DOM aktual
            input_type = await self._page.get_attribute(selector, "type") or ""
            safe_type, type_reason = is_safe_input_selector(selector, element_type=input_type)
            if not safe_type:
                return SkillResult(success=False, error=f"Operasi ditolak: {type_reason}")

            await self._page.fill(selector, value, timeout=5000)
            return SkillResult(success=True, message=f"Input {selector} berhasil diisi.")
        except Exception as e:
            return SkillResult(success=False, error=f"Gagal mengisi input: {e}")

    async def _click_element_async(self, selector: str) -> SkillResult:
        if self._page is None or self._page.is_closed():
            return SkillResult(success=False, error="Tidak ada halaman aktif.")
        try:
            await self._page.click(selector, timeout=5000)
            return SkillResult(success=True, message=f"Elemen '{selector}' berhasil diklik.")
        except Exception as e:
            return SkillResult(success=False, error=f"Gagal mengklik '{selector}': {e}")

    async def _type_text_async(self, selector: str, text: str, delay_ms: int = 20) -> SkillResult:
        safe, reason = is_safe_input_selector(selector)
        if not safe:
            return SkillResult(success=False, error=f"Operasi ditolak: {reason}")
        if self._page is None or self._page.is_closed():
            return SkillResult(success=False, error="Tidak ada halaman aktif.")
        try:
            input_type = await self._page.get_attribute(selector, "type") or ""
            safe_type, type_reason = is_safe_input_selector(selector, element_type=input_type)
            if not safe_type:
                return SkillResult(success=False, error=f"Operasi ditolak: {type_reason}")
            await self._page.type(selector, text, delay=delay_ms, timeout=5000)
            return SkillResult(success=True, message=f"Teks berhasil diketik ke '{selector}'.")
        except Exception as e:
            return SkillResult(success=False, error=f"Gagal mengetik ke '{selector}': {e}")

    async def _press_key_async(self, key: str) -> SkillResult:
        if self._page is None or self._page.is_closed():
            return SkillResult(success=False, error="Tidak ada halaman aktif.")
        try:
            await self._page.keyboard.press(key)
            return SkillResult(success=True, message=f"Tombol '{key}' berhasil ditekan.")
        except Exception as e:
            return SkillResult(success=False, error=f"Gagal menekan tombol '{key}': {e}")

    async def _wait_for_selector_async(self, selector: str, timeout_ms: int = 5000) -> SkillResult:
        if self._page is None or self._page.is_closed():
            return SkillResult(success=False, error="Tidak ada halaman aktif.")
        try:
            await self._page.wait_for_selector(selector, timeout=timeout_ms)
            return SkillResult(success=True, message=f"Elemen '{selector}' siap.")
        except Exception as e:
            return SkillResult(success=False, error=f"Timeout menunggu elemen '{selector}': {e}")

    async def _status_async(self) -> Dict[str, Any]:
        data: Dict[str, Any] = {
            "aborted": self.killswitch.is_aborted,
            "engine": self.engine,
            "headless": self.headless,
            "profile_dir": self.profile_dir,
            "running": False,
            "url": None,
            "title": None,
        }
        if self._page is not None and not self._page.is_closed():
            data["running"] = True
            try:
                data["url"] = self._page.url
                data["title"] = await self._page.title()
            except Exception:
                pass
        return data

    # -------------------------------------------------------------
    # API PUBLIK (SINKRON)
    # -------------------------------------------------------------
    def navigate(self, url: str) -> SkillResult:
        """Navigasi ke URL dengan verifikasi domain terlarang."""
        return self._submit(self._navigate_async(url), timeout=50.0)

    def extract_text(self, selector: Optional[str] = None, max_chars: int = 4000) -> SkillResult:
        """Mengekstrak teks halaman dengan sensor PII otomatis."""
        return self._submit(self._extract_text_async(selector, max_chars), timeout=30.0)

    def fill_input(self, selector: str, value: str) -> SkillResult:
        """Mengisi input form non-rahasia (password otomatis ditolak)."""
        return self._submit(self._fill_input_async(selector, value), timeout=20.0)

    def click(self, selector: str) -> SkillResult:
        """Mengklik elemen target."""
        return self._submit(self._click_element_async(selector), timeout=15.0)

    def type_text(self, selector: str, text: str, delay_ms: int = 20) -> SkillResult:
        """Mengetik teks pada editor/input (field sensitif otomatis diblokir)."""
        return self._submit(self._type_text_async(selector, text, delay_ms), timeout=25.0)

    def press_key(self, key: str) -> SkillResult:
        """Menekan tombol keyboard pada halaman aktif."""
        return self._submit(self._press_key_async(key), timeout=10.0)

    def wait_for(self, selector: str, timeout_ms: int = 5000) -> SkillResult:
        """Menunggu elemen spesifik muncul di DOM."""
        return self._submit(self._wait_for_selector_async(selector, timeout_ms), timeout=float(timeout_ms / 1000 + 5))

    def allow_preview(self, origin: str):
        """Mendaftarkan origin web preview ke allowlist dinamis."""
        register_preview_origin(origin)

    def revoke_preview(self, origin: str):
        """Menghapus origin web preview dari allowlist."""
        unregister_preview_origin(origin)

    def search_duckduckgo(self, query: str) -> SkillResult:
        """Pencarian web via DuckDuckGo HTML ringkas (ramah privasi, tanpa tracking)."""
        clean_q = redact_pii(query).strip()
        search_url = f"https://html.duckduckgo.com/html/?q={quote_plus(clean_q)}"
        nav_res = self.navigate(search_url)
        if not nav_res.success:
            return nav_res

        try:
            results = []

            async def _collect():
                elements = (await self._page.query_selector_all(".result__body"))[:5]
                for el in elements:
                    title_el = await el.query_selector(".result__title")
                    snippet_el = await el.query_selector(".result__snippet")
                    title = (await title_el.inner_text()).strip() if title_el else ""
                    snippet = (await snippet_el.inner_text()).strip() if snippet_el else ""
                    if title:
                        results.append({
                            "title": redact_pii(title),
                            "snippet": redact_pii(snippet),
                        })

            self._submit(_collect(), timeout=30.0)
            return SkillResult(
                success=True,
                message=f"Ditemukan {len(results)} hasil pencarian.",
                data={"query": clean_q, "results": results},
            )
        except Exception as e:
            return SkillResult(success=False, error=f"Gagal memproses hasil pencarian: {e}")

    def reset(self) -> SkillResult:
        """Menutup browser dan mereset status killswitch."""
        self.close()
        self.killswitch.reset()
        return SkillResult(success=True, message="Browser dan killswitch sudah direset.")

    def status(self) -> SkillResult:
        """Mengembalikan status browser saat ini."""
        try:
            data = self._submit(self._status_async(), timeout=10.0)
            return SkillResult(success=True, message="Status browser.", data=data)
        except Exception as e:
            return SkillResult(success=False, error=f"Gagal membaca status browser: {e}")

    def execute(self, context: SkillContext, action: str = "search", **kwargs) -> SkillResult:
        """Router eksekusi aksi automasi browser."""
        act = (action or "search").lower().strip()

        # Reset dan close harus tetap bisa dipanggil saat status abort aktif.
        if act == "reset":
            return self.reset()
        if act == "close":
            self.close()
            return SkillResult(success=True, message="Browser berhasil ditutup.")

        if self.killswitch.is_aborted:
            return SkillResult(
                success=False,
                error="Browser automasi dihentikan oleh Kill Switch (Ctrl+Alt+X). Tekan reset untuk mengaktifkan kembali.",
            )

        if act == "navigate":
            return self.navigate(kwargs.get("url", ""))
        if act == "extract":
            return self.extract_text(
                selector=kwargs.get("selector"),
                max_chars=int(kwargs.get("max_chars", 4000)),
            )
        if act == "fill":
            return self.fill_input(kwargs.get("selector", ""), kwargs.get("value", ""))
        if act == "click":
            return self.click(kwargs.get("selector", ""))
        if act == "type":
            return self.type_text(kwargs.get("selector", ""), kwargs.get("text", ""), int(kwargs.get("delay_ms", 20)))
        if act == "press":
            return self.press_key(kwargs.get("key", ""))
        if act == "wait":
            return self.wait_for(kwargs.get("selector", ""), int(kwargs.get("timeout_ms", 5000)))
        if act == "search":
            return self.search_duckduckgo(kwargs.get("query", ""))
        if act == "status":
            return self.status()

        return SkillResult(success=False, error=f"Aksi browser '{action}' tidak dikenal.")
