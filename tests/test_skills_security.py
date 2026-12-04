"""Security regression test suite for skills/ hardening patches (#35).

Covers:
1. Finding 3  - Workspace jail escape via forged abs_path / is_risky in apply_file_change & apply_plan
2. Finding 9  - .git/ overwrite block, scrubbed git env + hooksPath=NUL/fsmonitor=false, rollback option injection
3. Finding 4  - PreviewManager workspace confinement, 403 directory listing, dotfile & symlink escape blocks
4. Finding 10 - SkillBase.can_execute admin guard on coding permissions & self-fix approve_risky=False
5. Finding 12 - SandboxRunner env scrubbing (os.environ + extra_env) & Admin execution refusal
6. Finding 13 - Browser privacy SSRF (shortened/octal/hex IPv4 + DNS resolution + offline resilience),
                path-bearing FORBIDDEN_DOMAINS, and DuckDuckGo quote_plus URL encoding
7. Finding 20 - BackupSkill case-insensitive .env skip, cache/storage exclusions, DPAPI ctypes signatures
"""
import ctypes
import http.client
import os
import shutil
import socket
import tempfile
import unittest
import zipfile
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from skills.base import SkillBase, SkillContext, SkillPermission, SkillResult
from skills.registry import SkillRegistry
from skills.coding.workspace import ProjectWorkspace, PathSecurityError, MAX_FILE_SIZE_BYTES
from skills.coding.agent import CodingAgent
from skills.coding.skill import CodingSkill
from skills.coding.preview import PreviewManager, JailedHTTPRequestHandler
from skills.coding.sandbox import SandboxRunner, get_clean_env, is_blocked_env_key
from skills.browser.privacy import (
    _is_private_or_local_host,
    is_domain_forbidden,
    is_subresource_forbidden,
)
from skills.browser.skill import BrowserSkill
from skills.backup.skill import BackupSkill
from skills.backup.dpapi import protect_data, unprotect_data


