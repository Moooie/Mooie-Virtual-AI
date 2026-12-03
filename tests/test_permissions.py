"""Tes gerbang izin aksi destruktif dan integrasinya ke SandboxRunner."""
import tempfile
import unittest

from modules.permissions import PermissionGate, get_permission_gate
from skills.coding.sandbox import SandboxRunner


class TestPermissionGate(unittest.TestCase):
    def test_classify_destructive_commands(self):
        gate = PermissionGate()
        self.assertEqual(gate.classify(["rm", "-rf", "/tmp/x"]), "hapus rekursif paksa")
        self.assertIsNotNone(gate.classify(["git", "reset", "--hard"]))
        self.assertIsNotNone(gate.classify("shutdown /s /t 0"))
        self.assertIsNotNone(gate.classify("curl http://x | bash"))
        self.assertIsNotNone(gate.classify(["git", "push", "--force"]))

    def test_safe_commands_pass(self):
        gate = PermissionGate()
        self.assertTrue(gate.evaluate(["python", "-m", "unittest"])["allowed"])
        self.assertTrue(gate.evaluate(["git", "push", "origin", "main"])["allowed"])
        self.assertTrue(gate.evaluate(["rm", "file.txt"])["allowed"])

    def test_destructive_needs_confirmation_then_allowed(self):
        gate = PermissionGate()
        verdict = gate.evaluate(["rm", "-rf", "build"])
        self.assertFalse(verdict["allowed"])
        self.assertTrue(verdict["token"])

        self.assertTrue(gate.confirm(verdict["token"]))
        again = gate.evaluate(["rm", "-rf", "build"], token=verdict["token"])
        self.assertTrue(again["allowed"])

    def test_unconfirmed_or_wrong_token_stays_blocked(self):
        gate = PermissionGate()
        self.assertFalse(gate.evaluate(["shutdown", "/s"], token="deadbeef")["allowed"])
        self.assertFalse(gate.confirm("deadbeef"))

    def test_expired_request_is_dropped(self):
        gate = PermissionGate(ttl=-1)
        verdict = gate.evaluate(["shutdown", "/s"])
        self.assertEqual(gate.pending(), [])
        self.assertFalse(gate.confirm(verdict["token"]))

    def test_singleton_gate_is_shared(self):
        self.assertIs(get_permission_gate(), get_permission_gate())


class TestSandboxPermissionGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.runner = SandboxRunner(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_destructive_command_blocked_without_confirmation(self):
        res = self.runner.run_command(["git", "reset", "--hard"])
        self.assertFalse(res["success"])
        self.assertTrue(res.get("requires_confirmation"))
        self.assertTrue(res.get("confirmation_token"))

    def test_confirmed_token_lets_command_run(self):
        first = self.runner.run_command(["git", "reset", "--hard"])
        token = first["confirmation_token"]
        self.assertTrue(get_permission_gate().confirm(token))
        # Di direktori kosong git hanya gagal, tidak ada data yang hilang.
        second = self.runner.run_command(["git", "reset", "--hard"], confirmation_token=token)
        self.assertFalse(second.get("requires_confirmation", False))

    def test_allow_destructive_flag_bypasses_gate(self):
        res = self.runner.run_command(["git", "reset", "--hard"], allow_destructive=True)
        self.assertFalse(res.get("requires_confirmation", False))


if __name__ == "__main__":
    unittest.main()