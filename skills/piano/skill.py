"""Pemain piano virtual deterministik: rencana tuts -> Playwright.

Situs: https://www.onlinepianist.com/virtual-piano (preset "Penuh").
Alur: buka halaman -> pilih preset -> samakan peta tuts dengan DOM -> geser
oktaf -> tekan tuts -> kembalikan oktaf ke 0 -> tutup browser.
"""
import asyncio
import logging
from typing import Dict, Optional

from skills.base import SkillResult
from skills.piano import mapping

logger = logging.getLogger("PianoSkill")

PRESET_LABEL = "Penuh"
PLAYING = False   # dibaca game_watcher untuk mematikan VAD selama piano berbunyi
STOP_REQUESTED = False


def is_instrument_playing() -> bool:
    return PLAYING


def request_stop() -> None:
    global STOP_REQUESTED
    STOP_REQUESTED = True


JS_KEYMAP = """() => {
  const out = {};
  document.querySelectorAll('.piano-keyboard [data-midi]').forEach(e => {
    const label = (e.querySelector('[class*="key-shortcut"]')?.innerText || '').trim();
    if (label) out[e.getAttribute('data-midi')] = label;
  });
  return out;
}"""

JS_OCTAVE_VALUE = """() => {
  const s = [...document.querySelectorAll('.keyboard-panel-section')]
      .find(x => /geser oktaf/i.test(x.innerText || ''));
  if (!s) return null;
  const v = s.querySelector('.keyboard-panel-octave-value');
  return v ? parseInt(v.innerText.trim(), 10) : null;
}"""


JS_AUDIO_HOOK = """() => {
  if (typeof window.__pianoStarts === 'number') return true;
  const proto = window.AudioBufferSourceNode && window.AudioBufferSourceNode.prototype;
  if (!proto || !proto.start) return false;
  window.__pianoStarts = 0;
  const orig = proto.start;
  proto.start = function (...args) {
    window.__pianoStarts++;
    return orig.apply(this, args);
  };
  return true;
}"""

JS_AUDIO_COUNT = "() => (typeof window.__pianoStarts === 'number' ? window.__pianoStarts : -1)"


