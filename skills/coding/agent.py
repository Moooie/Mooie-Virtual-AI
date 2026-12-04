"""Review-First Coding Agent & Autonomous Test-Fix Loop untuk Mooie.

Fitur:
1. Review-First Workflow: Plan -> Stage Diff -> User Approval -> Apply.
2. Default execution: Syntax validation & build only.
3. Test integrity checks (anti-cheating: no skipping, no empty assertions, no suppression).
4. Autonomous self-fix loop with iteration budget & no-progress detection.
5. Git snapshot & rollback.
"""
import json
import logging
import os
import re
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

from modules.config import (
    router_client,
    LLM_MODEL,
    CODING_MAX_ITERATIONS,
    CODING_TIMEOUT_BUILD,
    CODING_TIMEOUT_TEST,
)
from skills.coding.languages import get_language_registry, LanguageSpec
from skills.coding.workspace import ProjectWorkspace, PathSecurityError, MAX_FILE_SIZE_BYTES
from skills.coding.sandbox import (
    SandboxRunner,
    validate_html_content,
    validate_css_content,
)

logger = logging.getLogger("CodingAgent")

# Pola pelemahan/penipuan test yang dilarang keras diterapkan secara otonom
FORBIDDEN_TEST_SUPPRESSIONS = [
    (re.compile(r"@(?:unittest\.)?skip\b", re.IGNORECASE), "Penggunaan decorator @skip pada test dilarang."),
    (re.compile(r"@pytest\.mark\.skip\b", re.IGNORECASE), "Penggunaan pytest skip dilarang."),
    (re.compile(r"\bxit\(|\btest\.skip\(|\bdescribe\.skip\(", re.IGNORECASE), "Skipping test suite dilarang."),
    (re.compile(r"--passWithNoTests\b", re.IGNORECASE), "Flag --passWithNoTests dilarang."),
    (re.compile(r"//\s*@ts-ignore|//\s*@ts-nocheck", re.IGNORECASE), "Suppression TypeScript (@ts-ignore/@ts-nocheck) dilarang."),
    (re.compile(r"#\s*type:\s*ignore\b", re.IGNORECASE), "Suppression type-check (# type: ignore) dilarang."),
    (re.compile(r"except\s*:\s*pass\b|except\s+Exception\s*:\s*pass\b"), "Empty exception suppression (except: pass) dilarang."),
    (re.compile(r"catch\s*\([^\)]*\)\s*\{\s*\}"), "Empty catch block dilarang."),
]