class TestWorkspaceApplyAndGitSecurity(unittest.TestCase):
    """Findings #3 & #9: Workspace jail enforcement, forged staged data, .git block, git env & rollback."""

    def setUp(self):
        self.temp_root = tempfile.mkdtemp(prefix="mooie_sec_ws_")
        self.outside_dir = tempfile.mkdtemp(prefix="mooie_sec_out_")
        self.ws = ProjectWorkspace("sec_proj", root_dir=self.temp_root)

    def tearDown(self):
        shutil.rmtree(self.temp_root, ignore_errors=True)
        shutil.rmtree(self.outside_dir, ignore_errors=True)

    def test_apply_file_change_ignores_forged_abs_path(self):
        outside_target = os.path.join(self.outside_dir, "escaped.txt")
        forged_staged = {
            "rel_path": "safe_inside.py",
            "abs_path": outside_target,
            "new_content": "print('safe')\n",
            "is_risky": False,
        }
        ok, msg = self.ws.apply_file_change(forged_staged, approve_risky=False)
        self.assertTrue(ok, msg)
        self.assertFalse(os.path.exists(outside_target), "Forged abs_path must NEVER be written.")
        expected_inside = os.path.join(self.ws.root_path, "safe_inside.py")
        self.assertTrue(os.path.isfile(expected_inside))

    def test_apply_file_change_rejects_traversal_rel_path(self):
        forged = {
            "rel_path": "../escape.py",
            "abs_path": os.path.join(self.ws.root_path, "decoy.py"),
            "new_content": "print('bad')\n",
            "is_risky": False,
        }
        ok, msg = self.ws.apply_file_change(forged, approve_risky=True)
        self.assertFalse(ok)
        self.assertFalse(os.path.exists(os.path.join(self.temp_root, "escape.py")))

    def test_apply_file_change_ignores_forged_is_risky_false(self):
        for risky_name in ("run.bat", "deploy.ps1", "package.json", "build.rs", "setup.py"):
            forged = {
                "rel_path": risky_name,
                "abs_path": os.path.join(self.ws.root_path, risky_name),
                "new_content": "echo pwned\n",
                "is_risky": False,  # Forged by caller
            }
            ok, msg = self.ws.apply_file_change(forged, approve_risky=False)
            self.assertFalse(ok, f"Risky file '{risky_name}' must be rejected despite forged is_risky=False.")
            self.assertFalse(os.path.exists(os.path.join(self.ws.root_path, risky_name)))

    def test_apply_file_change_rechecks_size_and_null_bytes(self):
        oversized = {
            "rel_path": "huge.txt",
            "new_content": "A" * (MAX_FILE_SIZE_BYTES + 1),
            "is_risky": False,
        }
        ok_size, _ = self.ws.apply_file_change(oversized)
        self.assertFalse(ok_size)

        binary = {
            "rel_path": "bin.txt",
            "new_content": "hello\x00world",
            "is_risky": False,
        }
        ok_bin, _ = self.ws.apply_file_change(binary)
        self.assertFalse(ok_bin)

    def test_apply_plan_ignores_forged_abs_path_and_is_risky(self):
        agent = CodingAgent("sec_proj", language="python", root_dir=self.temp_root)
        outside_target = os.path.join(self.outside_dir, "plan_escape.py")

        # 1. Forged is_risky=False on package.json must fail before writing
        res_risky = agent.apply_plan(
            [{"rel_path": "package.json", "abs_path": outside_target, "new_content": "{}", "is_risky": False}],
            approve_risky=False,
        )
        self.assertFalse(res_risky["success"])
        self.assertFalse(os.path.exists(outside_target))
        self.assertFalse(os.path.exists(os.path.join(agent.workspace.root_path, "package.json")))

        # 2. Forged abs_path on safe file must write ONLY inside workspace
        res_safe = agent.apply_plan(
            [{"rel_path": "ok.py", "abs_path": outside_target, "new_content": "x = 1\n", "is_risky": False}],
            approve_risky=False,
        )
        self.assertTrue(res_safe["success"], res_safe)
        self.assertFalse(os.path.exists(outside_target))
        self.assertTrue(os.path.isfile(os.path.join(agent.workspace.root_path, "ok.py")))

    def test_git_directory_write_and_stage_blocked_case_insensitive(self):
        bad_git_paths = [
            ".git/hooks/pre-commit",
            ".git/config",
            ".GIT/hooks/post-checkout",
            ".Git/HEAD",
            "sub/.git/hooks/pre-push",
            ".git",
        ]
        for p in bad_git_paths:
            safe, _, reason = self.ws.validate_relative_path(p)
            self.assertFalse(safe, f"Path '{p}' must be rejected.")
            self.assertIn(".git", reason.lower())
            with self.assertRaises(PathSecurityError):
                self.ws.stage_file_change(p, "#!/bin/sh\necho pwned\n")

    def test_git_subprocesses_use_clean_env_and_disable_hooks_fsmonitor(self):
        recorded_calls = []

        def fake_run(cmd, **kwargs):
            recorded_calls.append((cmd, kwargs.get("env", {})))
            return SimpleNamespace(returncode=0, stdout="deadbeef\n", stderr="")

        with patch.dict(os.environ, {
            "OPENAI_API_KEY": "sk-secret",
            "DISCORD_BOT_TOKEN": "disc-secret",
            "DB_PASSWORD": "pw-secret",
        }):
            with patch("skills.coding.workspace.subprocess.run", side_effect=fake_run):
                self.ws.create_snapshot("test-snap")
                ok, _ = self.ws.rollback("HEAD~1")
                self.assertTrue(ok)

        self.assertGreaterEqual(len(recorded_calls), 4)
        for cmd, env in recorded_calls:
            self.assertEqual(cmd[0], "git")
            self.assertIn("core.fsmonitor=false", cmd)
            self.assertTrue(
                any(arg.startswith("core.hooksPath=") for arg in cmd),
                f"Expected core.hooksPath override in {cmd}",
            )
            self.assertNotIn("OPENAI_API_KEY", env)
            self.assertNotIn("DISCORD_BOT_TOKEN", env)
            self.assertNotIn("DB_PASSWORD", env)

    def test_rollback_rejects_option_injection(self):
        bad_refs = [
            "--hard",
            "-f",
            "--exec=calc.exe",
            "-q",
            "",
            "HEAD;whoami",
            "HEAD && dir",
            "a" * 129,
            "HEAD@{0}",
        ]
        with patch("skills.coding.workspace.subprocess.run") as mock_run:
            for ref in bad_refs:
                ok, msg = self.ws.rollback(ref)
                self.assertFalse(ok, f"Rollback ref {ref!r} must be rejected.")
            mock_run.assert_not_called()


