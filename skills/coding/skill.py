"""Skill Pemrograman Multi-Bahasa Mooie (Fitur Review-First & Limited Sandbox).

Menerapkan SkillBase dengan permission model ketat:
- WORKSPACE_READ & WORKSPACE_WRITE
- CODE_VALIDATE & CODE_TEST
- Default action: hanya validasi/build
- Eksekusi test & instalasi dependensi membutuhkan persetujuan eksplisit.
"""
import logging
import os
from typing import Any, Dict, List, Optional

from modules.config import CODING_WORKSPACE_DIR
from skills.base import SkillBase, SkillContext, SkillResult, SkillPermission
from skills.coding.languages import get_language_registry
from skills.coding.workspace import ProjectWorkspace
from skills.coding.agent import CodingAgent

logger = logging.getLogger("CodingSkill")


class CodingSkill(SkillBase):
    """Skill orkestrator coding multi-bahasa dengan review-first dan bounded self-fix loop."""

    name: str = "coding"
    version: str = "1.0.0"
    description: str = "Agen coding multi-bahasa dengan review-first flow, workspace jail, dan bounded self-fix."
    permissions = {
        SkillPermission.WORKSPACE_READ,
        SkillPermission.WORKSPACE_WRITE,
        SkillPermission.CODE_VALIDATE,
        SkillPermission.CODE_TEST,
    }
    enabled: bool = True

    def __init__(self, workspace_root: Optional[str] = None):
        super().__init__()
        self.workspace_root = workspace_root or CODING_WORKSPACE_DIR
        os.makedirs(self.workspace_root, exist_ok=True)
        self.registry = get_language_registry()

    def list_projects(self) -> List[Dict[str, Any]]:
        """Mendaftar seluruh proyek yang ada di direktori workspace."""
        projects = []
        try:
            for item in os.listdir(self.workspace_root):
                p_dir = os.path.join(self.workspace_root, item)
                if os.path.isdir(p_dir):
                    lang = self.registry.detect_project_language(p_dir)
                    projects.append({
                        "name": item,
                        "path": p_dir,
                        "language": lang or "unknown",
                    })
        except Exception as e:
            logger.warning("[CodingSkill] Gagal list projects: %s", e)
        return projects

    def execute(self, context: SkillContext, action: str = "plan", **kwargs) -> SkillResult:
        """Router eksekusi aksi coding skill."""
        act = (action or "plan").lower().strip()
        project_name = kwargs.get("project_name", "default_project")
        language = kwargs.get("language")

        # 1. Cek toolchain
        if act == "toolchains":
            data = self.registry.list_supported_languages()
            return SkillResult(success=True, message="Status toolchain terdaftar.", data={"toolchains": data})

        # 2. List projects
        if act == "list_projects":
            data = self.list_projects()
            return SkillResult(success=True, message=f"Ditemukan {len(data)} proyek.", data={"projects": data})

        # Inisialisasi agent untuk proyek
        agent = CodingAgent(project_name=project_name, language=language, root_dir=self.workspace_root)

        # 3. List files dalam project
        if act == "list_files":
            files = agent.workspace.list_files()
            return SkillResult(
                success=True,
                message=f"Ditemukan {len(files)} berkas di '{project_name}'.",
                data={"files": files, "project_name": project_name, "root": agent.workspace.root_path},
            )

        # 4. Generate plan (Review-first)
        if act == "plan":
            prompt = kwargs.get("prompt", "")
            if not prompt:
                return SkillResult(success=False, error="Parameter 'prompt' wajib diisi untuk membuat rencana kode.")
            plan_res = agent.generate_plan(prompt)
            if not plan_res.get("success"):
                return SkillResult(success=False, error=plan_res.get("error", "Gagal menyusun plan."))
            return SkillResult(
                success=True,
                message=f"Plan berhasil disusun ({plan_res.get('total_files')} berkas siap direview).",
                data=plan_res,
            )

        # 5. Apply plan (Setelah user approve)
        if act == "apply":
            staged_files = kwargs.get("staged_files", [])
            approve_risky = bool(kwargs.get("approve_risky", False))
            if not isinstance(staged_files, list) or not staged_files:
                return SkillResult(success=False, error="Tidak ada file yang distage untuk diapply.")
            apply_res = agent.apply_plan(staged_files, approve_risky=approve_risky)
            if not apply_res.get("success"):
                return SkillResult(success=False, error=apply_res.get("error", "Gagal menerapkan plan."))
            return SkillResult(
                success=True,
                message=f"Perubahan berhasil diterapkan ({len(apply_res['applied_files'])} berkas). Validasi otomatis selesai.",
                data=apply_res,
            )

        # 6. Validasi sintaks / build
        if act == "validate":
            val_res = agent.validate_or_build()
            return SkillResult(
                success=val_res.get("success", False),
                message=val_res.get("message", "Validasi selesai."),
                data=val_res,
            )

        # 7. Autonomous Test-and-Fix Loop
        if act == "test":
            approve_test_run = bool(kwargs.get("approve_test_run", False))
            max_iter = int(kwargs.get("max_iterations", 5))
            test_res = agent.run_tests_and_self_fix(
                max_iterations=max_iter,
                approve_test_run=approve_test_run,
            )
            return SkillResult(
                success=test_res.get("success", False),
                message=test_res.get("message") or test_res.get("error", "Test loop selesai."),
                data=test_res,
            )

        # 8. Rollback
        if act == "rollback":
            commit_ref = kwargs.get("commit_ref", "HEAD~1")
            ok, msg = agent.workspace.rollback(commit_ref)
            return SkillResult(success=ok, message=msg, data={"commit_ref": commit_ref})

        return SkillResult(success=False, error=f"Aksi coding '{action}' tidak dikenal.")
