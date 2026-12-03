"""Unit Test Suite untuk Mooie Multi-Language Coding Agent, Workspace Jail & Sandbox.

Mencakup:
1. Registri multi-bahasa & deteksi file berisiko
2. Workspace jail (traversal, NTFS ADS, Windows reserved, perlindungan file inti Mooie)
3. Sandboxed runner (clean env, Drive D caches, timeout, output cap, HTML/CSS validator)
4. Integritas test & autonomous self-fix loop (anti-cheating, no-progress detection, budget)
5. Web preview origin allowlist & sensor input form rahasia Playwright
6. Integrasi Skill Registry & API
"""
import os
import shutil
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

from skills.base import SkillContext, SkillPermission
from skills.registry import SkillRegistry
from skills.browser.privacy import (
    is_domain_forbidden,
    is_safe_input_selector,
    register_preview_origin,
    unregister_preview_origin,
)
from skills.browser.skill import BrowserSkill
from skills.coding.languages import (
    LanguageRegistry,
    LanguageSpec,
    get_language_registry,
)
from skills.coding.workspace import (
    ProjectWorkspace,
    PathSecurityError,
    WINDOWS_RESERVED_NAMES,
)
from skills.coding.sandbox import (
    SandboxRunner,
    get_clean_env,
    validate_html_content,
    validate_css_content,
)
from skills.coding.agent import CodingAgent, FORBIDDEN_TEST_SUPPRESSIONS
from skills.coding.skill import CodingSkill
from skills.coding.preview import PreviewManager
from modules.automation import detect_coding_intent, open_folder_in_vscode


class TestMultiLanguageRegistry(unittest.TestCase):
    """Pengujian katalog data-driven bahasa dan pendeteksi file berisiko."""

    def setUp(self):
        self.reg = LanguageRegistry()

    def test_all_10_required_languages_registered(self):
        expected_langs = ["cpp", "c", "csharp", "html", "css", "php", "javascript", "python", "typescript", "rust"]
        for lang in expected_langs:
            spec = self.reg.get(lang)
            self.assertIsNotNone(spec, f"Bahasa {lang} harus terdaftar di LanguageRegistry.")
            self.assertTrue(len(spec.extensions) > 0, f"Bahasa {lang} harus memiliki ekstensi.")

    def test_detect_language_by_extension(self):
        self.assertEqual(self.reg.detect_by_extension("main.cpp").id, "cpp")
        self.assertEqual(self.reg.detect_by_extension("program.c").id, "c")
        self.assertEqual(self.reg.detect_by_extension("App.cs").id, "csharp")
        self.assertEqual(self.reg.detect_by_extension("index.html").id, "html")
        self.assertEqual(self.reg.detect_by_extension("style.css").id, "css")
        self.assertEqual(self.reg.detect_by_extension("server.php").id, "php")
        self.assertEqual(self.reg.detect_by_extension("app.js").id, "javascript")
        self.assertEqual(self.reg.detect_by_extension("script.py").id, "python")
        self.assertEqual(self.reg.detect_by_extension("index.ts").id, "typescript")
        self.assertEqual(self.reg.detect_by_extension("main.rs").id, "rust")

    def test_risky_file_detection(self):
        # Global risky scripts
        self.assertTrue(self.reg.is_file_risky("run.bat")[0])
        self.assertTrue(self.reg.is_file_risky("deploy.ps1")[0])
        self.assertTrue(self.reg.is_file_risky("setup.sh")[0])
        self.assertTrue(self.reg.is_file_risky(".npmrc")[0])

        # Per-language manifests & build configs
        self.assertTrue(self.reg.is_file_risky("package.json")[0])
        self.assertTrue(self.reg.is_file_risky("Cargo.toml")[0])
        self.assertTrue(self.reg.is_file_risky("build.rs")[0])
        self.assertTrue(self.reg.is_file_risky("CMakeLists.txt")[0])
        self.assertTrue(self.reg.is_file_risky("App.csproj")[0])
        self.assertTrue(self.reg.is_file_risky("composer.json")[0])
        self.assertTrue(self.reg.is_file_risky("setup.py")[0])

        # Safe normal source files
        self.assertFalse(self.reg.is_file_risky("main.py")[0])
        self.assertFalse(self.reg.is_file_risky("index.js")[0])
        self.assertFalse(self.reg.is_file_risky("style.css")[0])

    def test_extensibility_register_new_language(self):
        go_spec = LanguageSpec(
            id="go",
            display_name="Go",
            extensions=[".go"],
            manifest_files=["go.mod", "go.sum"],
            risky_patterns=["go.mod"],
        )
        self.reg.register(go_spec)
        self.assertIsNotNone(self.reg.get("go"))
        self.assertEqual(self.reg.detect_by_extension("main.go").id, "go")
        self.assertTrue(self.reg.is_file_risky("go.mod")[0])