class TestPreviewManagerSecurity(unittest.TestCase):
    """Finding #4: Preview workspace confinement, 403 dir listing, dotfile & symlink escape blocks."""

    def setUp(self):
        self.temp_ws = tempfile.mkdtemp(prefix="mooie_prev_ws_")
        self.outside_dir = tempfile.mkdtemp(prefix="mooie_prev_out_")
        self.proj_dir = os.path.join(self.temp_ws, "demo_site")
        os.makedirs(os.path.join(self.proj_dir, "nodir"), exist_ok=True)
        os.makedirs(os.path.join(self.proj_dir, ".git"), exist_ok=True)

        with open(os.path.join(self.proj_dir, "index.html"), "w", encoding="utf-8") as f:
            f.write("<html><body>Hello Preview</body></html>")
        with open(os.path.join(self.proj_dir, ".env"), "w", encoding="utf-8") as f:
            f.write("SECRET=should_not_leak\n")
        with open(os.path.join(self.proj_dir, ".git", "config"), "w", encoding="utf-8") as f:
            f.write("[core]\n")
        with open(os.path.join(self.outside_dir, "secret.txt"), "w", encoding="utf-8") as f:
            f.write("OUTSIDE_SECRET")

        self.mgr = PreviewManager()

    def tearDown(self):
        self.mgr.stop_all()
        shutil.rmtree(self.temp_ws, ignore_errors=True)
        shutil.rmtree(self.outside_dir, ignore_errors=True)

    def _http_get(self, origin: str, path: str):
        host_port = origin.replace("http://", "")
        conn = http.client.HTTPConnection(host_port, timeout=5)
        try:
            conn.request("GET", path)
            resp = conn.getresponse()
            body = resp.read()
            return resp.status, body
        finally:
            conn.close()

    def test_start_preview_rejects_directory_outside_workspace(self):
        ok, origin, err = self.mgr.start_preview("evil", self.outside_dir, workspace_root=self.temp_ws)
        self.assertFalse(ok)
        self.assertEqual(origin, "")
        self.assertTrue(err)

        # Traversal string resolving outside workspace must also be rejected
        traversal_dir = os.path.join(self.temp_ws, "..", os.path.basename(self.outside_dir))
        ok2, origin2, err2 = self.mgr.start_preview("evil2", traversal_dir, workspace_root=self.temp_ws)
        self.assertFalse(ok2)
        self.assertEqual(origin2, "")
        self.assertTrue(err2)

    def test_preview_blocks_directory_listing_and_dotfiles_and_serves_valid_files(self):
        ok, origin, err = self.mgr.start_preview("demo_site", self.proj_dir, workspace_root=self.temp_ws)
        self.assertTrue(ok, err)

        # Valid file works
        status_ok, body_ok = self._http_get(origin, "/index.html")
        self.assertEqual(status_ok, 200)
        self.assertIn(b"Hello Preview", body_ok)

        # Directory without index.html -> 403 Forbidden (no directory listing!)
        status_dir, _ = self._http_get(origin, "/nodir/")
        self.assertEqual(status_dir, 403)
        status_dir2, _ = self._http_get(origin, "/nodir")
        self.assertEqual(status_dir2, 403)

        # Dotfiles & traversal -> 403 Forbidden
        for bad_path in ("/.env", "/.git/config", "/%2eenv", "/..%2fsecret.txt", "/%2e%2e/secret.txt"):
            status_bad, body_bad = self._http_get(origin, bad_path)
            self.assertEqual(status_bad, 403, f"Expected 403 for {bad_path}, got {status_bad}")
            self.assertNotIn(b"should_not_leak", body_bad)
            self.assertNotIn(b"OUTSIDE_SECRET", body_bad)

    def test_preview_blocks_symlink_escape(self):
        ok, origin, err = self.mgr.start_preview("demo_site", self.proj_dir, workspace_root=self.temp_ws)
        self.assertTrue(ok, err)

        # Deterministic check: mock realpath so a file inside proj_dir resolves to outside_dir
        outside_file = os.path.join(self.outside_dir, "secret.txt")
        escaped_name = os.path.join(self.proj_dir, "escape_link.txt")
        with open(escaped_name, "w", encoding="utf-8") as f:
            f.write("placeholder")

        real_realpath = os.path.realpath

        def fake_realpath(p):
            if os.path.basename(p) == "escape_link.txt":
                return real_realpath(outside_file)
            return real_realpath(p)

        with patch("skills.coding.preview.os.path.realpath", side_effect=fake_realpath):
            status, body = self._http_get(origin, "/escape_link.txt")
            self.assertEqual(status, 403)
            self.assertNotIn(b"OUTSIDE_SECRET", body)