class CodingAgent:
    """Agen pengembang multi-bahasa dengan review-first flow dan autonomous self-fix."""

    def __init__(self, project_name: str, language: Optional[str] = None, root_dir: Optional[str] = None):
        self.workspace = ProjectWorkspace(project_name, root_dir=root_dir)
        self.registry = get_language_registry()
        self.runner = SandboxRunner(self.workspace.root_path)
        self.language_id = language or self.registry.detect_project_language(self.workspace.root_path) or "python"

    def get_spec(self) -> Optional[LanguageSpec]:
        return self.registry.get(self.language_id)

    # -------------------------------------------------------------
    # 1. PERENCANAAN (PLANNING)
    # -------------------------------------------------------------
    def generate_plan(self, prompt: str) -> Dict[str, Any]:
        """Menghasilkan rencana teknis, daftar berkas, dan diff sebelum penerapan berkas."""
        spec = self.get_spec()
        system_instruction = (
            "Kamu adalah Senior Software Engineer AI Mooie. "
            f"Bahasa utama: {spec.display_name if spec else 'Auto-detect'}.\n"
            "TUGAS: Buat kode lengkap, bersih, modular, dan sertakan unit test otomatis.\n"
            "ATURAN MUTLAK:\n"
            "1. Hasilkan output dalam format JSON array yang valid:\n"
            "   [\n"
            "     {\"path\": \"relative/path/to/file.ext\", \"content\": \"isi lengkap berkas\"}\n"
            "   ]\n"
            "2. Jangan gunakan singkatan atau komentar placeholder seperti '// todo'. Tulis kode produksi lengkap.\n"
            "3. Sertakan file pengujian (misal: test_app.py, app.test.js, atau modul test bawaan).\n"
            "4. Jangan sentuh file di luar proyek ini."
        )

        user_content = f"Kebutuhan proyek: {prompt}\nTarget bahasa: {self.language_id}"

        try:
            resp = router_client.chat.completions.create(
                model=LLM_MODEL,
                messages=[
                    {"role": "system", "content": system_instruction},
                    {"role": "user", "content": user_content},
                ],
                temperature=0.2,
                max_tokens=4000,
            )
            raw_output = resp.choices[0].message.content or ""
        except Exception as e:
            logger.error("[CodingAgent] LLM completion failed: %s", e)
            return {
                "success": False,
                "error": f"Gagal menghubungi model LLM: {e}",
                "project_name": self.workspace.project_name,
                "staged_files": [],
            }

        files = self._parse_file_proposals(raw_output)
        if not files:
            return {
                "success": False,
                "error": "LLM tidak menghasilkan daftar berkas yang valid.",
                "raw_output": raw_output[:1000],
                "staged_files": [],
            }

        staged_files = []
        has_risky = False
        for f in files:
            rel_path = f.get("path", "").strip()
            content = f.get("content", "")
            try:
                stage_info = self.workspace.stage_file_change(rel_path, content)
                if stage_info["is_risky"]:
                    has_risky = True
                staged_files.append(stage_info)
            except Exception as e:
                return {
                    "success": False,
                    "error": f"Validasi path '{rel_path}' gagal: {e}",
                    "staged_files": [],
                }

        return {
            "success": True,
            "project_name": self.workspace.project_name,
            "language": self.language_id,
            "staged_files": staged_files,
            "has_risky_files": has_risky,
            "total_files": len(staged_files),
        }

    def _parse_file_proposals(self, text: str) -> List[Dict[str, str]]:
        """Mengekstrak berkas dari JSON array atau blok markdown."""
        # 1. Coba parse JSON murni
        json_match = re.search(r"\[\s*\{.*\}\s*\]", text, re.DOTALL)
        if json_match:
            try:
                parsed = json.loads(json_match.group(0))
                if isinstance(parsed, list) and all("path" in x and "content" in x for x in parsed):
                    return parsed
            except Exception:
                pass

        # 2. Coba parse format File: <path>\n```...\n```
        file_blocks = []
        pattern = re.compile(r"(?:File|Path):\s*([a-zA-Z0-9_\-/\.\\]+)\s*```[a-zA-Z0-9_-]*\s*\n(.*?)\n```", re.DOTALL | re.IGNORECASE)
        for match in pattern.finditer(text):
            p = match.group(1).strip()
            c = match.group(2)
            file_blocks.append({"path": p, "content": c})

        return file_blocks

    # -------------------------------------------------------------
    # 2. PENERAPAN PERUBAHAN (REVIEW-FIRST APPLY)
    # -------------------------------------------------------------
    def apply_plan(self, staged_files: List[Dict[str, Any]], approve_risky: bool = False) -> Dict[str, Any]:
        """Menulis perubahan ke disk setelah validasi sisi-server penuh atas semua berkas."""
        if not isinstance(staged_files, list) or not staged_files:
            return {
                "success": False,
                "error": "Daftar berkas yang distage kosong atau tidak valid.",
            }

        # Validasi ulang seluruh path, ukuran, null byte, dan status is_risky di sisi server
        # (JANGAN PERNAH mempercayai abs_path atau is_risky dari pemanggil)
        sanitized_files: List[Dict[str, Any]] = []
        for sf in staged_files:
            if not isinstance(sf, dict):
                return {"success": False, "error": "Entri staged file tidak valid."}
            rel_path = sf.get("rel_path")
            new_content = sf.get("new_content")
            if not isinstance(rel_path, str) or not rel_path.strip():
                return {"success": False, "error": "Entri staged file tidak memiliki 'rel_path' yang valid."}
            if not isinstance(new_content, str):
                return {"success": False, "error": f"Konten berkas '{rel_path}' tidak valid."}

            safe, _, reason = self.workspace.validate_relative_path(rel_path)
            if not safe:
                return {"success": False, "error": f"Validasi path '{rel_path}' ditolak: {reason}"}

            content_bytes = new_content.encode("utf-8")
            if len(content_bytes) > MAX_FILE_SIZE_BYTES:
                return {"success": False, "error": f"Ukuran berkas '{rel_path}' melebihi batas maksimum."}
            if b"\0" in content_bytes:
                return {"success": False, "error": f"Berkas biner tidak diizinkan: '{rel_path}'."}

            is_risky, _ = self.registry.is_file_risky(rel_path)
            if is_risky and not approve_risky:
                return {
                    "success": False,
                    "error": "Terdapat file berisiko tinggi. Memerlukan persetujuan eksplisit (approve_risky=True).",
                }

            sanitized_files.append({"rel_path": rel_path, "new_content": new_content})

        # Buat snapshot sebelum menulis
        snapshot_id = self.workspace.create_snapshot("pre-apply snapshot")

        applied = []
        errors = []
        for sf in sanitized_files:
            ok, msg = self.workspace.apply_file_change(sf, approve_risky=approve_risky)
            if ok:
                applied.append(sf["rel_path"])
            else:
                errors.append(f"{sf['rel_path']}: {msg}")

        if errors:
            self.workspace.rollback("HEAD")
            return {
                "success": False,
                "error": "Gagal menerapkan beberapa berkas; rollback dilakukan: " + "; ".join(errors),
                "snapshot_id": snapshot_id,
            }

        # Auto-detect language jika belum diset
        self.language_id = self.registry.detect_project_language(self.workspace.root_path) or self.language_id

        # Lakukan validasi sintaks / build secara otomatis (sesuai default)
        val_result = self.validate_or_build()

        return {
            "success": True,
            "applied_files": applied,
            "snapshot_id": snapshot_id,
            "validation": val_result,
        }

    # -------------------------------------------------------------
    # 3. VALIDASI SINTAKS & BUILD (DEFAULT SAJA, TANPA RUN)
    # -------------------------------------------------------------
    def validate_or_build(self) -> Dict[str, Any]:
        """Melakukan validasi sintaks atau kompilasi build tanpa menjalankan program."""
        spec = self.get_spec()
        if not spec:
            return {"success": False, "error": f"Bahasa '{self.language_id}' tidak dikenal."}

        # Khusus HTML & CSS: validasi internal
        if self.language_id == "html":
            all_ok = True
            reports = []
            for root, _, files in os.walk(self.workspace.root_path):
                for f in files:
                    if f.endswith((".html", ".htm")):
                        p = os.path.join(root, f)
                        with open(p, "r", encoding="utf-8", errors="replace") as fh:
                            ok, msg = validate_html_content(fh.read())
                        reports.append(f"{f}: {msg}")
                        if not ok:
                            all_ok = False
            return {"success": all_ok, "message": "\n".join(reports)}

        if self.language_id == "css":
            all_ok = True
            reports = []
            for root, _, files in os.walk(self.workspace.root_path):
                for f in files:
                    if f.endswith(".css"):
                        p = os.path.join(root, f)
                        with open(p, "r", encoding="utf-8", errors="replace") as fh:
                            ok, msg = validate_css_content(fh.read())
                        reports.append(f"{f}: {msg}")
                        if not ok:
                            all_ok = False
            return {"success": all_ok, "message": "\n".join(reports)}

        # Build jika ada build_cmd (mis. C++, C, C#, Rust)
        if spec.build_cmd:
            cmd = self._render_command(spec.build_cmd)
            res = self.runner.run_command(cmd, timeout=CODING_TIMEOUT_BUILD)
            return {
                "success": res["success"],
                "stage": "build",
                "command": cmd,
                "stdout": res["stdout"],
                "stderr": res["stderr"],
                "duration_sec": res["duration_sec"],
            }

        # Jika interpreted (Python, JS, PHP): jalankan validate_cmd
        if spec.validate_cmd:
            # Temukan file entri atau semua file
            entry_file = self._find_entry_file(spec)
            if entry_file:
                cmd = self._render_command(spec.validate_cmd, target_file=entry_file)
                res = self.runner.run_command(cmd, timeout=CODING_TIMEOUT_BUILD)
                return {
                    "success": res["success"],
                    "stage": "validate",
                    "command": cmd,
                    "stdout": res["stdout"],
                    "stderr": res["stderr"],
                    "duration_sec": res["duration_sec"],
                }

        return {"success": True, "message": "Tidak ada kompilasi build yang dibutuhkan (interpreted)."}

    # -------------------------------------------------------------
    # 4. AUTONOMOUS TEST & SELF-FIX LOOP (DENGAN BATAS BUDGET)
    # -------------------------------------------------------------
    def run_tests_and_self_fix(
        self,
        max_iterations: int = CODING_MAX_ITERATIONS,
        approve_test_run: bool = False,
    ) -> Dict[str, Any]:
        """Menjalankan unit test dan memperbaiki kegagalan secara otonom sampai passing."""
        if not approve_test_run:
            return {
                "success": False,
                "error": "Menjalankan test memerlukan persetujuan eksplisit (approve_test_run=True).",
            }

        spec = self.get_spec()
        if not spec or not spec.test_cmd:
            return {
                "success": False,
                "error": f"Perintah test tidak tersedia untuk bahasa '{self.language_id}'.",
            }

        iteration = 0
        history: List[Dict[str, Any]] = []
        last_error_signature = ""
        same_error_count = 0
        initial_snapshot = self.workspace.create_snapshot("before-test-loop")

        while iteration < max_iterations:
            iteration += 1
            logger.info("[CodingAgent] Memulai iterasi test %d/%d...", iteration, max_iterations)

            # Buat snapshot iterasi
            iter_snapshot = self.workspace.create_snapshot(f"iter-{iteration}-start")

            # Jalankan test command
            test_cmd = self._render_command(spec.test_cmd)
            test_res = self.runner.run_command(test_cmd, timeout=CODING_TIMEOUT_TEST, allow_network=False)

            if test_res["success"]:
                # Verifikasi integritas test: pastikan tidak dicurangi
                integrity_ok, integrity_reason = self._check_test_integrity()
                if not integrity_ok:
                    self.workspace.rollback(initial_snapshot)
                    return {
                        "success": False,
                        "error": f"Pelanggaran integritas test: {integrity_reason}. Rollback dilakukan.",
                        "iterations": iteration,
                        "history": history,
                    }

                return {
                    "success": True,
                    "message": f"Semua test berhasil lulus pada iterasi ke-{iteration}.",
                    "iterations": iteration,
                    "history": history,
                    "last_run": test_res,
                }

            # Test Gagal: Diagnosis error
            error_output = (test_res["stderr"] or test_res["stdout"]).strip()
            error_sig = self._extract_error_signature(error_output)

            # Deteksi No-Progress: jika error sama berturut-turut 2x
            if error_sig == last_error_signature:
                same_error_count += 1
                if same_error_count >= 2:
                    return {
                        "success": False,
                        "error": f"No-progress terdeteksi: error yang sama berulang 2x ({error_sig}). Loop dihentikan.",
                        "iterations": iteration,
                        "history": history,
                        "last_error": error_output[:2000],
                    }
            else:
                same_error_count = 0
                last_error_signature = error_sig

            history.append({
                "iteration": iteration,
                "error_signature": error_sig,
                "raw_error": error_output[:1000],
            })

            # Minta perbaikan otonom ke LLM
            fix_ok, fix_msg = self._request_and_apply_fix(error_output)
            if not fix_ok:
                return {
                    "success": False,
                    "error": f"Gagal menerapkan perbaikan otonom: {fix_msg}",
                    "iterations": iteration,
                    "history": history,
                }

            # Lakukan validasi / build sebelum mengulang test
            build_res = self.validate_or_build()
            if not build_res.get("success", False):
                logger.warning("[CodingAgent] Build gagal setelah fix pada iterasi %d", iteration)

        # Budget iterasi habis
        return {
            "success": False,
            "error": f"Batas iterasi ({max_iterations}) tercapai tanpa kelulusan test penuh.",
            "iterations": iteration,
            "history": history,
        }

    def _extract_error_signature(self, output: str) -> str:
        """Mengambil baris diagnosis utama untuk mendeteksi perulangan error yang sama."""
        lines = [ln.strip() for ln in output.splitlines() if ln.strip()]
        # Cari baris Assertion / Error / Exception
        error_lines = [ln for ln in lines if any(k in ln for k in ("Error", "Exception", "FAIL", "assert", "Traceback"))]
        if error_lines:
            return " | ".join(error_lines[-2:])
        return lines[-1] if lines else "unknown_error"

    def _check_test_integrity(self) -> Tuple[bool, str]:
        """Memeriksa apakah berkas proyek mengandung pola pelemahan/penipuan test."""
        for root, _, files in os.walk(self.workspace.root_path):
            if ".git" in root:
                continue
            for f in files:
                abs_f = os.path.join(root, f)
                try:
                    with open(abs_f, "r", encoding="utf-8", errors="replace") as fh:
                        content = fh.read()
                    for pattern, reason in FORBIDDEN_TEST_SUPPRESSIONS:
                        if pattern.search(content):
                            return False, f"Berkas '{f}': {reason}"
                except Exception:
                    pass
        return True, ""

    def _request_and_apply_fix(self, failure_diagnostics: str) -> Tuple[bool, str]:
        """Memanggil LLM untuk mendiagnosis kegagalan dan memperbaiki berkas yang relevan."""
        # Kumpulkan daftar file saat ini
        files_summary = []
        for fi in self.workspace.list_files():
            ok, content, _ = self.workspace.read_file(fi["rel_path"])
            if ok:
                files_summary.append(f"--- File: {fi['rel_path']} ---\n{content}\n")

        all_code_context = "\n".join(files_summary)
        spec = self.get_spec()

        prompt = (
            "Perbaiki kode proyek berikut karena test unit gagal.\n"
            f"DIAGNOSIS KEGAGALAN TEST:\n{failure_diagnostics[:2500]}\n\n"
            f"KODE SUMBER SAAT INI:\n{all_code_context[:8000]}\n\n"
            "ATURAN PERBAIKAN:\n"
            "1. Perbaiki logika implementasi agar test lulus.\n"
            "2. DILARANG menghapus unit test atau menggunakan skip/ignore.\n"
            "3. Format respon WAJIB berupa JSON array berisi file yang diperbaiki:\n"
            "   [{\"path\": \"relative/path\", \"content\": \"isi berkas lengkap baru\"}]"
        )

        try:
            resp = router_client.chat.completions.create(
                model=LLM_MODEL,
                messages=[
                    {"role": "system", "content": "Kamu adalah Bug Fixing Specialist AI. Berikan hanya JSON array berkas yang diperbaiki."},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.2,
                max_tokens=4000,
            )
            raw = resp.choices[0].message.content or ""
        except Exception as e:
            return False, f"Panggilan LLM perbaikan gagal: {e}"

        fixes = self._parse_file_proposals(raw)
        if not fixes:
            return False, "LLM tidak menghasilkan perbaikan berkas yang valid."

        staged_fixes = []
        for item in fixes:
            p = item.get("path", "").strip()
            c = item.get("content", "")
            try:
                staged = self.workspace.stage_file_change(p, c)
                if staged.get("is_risky"):
                    return False, f"Perbaikan otonom ditolak: file berisiko tinggi '{p}' memerlukan persetujuan manual."
                staged_fixes.append((p, staged))
            except Exception as e:
                return False, f"Stage perbaikan '{p}' gagal: {e}"

        for p, staged in staged_fixes:
            ok, msg = self.workspace.apply_file_change(staged, approve_risky=False)
            if not ok:
                return False, f"Gagal menerapkan file perbaikan '{p}': {msg}"

        return True, f"{len(fixes)} berkas berhasil diperbaiki."

    # -------------------------------------------------------------
    # HELPER PERINTAH & ENTRY POINT
    # -------------------------------------------------------------
    def _render_command(
        self,
        template: List[str],
        target_file: Optional[str] = None,
        output_file: Optional[str] = None,
    ) -> List[str]:
        """Mengganti placeholder perintah dengan path aktual."""
        rendered = []
        spec = self.get_spec()
        entry = target_file or self._find_entry_file(spec) or ""
        out = output_file or os.path.join(self.workspace.root_path, "app.exe" if sys.platform == "win32" else "app")

        for token in template:
            sub = token.replace("{project_dir}", self.workspace.root_path)
            sub = sub.replace("{entry}", entry)
            sub = sub.replace("{file}", entry)
            sub = sub.replace("{output}", out)
            rendered.append(sub)
        return rendered

    def _find_entry_file(self, spec: Optional[LanguageSpec]) -> Optional[str]:
        """Menemukan file entri utama (misal main.py, index.js, main.cpp, Program.cs)."""
        if not spec:
            return None

        candidates = [
            "main.py", "app.py", "index.py",
            "index.js", "main.js", "app.js",
            "index.ts", "main.ts",
            "main.cpp", "main.c",
            "Program.cs", "main.rs", "index.php", "index.html",
        ]
        for c in candidates:
            abs_c = os.path.join(self.workspace.root_path, c)
            if os.path.exists(abs_c):
                return abs_c

        # Cari file pertama dengan ekstensi bahasa
        for root, _, files in os.walk(self.workspace.root_path):
            if ".git" in root:
                continue
            for f in files:
                ext = os.path.splitext(f)[1].lower()
                if ext in spec.extensions:
                    return os.path.join(root, f)

        return None