class TestWorkspaceJailAndSecurity(unittest.TestCase):
    """Pengujian keamanan jail folder, penolakan path traversal, ADS, dan reserved names."""

    def setUp(self):
        self.temp_root = tempfile.mkdtemp()
        self.ws = ProjectWorkspace("test_proj", root_dir=self.temp_root)

    def tearDown(self):
        shutil.rmtree(self.temp_root, ignore_errors=True)

    def test_path_traversal_blocked(self):
        traversals = [
            "../outside.txt",
            "../../server.py",
            "src/../../outside.txt",
            "/absolute/path/file.txt",
            "C:\\Windows\\System32\\cmd.exe",
        ]
        for p in traversals:
            safe, _, reason = self.ws.validate_relative_path(p)
            self.assertFalse(safe, f"Path traversal '{p}' harus diblokir.")

    def test_ntfs_ads_blocked(self):
        ads_paths = [
            "file.txt:hidden_stream",
            "src/app.py:stream",
            "test.js:$DATA",
        ]
        for p in ads_paths:
            safe, _, reason = self.ws.validate_relative_path(p)
            self.assertFalse(safe, f"NTFS ADS '{p}' harus diblokir.")
            self.assertIn("Alternate Data Streams", reason)

    def test_windows_reserved_names_blocked(self):
        for name in ["CON", "PRN", "AUX", "NUL", "COM1", "LPT1"]:
            safe, _, reason = self.ws.validate_relative_path(f"{name}.txt")
            self.assertFalse(safe, f"Windows reserved device '{name}' harus diblokir.")

    def test_trailing_dot_and_space_blocked(self):
        bad_paths = ["file.txt ", "file.txt.", "subfolder /file.txt"]
        for p in bad_paths:
            safe, _, reason = self.ws.validate_relative_path(p)
            self.assertFalse(safe, f"Trailing space/dot '{p}' harus diblokir.")

    def test_protects_mooie_core_files(self):
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        mooie_core = os.path.abspath(os.path.join(repo_root, "server.py"))
        safe, _, reason = self.ws.validate_relative_path(mooie_core)
        self.assertFalse(safe, "Akses ke file server.py Mooie harus ditolak.")

    def test_stage_diff_and_risky_flagging(self):
        # Normal safe file
        stage_safe = self.ws.stage_file_change("src/index.js", "console.log('hi');")
        self.assertFalse(stage_safe["is_risky"])
        self.assertTrue(stage_safe["is_new"])
        self.assertIn("+console.log('hi');", stage_safe["diff"])

        # Risky file
        stage_risky = self.ws.stage_file_change("package.json", '{"name": "test"}')
        self.assertTrue(stage_risky["is_risky"])

    def test_apply_and_git_snapshot_rollback(self):
        stage_file = self.ws.stage_file_change("hello.py", "print('version 1')\n")
        ok, _ = self.ws.apply_file_change(stage_file)
        self.assertTrue(ok)
        snap1 = self.ws.create_snapshot("v1")

        # Modifikasi file ke v2
        stage_v2 = self.ws.stage_file_change("hello.py", "print('version 2')\n")
        self.ws.apply_file_change(stage_v2)
        ok_read, content, _ = self.ws.read_file("hello.py")
        self.assertIn("version 2", content)

        # Rollback ke snapshot v1
        ok_roll, _ = self.ws.rollback(snap1)
        if ok_roll:
            _, content_restored, _ = self.ws.read_file("hello.py")
            self.assertIn("version 1", content_restored)

    def test_reject_binary_files(self):
        binary_content = "text\0nullbyte"
        with self.assertRaises(ValueError):
            self.ws.stage_file_change("blob.dat", binary_content)