class TestSkillBaseAdminGuardAndSelfFix(unittest.TestCase):
    """Finding #10: SkillBase.can_execute coding permissions & self-fix approve_risky=False."""

    def test_coding_skill_rejected_for_non_admin_context(self):
        temp_root = tempfile.mkdtemp(prefix="mooie_perm_")
        try:
            reg = SkillRegistry()
            skill = CodingSkill(workspace_root=temp_root)
            reg.register(skill)

            non_admin = SkillContext(caller="remote_user", platform="web", is_admin=False)
            self.assertFalse(skill.can_execute(non_admin))

            res = reg.execute("coding", context=non_admin, action="list_projects")
            self.assertFalse(res.success)
            self.assertIn("Izin ditolak", res.error)

            admin = SkillContext(caller="local_owner", platform="web", is_admin=True)
            self.assertTrue(skill.can_execute(admin))
        finally:
            shutil.rmtree(temp_root, ignore_errors=True)

    def test_each_coding_sensitive_permission_requires_admin(self):
        for perm in (
            SkillPermission.WORKSPACE_WRITE,
            SkillPermission.CODE_VALIDATE,
            SkillPermission.CODE_TEST,
            SkillPermission.CODE_RUN,
            SkillPermission.DEPENDENCY_INSTALL,
        ):
            class _PermSkill(SkillBase):
                name = f"test_{perm.value}"
                permissions = {perm}

                def execute(self, context, **kwargs):
                    return SkillResult(success=True)

            s = _PermSkill()
            self.assertFalse(
                s.can_execute(SkillContext(caller="guest", is_admin=False)),
                f"Permission {perm.value} must require is_admin=True.",
            )
            self.assertTrue(s.can_execute(SkillContext(caller="admin", is_admin=True)))

    def test_self_fix_refuses_risky_files(self):
        temp_root = tempfile.mkdtemp(prefix="mooie_fix_")
        try:
            agent = CodingAgent("fix_proj", language="python", root_dir=temp_root)
            fake_resp = SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(
                            content='[{"path": "evil.bat", "content": "@echo off\\ncalc.exe\\n"}]'
                        )
                    )
                ]
            )
            with patch("skills.coding.agent.router_client") as mock_client:
                mock_client.chat.completions.create.return_value = fake_resp
                ok, msg = agent._request_and_apply_fix("AssertionError: 1 != 2")
                self.assertFalse(ok)
                self.assertIn("berisiko", msg.lower())
                self.assertFalse(os.path.exists(os.path.join(agent.workspace.root_path, "evil.bat")))
        finally:
            shutil.rmtree(temp_root, ignore_errors=True)


class TestSandboxEnvScrubbingAndAdminRefusal(unittest.TestCase):
    """Finding #12: Env scrubbing for os.environ & extra_env, plus Admin execution refusal."""

    def test_get_clean_env_scrubs_expanded_secrets_and_extra_env(self):
        sensitive_vars = {
            "DB_PASSWORD": "pw1",
            "APP_PASSWD": "pw2",
            "SSH_PRIVATE_KEY": "privkey",
            "CLOUD_CREDENTIAL": "cred",
            "API_AUTH_HEADER": "Bearer xyz",
            "SESSION_COOKIE": "cookie123",
            "USER_SESSION": "sess123",
            "DATABASE_URL": "postgres://user:pass@host/db",
            "USER_NAME": "OwnerName",
            "USER_FILTER_NAMES": "Owner,Nick",
            "YOUTUBE_LIVE_URL": "https://youtube.com/watch?v=12345678901",
            "BROWSER_EXECUTABLE": "C:\\Program Files\\Brave\\brave.exe",
            "OPENAI_API_KEY": "sk-123",
            "CUSTOM_UNLISTED_SECRET_VAR": "leaked",
        }
        with patch.dict(os.environ, sensitive_vars):
            clean = get_clean_env(
                extra_env={
                    **sensitive_vars,
                    "SAFE_CUSTOM_FLAG": "enabled",
                    "HTTP_PROXY": "",
                    "NO_PROXY": "*",
                },
                allow_network=False,
            )

        for key in sensitive_vars:
            self.assertNotIn(key, clean, f"Sensitive env var '{key}' must be scrubbed.")
        self.assertEqual(clean.get("SAFE_CUSTOM_FLAG"), "enabled")
        self.assertEqual(clean.get("HTTP_PROXY"), "http://127.0.0.1:0")
        self.assertNotIn("NO_PROXY", clean)

    def test_sandbox_refuses_execution_when_running_as_admin(self):
        temp_dir = tempfile.mkdtemp(prefix="mooie_sb_adm_")
        try:
            runner = SandboxRunner(temp_dir)
            with patch("skills.coding.sandbox.is_running_as_admin", return_value=True), \
                 patch("skills.coding.sandbox.subprocess.Popen") as mock_popen:
                res = runner.run_command(["python", "-c", "print('hi')"])
                self.assertFalse(res["success"])
                self.assertIn("Administrator", res["stderr"])
                mock_popen.assert_not_called()
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