class PianoSkill:
    def __init__(self, browser, url: str, bpm: float = 100.0):
        self.browser = browser
        self.url = url
        self.bpm = bpm

    # ---------------------------------------------------------------
    # RENCANA (tanpa browser)
    # ---------------------------------------------------------------
    def plan(self, notes, bpm: Optional[float] = None) -> dict:
        return mapping.plan(notes, bpm or self.bpm)

    def preview(self, plan_data: dict) -> str:
        return mapping.preview(plan_data)

    # ---------------------------------------------------------------
    # EKSEKUSI
    # ---------------------------------------------------------------
    def play(self, plan_data: dict) -> SkillResult:
        """Memainkan rencana tuts. Blocking; jalankan di thread terpisah."""
        global PLAYING, STOP_REQUESTED
        steps = plan_data.get("steps") or []
        if not steps:
            return SkillResult(success=False, error="Rencana tuts kosong.")
        total_s = sum(s["hold_ms"] for s in steps) / 1000.0
        STOP_REQUESTED = False
        PLAYING = True
        try:
            result = self.browser._submit(self._play_async(plan_data), timeout=total_s + 150.0)
        except Exception as e:
            logger.error("[Piano] Gagal memainkan piano: %s", e)
            result = SkillResult(success=False, error=str(e))
        finally:
            PLAYING = False
            try:
                self.browser.close()
            except Exception:
                pass
        return result

    async def _play_async(self, plan_data: dict) -> SkillResult:
        browser = self.browser
        nav = await browser._navigate_async(self.url)
        if not nav.success:
            return nav
        page = browser._page
        await page.wait_for_selector(".piano-keyboard", timeout=25000)

        try:
            await self._select_preset(page)
            dom_map = await page.evaluate(JS_KEYMAP)
            mismatch = self._keymap_mismatch(dom_map)
            if mismatch:
                return SkillResult(
                    success=False,
                    error=f"Peta tuts situs tidak cocok dengan tabel lokal: {mismatch}",
                )
            await self._set_octave(page, int(plan_data.get("shift", 0)))
            await page.click(".synth-btn--settings")   # tutup panel
            await page.wait_for_timeout(150)

            hooked = await page.evaluate(JS_AUDIO_HOOK)
            audio_before = await page.evaluate(JS_AUDIO_COUNT) if hooked else -1

            played = 0
            for step in plan_data["steps"]:
                if STOP_REQUESTED or browser.killswitch.is_aborted:
                    return SkillResult(
                        success=False,
                        error="Dihentikan sebelum selesai.",
                        data={"played": played},
                    )
                if step["key"]:
                    await page.keyboard.press(step["key"])
                    played += 1
                await asyncio.sleep(step["hold_ms"] / 1000.0)

            audio_played = (
                await page.evaluate(JS_AUDIO_COUNT) - audio_before if hooked else -1
            )
            if hooked and audio_played < played:
                logger.warning(
                    "[Piano] Hanya %s dari %s tuts yang membunyikan audio situs.",
                    audio_played,
                    played,
                )

            return SkillResult(
                success=True,
                message=f"Selesai memainkan {played} nada.",
                data={"played": played, "audio_started": audio_played, "bpm": plan_data["bpm"]},
            )
        finally:
            # Oktaf harus selalu kembali ke 0 supaya sesi berikutnya tidak bergeser.
            try:
                if await page.query_selector(".keyboard-panel-section") is None:
                    await page.click(".synth-btn--settings")
                    await page.wait_for_timeout(150)
                await self._set_octave(page, 0)
                await page.click(".synth-btn--settings")
                logger.info("[Piano] Oktaf dikembalikan ke 0.")
            except Exception as e:
                logger.warning("[Piano] Gagal mengembalikan oktaf: %s", e)

    async def _select_preset(self, page) -> None:
        """Klik preset Penuh dan pastikan benar-benar aktif."""
        await page.click(".synth-btn--settings")
        await page.wait_for_selector(".keyboard-panel-section", timeout=10000)
        await page.get_by_role("button", name=PRESET_LABEL, exact=True).click()
        await page.wait_for_timeout(250)
        active = await page.locator(".keyboard-panel-section").first.locator(
            ".keyboard-panel-option--active"
        ).inner_text()
        if active.strip().lower() != PRESET_LABEL.lower():
            raise RuntimeError(
                f"Preset '{PRESET_LABEL}' gagal dipilih (aktif: {active.strip()!r}). Bermain dibatalkan."
            )

    def _keymap_mismatch(self, dom_map: Dict[str, str]) -> str:
        expected = {str(midi): key for midi, key in mapping.KEYMAP.items()}
        if not dom_map:
            return "tidak ada tuts terbaca dari DOM"
        diffs = [
            f"{midi}: situs={dom_map.get(midi)!r} lokal={expected.get(midi)!r}"
            for midi in sorted(set(expected) | set(dom_map), key=int)
            if dom_map.get(midi) != expected.get(midi)
        ]
        return "; ".join(diffs[:5])

    async def _set_octave(self, page, target: int) -> int:
        section = page.locator(".keyboard-panel-section").filter(has_text="Geser oktaf").first
        minus = section.locator("button.keyboard-panel-option--arrow").nth(0)
        plus = section.locator("button.keyboard-panel-option--arrow").nth(1)
        for _ in range(12):
            value = await page.evaluate(JS_OCTAVE_VALUE)
            if value is None:
                raise RuntimeError("Panel 'Geser oktaf' tidak ditemukan.")
            if value == target:
                return value
            await (plus if value < target else minus).click()
            await page.wait_for_timeout(120)
        raise RuntimeError(f"Gagal menyetel oktaf ke {target}.")