class TestSandboxRunner(unittest.TestCase):
    """Pengujian isolasi environment, batas timeout, Drive D caches, dan validator HTML/CSS."""

    def test_clean_env_scrubs_secrets(self):
        with patch.dict(os.environ, {
            "OPENAI_API_KEY": "sk-secret123",
            "GROQ_API_KEY": "gsk-secret456",
            "FISH_API_KEY": "fish-secret789",
            "MOOIE_CUSTOM_SECRET": "mooie-secret",
            "NINEROUTER_API_KEY": "9r-secret",
        }):
            clean = get_clean_env()
            self.assertNotIn("OPENAI_API_KEY", clean)
            self.assertNotIn("GROQ_API_KEY", clean)
            self.assertNotIn("FISH_API_KEY", clean)
            self.assertNotIn("MOOIE_CUSTOM_SECRET", clean)
            self.assertNotIn("NINEROUTER_API_KEY", clean)
            # Pastikan cache menunjuk ke Drive D
            self.assertTrue(clean["PIP_CACHE_DIR"].startswith("D:"))
            self.assertTrue(clean["NPM_CONFIG_CACHE"].startswith("D:"))
            self.assertTrue(clean["CARGO_HOME"].startswith("D:"))

    def test_html_syntax_validation(self):
        valid_html = "<!DOCTYPE html><html><head><title>App</title></head><body><h1>Hello</h1><p>Test</p></body></html>"
        ok, msg = validate_html_content(valid_html)
        self.assertTrue(ok, f"Valid HTML gagal: {msg}")

        invalid_html = "<html><body><div><p>Unclosed paragraph</div></body></html>"
        bad, msg = validate_html_content(invalid_html)
        self.assertFalse(bad, "Invalid HTML harus gagal validasi.")

    def test_css_syntax_validation(self):
        valid_css = "body { margin: 0; padding: 10px; } .card { color: #333; }"
        ok, msg = validate_css_content(valid_css)
        self.assertTrue(ok, f"Valid CSS gagal: {msg}")

        invalid_css = "body { margin: 0; padding: 10px; .card { color: #333; }"
        bad, msg = validate_css_content(invalid_css)
        self.assertFalse(bad, "Unbalanced CSS harus gagal validasi.")

    def test_sandbox_timeout_enforcement(self):
        temp_dir = tempfile.mkdtemp()
        try:
            runner = SandboxRunner(temp_dir)
            import sys
            # Jalankan sleep 5 detik dengan timeout 1 detik
            res = runner.run_command(
                [sys.executable, "-c", "import time; time.sleep(5)"],
                timeout=1,
            )
            self.assertTrue(res["timed_out"])
            self.assertFalse(res["success"])
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


class TestTestIntegrityAndSelfFix(unittest.TestCase):
    """Pengujian test integrity checks (anti-cheating) dan no-progress loop detection."""

    def test_forbidden_test_suppression_patterns(self):
        bad_snippets = [
            ("@unittest.skip('temporarily broken')", "decorator @skip"),
            ("@pytest.mark.skip(reason='bypass')", "pytest skip"),
            ("test.skip('failing test')", "test.skip"),
            ("npm test -- --passWithNoTests", "--passWithNoTests"),
            ("// @ts-ignore ignore error", "@ts-ignore"),
            ("x = None # type: ignore", "# type: ignore"),
            ("try:\n    do_something()\nexcept Exception: pass", "except: pass"),
            ("try { doSomething(); } catch (err) {}", "catch"),
        ]
        for snippet, label in bad_snippets:
            matched = False
            for pat, reason in FORBIDDEN_TEST_SUPPRESSIONS:
                if pat.search(snippet):
                    matched = True
                    break
            self.assertTrue(matched, f"Pola pelemahan test '{label}' harus terdeteksi.")

    def test_no_progress_detection_terminates_loop(self):
        temp_dir = tempfile.mkdtemp()
        try:
            ws = ProjectWorkspace("test_np", root_dir=temp_dir)
            agent = CodingAgent("test_np")
            agent.workspace = ws

            # Buat test yang gagal konsisten
            ws.stage_file_change("calc.py", "def add(a, b): return a - b\n")
            ws.apply_file_change(ws.stage_file_change("calc.py", "def add(a, b): return a - b\n"))

            test_content = (
                "import unittest\nfrom calc import add\n\n"
                "class TestCalc(unittest.TestCase):\n"
                "    def test_add(self):\n"
                "        self.assertEqual(add(2, 3), 5)\n\n"
                "if __name__ == '__main__':\n    unittest.main()\n"
            )
            ws.apply_file_change(ws.stage_file_change("test_calc.py", test_content))

            # Mock LLM fix agar menghasilkan kode yang gagal dengan error identik 2x
            with patch.object(agent, "_request_and_apply_fix", return_value=(True, "fixed")):
                res = agent.run_tests_and_self_fix(max_iterations=5, approve_test_run=True)
                self.assertFalse(res["success"])
                self.assertIn("No-progress", res["error"])
                self.assertLessEqual(res["iterations"], 3)
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