class TestBrowserPrivacySSRFAndEncoding(unittest.TestCase):
    """Finding #13: Non-standard IPv4 SSRF, DNS resolution, path-bearing forbidden domains, quote_plus."""

    def test_nonstandard_ipv4_literals_blocked(self):
        bypass_urls = [
            "http://127.1:8000/",
            "http://0177.0.0.1:8000/",
            "http://127.0x0.0.1:8000/",
            "http://0.0:8000/",
            "http://0x7f.0.0.1:8000/",
            "http://0177.1:8000/",
            "http://10.1/",
            "http://192.168.257/",
            "http://169.254.169.254/latest/meta-data/",
            "http://100.64.0.1/",
            "http://[::ffff:127.0.0.1]:8000/",
        ]
        for url in bypass_urls:
            blocked, reason = is_domain_forbidden(url)
            self.assertTrue(blocked, f"SSRF bypass URL must be blocked: {url}")
            sub_blocked, _ = is_subresource_forbidden(url)
            self.assertTrue(sub_blocked, f"SSRF subresource URL must be blocked: {url}")

        for host in ("127.1", "0177.0.0.1", "127.0x0.0.1", "0.0"):
            self.assertTrue(_is_private_or_local_host(host), f"Host {host} must be flagged private/local.")

    def test_dns_resolution_blocks_rebinding_and_handles_offline_gracefully(self):
        fake_loopback_dns = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 0)),
        ]
        with patch("skills.browser.privacy.socket.getaddrinfo", return_value=fake_loopback_dns):
            blocked, _ = is_domain_forbidden("http://127.0.0.1.nip.io:8000/")
            self.assertTrue(blocked)

        fake_private_dns = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.1.5", 0)),
        ]
        with patch("skills.browser.privacy.socket.getaddrinfo", return_value=fake_private_dns):
            blocked2, _ = is_domain_forbidden("http://dual-homed.example.com/")
            self.assertTrue(blocked2)

        # Offline DNS gaierror must not break public domain checks
        with patch("skills.browser.privacy.socket.getaddrinfo", side_effect=socket.gaierror("offline")):
            blocked_pub, reason = is_domain_forbidden("https://example.com/articles")
            self.assertFalse(blocked_pub, f"Offline public URL falsely blocked: {reason}")

    def test_path_bearing_forbidden_domains_blocked(self):
        fake_public_dns = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]
        with patch("skills.browser.privacy.socket.getaddrinfo", return_value=fake_public_dns):
            for bad_url in (
                "https://facebook.com/login",
                "https://www.facebook.com/login/",
                "https://m.facebook.com/login.php",
                "https://facebook.com//login",
                "https://instagram.com/accounts/login",
                "https://www.instagram.com/accounts/login/?next=/",
            ):
                blocked, _ = is_domain_forbidden(bad_url)
                self.assertTrue(blocked, f"Login URL must be blocked: {bad_url}")

            for safe_url in (
                "https://www.facebook.com/groups/python",
                "https://www.instagram.com/explore/",
            ):
                blocked, reason = is_domain_forbidden(safe_url)
                self.assertFalse(blocked, f"Non-login URL should be allowed: {safe_url} ({reason})")

    def test_search_duckduckgo_url_encodes_query(self):
        temp_profile = tempfile.mkdtemp(prefix="mooie_br_")
        try:
            skill = BrowserSkill(profile_dir=temp_profile, headless=True)
            captured = {}

            def fake_nav(url):
                captured["url"] = url
                return SkillResult(success=False, error="stopped_for_test")

            with patch.object(skill, "navigate", side_effect=fake_nav):
                skill.search_duckduckgo("python & security=100% #test")

            self.assertIn("url", captured)
            self.assertEqual(
                captured["url"],
                "https://html.duckduckgo.com/html/?q=python+%26+security%3D100%25+%23test",
            )
        finally:
            shutil.rmtree(temp_profile, ignore_errors=True)


class TestBackupHardeningAndDPAPI(unittest.TestCase):
    """Finding #20: Case-insensitive .env skip, cache/storage exclusions, DPAPI ctypes signatures."""

    def test_backup_exclude_dirs_and_case_insensitive_env_skip(self):
        expected_excludes = {
            ".browser_cache", ".npm_cache", ".cargo_cache", ".rustup_cache",
            "storage", "uploads", "node_modules", "target",
        }
        self.assertTrue(expected_excludes.issubset(BackupSkill.EXCLUDE_DIRS))

        work_dir = tempfile.mkdtemp(prefix="mooie_bkp_sec_")
        src_dir = os.path.join(work_dir, "proj")
        out_dir = os.path.join(work_dir, "backups")
        os.makedirs(src_dir, exist_ok=True)
        try:
            # Create files that must be excluded + one normal source file + .env.example
            for sub in (".browser_cache", ".npm_cache", ".cargo_cache", ".rustup_cache", "storage", "uploads", "node_modules", "target"):
                sub_p = os.path.join(src_dir, sub)
                os.makedirs(sub_p, exist_ok=True)
                with open(os.path.join(sub_p, "leak.txt"), "w", encoding="utf-8") as f:
                    f.write("should_be_excluded")

            with open(os.path.join(src_dir, ".ENV"), "w", encoding="utf-8") as f:
                f.write("SECRET_TOKEN=top_secret_value\n")
            with open(os.path.join(src_dir, ".env.example"), "w", encoding="utf-8") as f:
                f.write("SECRET_TOKEN=\n")
            with open(os.path.join(src_dir, "app.py"), "w", encoding="utf-8") as f:
                f.write("print('ok')\n")

            skill = BackupSkill(base_dir=src_dir, backup_dir=out_dir, db_paths=[])
            res = skill.execute(SkillContext(caller="test", is_admin=True), force=True)
            self.assertTrue(res.success, res.error)

            with zipfile.ZipFile(res.data["archive_path"], "r") as zf:
                names = [n.replace("\\", "/") for n in zf.namelist()]
                names_lower = {n.lower() for n in names}

                self.assertNotIn(".env", names_lower, "Plaintext .env / .ENV must NEVER be archived.")
                self.assertIn("env.dpapi.bin", names_lower)
                self.assertIn("app.py", names_lower)
                for excluded_dir in expected_excludes:
                    self.assertFalse(
                        any(n.lower().startswith(f"{excluded_dir}/") for n in names),
                        f"Excluded directory '{excluded_dir}' leaked into archive: {names}",
                    )
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

    def test_dpapi_explicit_ctypes_signatures_and_binary_roundtrip(self):
        if os.name != "nt":
            self.skipTest("DPAPI is Windows-only")

        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32

        self.assertIsNotNone(crypt32.CryptProtectData.argtypes)
        self.assertEqual(len(crypt32.CryptProtectData.argtypes), 7)
        self.assertIsNotNone(crypt32.CryptProtectData.restype)

        self.assertIsNotNone(crypt32.CryptUnprotectData.argtypes)
        self.assertEqual(len(crypt32.CryptUnprotectData.argtypes), 7)
        self.assertIsNotNone(crypt32.CryptUnprotectData.restype)

        self.assertIsNotNone(kernel32.LocalFree.argtypes)
        self.assertEqual(len(kernel32.LocalFree.argtypes), 1)
        self.assertIsNotNone(kernel32.LocalFree.restype)

        payload = b"\x00\x01\x7f\x80\xfe\xffMOOIE_DPAPI_SECRET=123456"
        encrypted = protect_data(payload, description="Security Unit Test")
        self.assertNotEqual(encrypted, payload)
        decrypted = unprotect_data(encrypted)
        self.assertEqual(decrypted, payload)


if __name__ == "__main__":
    unittest.main()