class TestWebPreviewAndBrowserSecurity(unittest.TestCase):
    """Pengujian exact loopback preview origin allowlist dan sensor field sensitif Playwright."""

    def test_preview_origin_exact_allowlist(self):
        origin = "http://127.0.0.1:45678"
        register_preview_origin(origin)

        # Origin terdaftar harus diizinkan
        blocked, reason = is_domain_forbidden(origin)
        self.assertFalse(blocked, f"Preview origin {origin} harus diizinkan: {reason}")

        # Port lain pada localhost TETAP HARUS DIBLOKIR
        blocked_other, _ = is_domain_forbidden("http://127.0.0.1:8000")
        self.assertTrue(blocked_other, "Port localhost 8000 lain harus tetap diblokir.")

        # IP privat lain tetap diblokir
        blocked_lan, _ = is_domain_forbidden("http://192.168.1.1")
        self.assertTrue(blocked_lan, "IP privat 192.168.1.1 harus tetap diblokir.")

        # Setelah dicabut, preview origin kembali diblokir
        unregister_preview_origin(origin)
        blocked_revoked, _ = is_domain_forbidden(origin)
        self.assertTrue(blocked_revoked, "Setelah unregister, origin harus kembali diblokir.")

    def test_sensitive_input_fields_blocked(self):
        bad_selectors = [
            "input[name='password']",
            "#user_pin",
            "input#cvv",
            "input[name='otp_code']",
            "input.creditcard-input",
            "input#auth_token",
            "input[name='user_secret']",
            "form.login-form input[type='text']",
        ]
        for sel in bad_selectors:
            safe, reason = is_safe_input_selector(sel)
            self.assertFalse(safe, f"Selector sensitif '{sel}' harus ditolak demi privasi.")

        safe_selectors = [
            "input#search-box",
            "textarea.code-editor",
            "#project_name",
            "input[name='username']",
        ]
        for sel in safe_selectors:
            safe, reason = is_safe_input_selector(sel)
            self.assertTrue(safe, f"Selector normal '{sel}' harus diizinkan: {reason}")


class TestCodingSkillRegistrationAndExecution(unittest.TestCase):
    """Pengujian CodingSkill di dalam SkillRegistry Mooie."""

    def setUp(self):
        self.registry = SkillRegistry()
        self.temp_root = tempfile.mkdtemp()
        self.skill = CodingSkill(workspace_root=self.temp_root)
        self.registry.register(self.skill)

    def tearDown(self):
        shutil.rmtree(self.temp_root, ignore_errors=True)

    def test_skill_registered_with_correct_permissions(self):
        registered = self.registry.get("coding")
        self.assertIsNotNone(registered)
        perms = {p.value for p in registered.permissions}
        self.assertIn("workspace:read", perms)
        self.assertIn("workspace:write", perms)
        self.assertIn("code:validate", perms)
        self.assertIn("code:test", perms)

    def test_toolchain_action(self):
        ctx = SkillContext(caller="test", is_admin=True)
        res = self.registry.execute("coding", context=ctx, action="toolchains")
        self.assertTrue(res.success)
        self.assertIn("toolchains", res.data)
        self.assertEqual(len(res.data["toolchains"]), 10)

    def test_list_projects_action(self):
        ctx = SkillContext(caller="test", is_admin=True)
        res = self.registry.execute("coding", context=ctx, action="list_projects")
        self.assertTrue(res.success)
        self.assertIn("projects", res.data)


class TestNaturalLanguageCodingIntent(unittest.TestCase):
    """Pengujian deteksi bahasa alami dan integrasi pembukaan proyek di VS Code."""

    def test_detect_portfolio_request_with_vscode(self):
        query = "Mooie buatkan saya codingan website portofolio di drive D folder testing vscode"
        intent = detect_coding_intent(query)
        self.assertIsNotNone(intent)
        self.assertEqual(intent["project_name"], "website_portofolio")
        self.assertTrue(intent["open_vscode"])
        self.assertEqual(intent["language"], "html")

    def test_detect_python_calculator(self):
        query = "buatkan kode python kalkulator sederhana"
        intent = detect_coding_intent(query)
        self.assertIsNotNone(intent)
        self.assertIn("kalkulator", intent["project_name"])
        self.assertEqual(intent["language"], "python")
        self.assertFalse(intent["open_vscode"])

    def test_detect_javascript_todo_app(self):
        query = "tolong buatkan aplikasi todo list pakai javascript di vscode"
        intent = detect_coding_intent(query)
        self.assertIsNotNone(intent)
        self.assertEqual(intent["language"], "javascript")
        self.assertTrue(intent["open_vscode"])

    def test_ignore_casual_chat(self):
        casual_queries = [
            "halo cantik apa kabar",
            "ceritakan lelucon lucu dong",
            "lagi ngapain sekarang",
            "selamat pagi Mooie",
        ]
        for q in casual_queries:
            self.assertIsNone(detect_coding_intent(q), f"Obrolan santai '{q}' tidak boleh terdeteksi sebagai coding.")

    def test_open_folder_in_vscode_validation(self):
        # Folder tidak valid -> False
        self.assertFalse(open_folder_in_vscode("D:\\non_existent_folder_xyz_123"))

        # Folder valid
        temp_d = tempfile.mkdtemp()
        try:
            with patch("subprocess.Popen") as mock_popen:
                res = open_folder_in_vscode(temp_d)
                self.assertTrue(res)
                mock_popen.assert_called_once()
        finally:
            shutil.rmtree(temp_d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
