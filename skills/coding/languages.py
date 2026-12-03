"""Language Registry dan Toolchain Detector untuk Mooie Coding Agent.

Mendukung C++, C, C#, HTML, CSS, PHP, JS, Python, TS, Rust, dan extensible
untuk bahasa tambahan. Menyediakan template perintah ber-tipe (shell=False)
dan pendeteksi file berisiko tinggi.
"""
from dataclasses import dataclass, field
import os
import shutil
import sys
from typing import Any, Dict, List, Optional, Set, Tuple


@dataclass
class LanguageSpec:
    id: str
    display_name: str
    extensions: List[str]
    manifest_files: List[str] = field(default_factory=list)
    risky_patterns: List[str] = field(default_factory=list)
    validate_cmd: Optional[List[str]] = None
    build_cmd: Optional[List[str]] = None
    test_cmd: Optional[List[str]] = None
    run_cmd: Optional[List[str]] = None
    install_cmd: Optional[List[str]] = None
    required_tools: List[str] = field(default_factory=list)
    notes: str = ""

    def is_risky_file(self, filename: str) -> bool:
        """Memeriksa apakah berkas memiliki risiko eksekusi arbitrer."""
        base = os.path.basename(filename).lower()
        for pat in self.risky_patterns:
            pat_lower = pat.lower()
            if pat_lower.startswith("*."):
                if base.endswith(pat_lower[1:]):
                    return True
            elif base == pat_lower:
                return True
        return False


# File berisiko tinggi lintas bahasa yang wajib meminta konfirmasi eksplisit
GLOBAL_RISKY_PATTERNS = [
    "*.bat", "*.ps1", "*.sh", "*.cmd",
    "dockerfile", "docker-compose.yml", "docker-compose.yaml",
    ".github", ".gitlab-ci.yml", ".travis.yml",
    ".env", ".npmrc", "nuget.config",
]


class LanguageRegistry:
    """Katalog data-driven bahasa pemrograman terpadu."""

    def __init__(self):
        self._languages: Dict[str, LanguageSpec] = {}
        self._ext_map: Dict[str, str] = {}
        self._init_defaults()

    def _init_defaults(self):
        # 1. Python
        self.register(LanguageSpec(
            id="python",
            display_name="Python",
            extensions=[".py", ".pyw"],
            manifest_files=["requirements.txt", "pyproject.toml", "setup.py"],
            risky_patterns=["setup.py", "pyproject.toml", "conftest.py"],
            validate_cmd=[sys.executable, "-m", "py_compile", "{file}"],
            build_cmd=None,  # Python bersifat interpreted
            test_cmd=[sys.executable, "-m", "unittest", "discover", "-s", "{project_dir}", "-p", "test*.py"],
            run_cmd=[sys.executable, "{entry}"],
            install_cmd=[sys.executable, "-m", "pip", "install", "--no-warn-script-location", "-r", "requirements.txt"],
            required_tools=["python"],
            notes="Standard python runtime"
        ))

        # 2. JavaScript / Node.js
        node_exe = shutil.which("node") or "node"
        npm_cmd = shutil.which("npm") or "npm"
        self.register(LanguageSpec(
            id="javascript",
            display_name="JavaScript",
            extensions=[".js", ".mjs", ".cjs"],
            manifest_files=["package.json", "package-lock.json"],
            risky_patterns=["package.json", ".npmrc", "webpack.config.js", "vite.config.js"],
            validate_cmd=[node_exe, "--check", "{file}"],
            build_cmd=None,
            test_cmd=[npm_cmd, "test", "--", "--passWithNoTests=false"],
            run_cmd=[node_exe, "{entry}"],
            install_cmd=[npm_cmd, "ci", "--ignore-scripts"],
            required_tools=["node", "npm"],
            notes="Node.js engine"
        ))

        # 3. TypeScript
        npx_cmd = shutil.which("npx") or "npx"
        self.register(LanguageSpec(
            id="typescript",
            display_name="TypeScript",
            extensions=[".ts", ".tsx"],
            manifest_files=["package.json", "tsconfig.json"],
            risky_patterns=["package.json", ".npmrc", "tsconfig.json", "vite.config.ts"],
            validate_cmd=[npx_cmd, "tsc", "--noEmit", "{file}"],
            build_cmd=[npx_cmd, "tsc"],
            test_cmd=[npm_cmd, "test"],
            run_cmd=[npx_cmd, "ts-node", "{entry}"],
            install_cmd=[npm_cmd, "ci", "--ignore-scripts"],
            required_tools=["node", "npm", "tsc"],
            notes="TypeScript compiler via npm"
        ))

        # 4. C++
        gxx_exe = shutil.which("g++") or "g++"
        self.register(LanguageSpec(
            id="cpp",
            display_name="C++",
            extensions=[".cpp", ".hpp", ".cc", ".cxx", ".hxx"],
            manifest_files=["CMakeLists.txt", "Makefile"],
            risky_patterns=["CMakeLists.txt", "Makefile"],
            validate_cmd=[gxx_exe, "-fsyntax-only", "-std=c++17", "{file}"],
            build_cmd=[gxx_exe, "-O2", "-std=c++17", "{entry}", "-o", "{output}"],
            test_cmd=["{output}"],
            run_cmd=["{output}"],
            required_tools=["g++"],
            notes="GCC/Clang C++ toolchain"
        ))

        # 5. C
        gcc_exe = shutil.which("gcc") or "gcc"
        self.register(LanguageSpec(
            id="c",
            display_name="C",
            extensions=[".c", ".h"],
            manifest_files=["CMakeLists.txt", "Makefile"],
            risky_patterns=["CMakeLists.txt", "Makefile"],
            validate_cmd=[gcc_exe, "-fsyntax-only", "-std=c11", "{file}"],
            build_cmd=[gcc_exe, "-O2", "-std=c11", "{entry}", "-o", "{output}"],
            test_cmd=["{output}"],
            run_cmd=["{output}"],
            required_tools=["gcc"],
            notes="GCC/Clang C toolchain"
        ))

        # 6. C# (.NET)
        dotnet_exe = shutil.which("dotnet") or "dotnet"
        self.register(LanguageSpec(
            id="csharp",
            display_name="C#",
            extensions=[".cs"],
            manifest_files=["*.csproj", "*.sln"],
            risky_patterns=[
                "*.csproj", "*.sln", "Directory.Build.props",
                "Directory.Build.targets", "global.json", "NuGet.config"
            ],
            validate_cmd=[dotnet_exe, "build", "--no-incremental", "/p:GenerateFullPaths=true", "/t:ValidateOnly"],
            build_cmd=[dotnet_exe, "build", "-c", "Release"],
            test_cmd=[dotnet_exe, "test", "--no-build", "--verbosity", "normal"],
            run_cmd=[dotnet_exe, "run"],
            install_cmd=[dotnet_exe, "restore"],
            required_tools=["dotnet"],
            notes=".NET SDK CLI"
        ))

        # 7. Rust
        cargo_exe = shutil.which("cargo") or "cargo"
        rustc_exe = shutil.which("rustc") or "rustc"
        self.register(LanguageSpec(
            id="rust",
            display_name="Rust",
            extensions=[".rs"],
            manifest_files=["Cargo.toml", "Cargo.lock"],
            risky_patterns=["Cargo.toml", "build.rs", ".cargo/config.toml"],
            validate_cmd=[cargo_exe, "check"],
            build_cmd=[cargo_exe, "build", "--release"],
            test_cmd=[cargo_exe, "test"],
            run_cmd=[cargo_exe, "run"],
            install_cmd=[cargo_exe, "fetch"],
            required_tools=["cargo", "rustc"],
            notes="Rust toolchain"
        ))

        # 8. PHP
        php_exe = shutil.which("php") or "php"
        composer_cmd = shutil.which("composer") or "composer"
        self.register(LanguageSpec(
            id="php",
            display_name="PHP",
            extensions=[".php"],
            manifest_files=["composer.json", "composer.lock"],
            risky_patterns=["composer.json", "phpunit.xml"],
            validate_cmd=[php_exe, "-l", "{file}"],
            build_cmd=None,
            test_cmd=[php_exe, "vendor/bin/phpunit"],
            run_cmd=[php_exe, "{entry}"],
            install_cmd=[composer_cmd, "install", "--no-scripts"],
            required_tools=["php"],
            notes="PHP CLI & Composer"
        ))

        # 9. HTML
        self.register(LanguageSpec(
            id="html",
            display_name="HTML",
            extensions=[".html", ".htm"],
            manifest_files=[],
            risky_patterns=[],
            validate_cmd=None,  # Validated internally via html parser
            build_cmd=None,
            test_cmd=None,
            run_cmd=None,
            required_tools=[],
            notes="Web Markup"
        ))

        # 10. CSS
        self.register(LanguageSpec(
            id="css",
            display_name="CSS",
            extensions=[".css"],
            manifest_files=[],
            risky_patterns=[],
            validate_cmd=None,  # Validated internally via css grammar/brace counter
            build_cmd=None,
            test_cmd=None,
            run_cmd=None,
            required_tools=[],
            notes="Cascading Style Sheets"
        ))

    def register(self, spec: LanguageSpec):
        """Mendaftarkan spesifikasi bahasa baru atau menimpa yang sudah ada."""
        self._languages[spec.id.lower()] = spec
        for ext in spec.extensions:
            self._ext_map[ext.lower()] = spec.id.lower()

    def get(self, lang_id: str) -> Optional[LanguageSpec]:
        """Mengambil spesifikasi bahasa berdasarkan ID."""
        return self._languages.get(lang_id.lower())

    def detect_by_extension(self, filename: str) -> Optional[LanguageSpec]:
        """Mendeteksi bahasa berdasarkan ekstensi berkas."""
        ext = os.path.splitext(filename)[1].lower()
        lang_id = self._ext_map.get(ext)
        return self.get(lang_id) if lang_id else None

    def detect_project_language(self, project_dir: str) -> Optional[str]:
        """Mendeteksi bahasa utama proyek berdasarkan manifest atau dominasi file."""
        if not os.path.isdir(project_dir):
            return None

        # Prioritas 1: Manifest utama
        manifest_priority = [
            ("Cargo.toml", "rust"),
            ("package.json", "javascript"),
            ("composer.json", "php"),
            ("CMakeLists.txt", "cpp"),
            ("requirements.txt", "python"),
            ("pyproject.toml", "python"),
        ]
        for manifest, lang in manifest_priority:
            if os.path.exists(os.path.join(project_dir, manifest)):
                # Khusus TS: jika ada tsconfig.json di package.json, gunakan typescript
                if lang == "javascript" and os.path.exists(os.path.join(project_dir, "tsconfig.json")):
                    return "typescript"
                return lang

        # Cek .csproj
        try:
            for item in os.listdir(project_dir):
                if item.endswith(".csproj") or item.endswith(".sln"):
                    return "csharp"
        except Exception:
            pass

        # Prioritas 2: Dominasi ekstensi file
        counts: Dict[str, int] = {}
        for root, _, files in os.walk(project_dir):
            for f in files:
                spec = self.detect_by_extension(f)
                if spec:
                    counts[spec.id] = counts.get(spec.id, 0) + 1

        if counts:
            return max(counts.items(), key=lambda kv: kv[1])[0]

        return None

    def check_toolchain(self, lang_id: str) -> Dict[str, Any]:
        """Memeriksa ketersediaan toolchain lokal untuk bahasa tertentu."""
        spec = self.get(lang_id)
        if not spec:
            return {"available": False, "error": f"Bahasa '{lang_id}' tidak dikenal."}

        missing = []
        found = {}
        for tool in spec.required_tools:
            path = shutil.which(tool)
            if path:
                found[tool] = path
            else:
                missing.append(tool)

        return {
            "language": spec.id,
            "display_name": spec.display_name,
            "available": len(missing) == 0,
            "found_tools": found,
            "missing_tools": missing,
            "notes": spec.notes,
        }

    def is_file_risky(self, filename: str, lang_id: Optional[str] = None) -> Tuple[bool, str]:
        """Memeriksa apakah berkas termasuk file berisiko tinggi (global atau spesifik bahasa)."""
        base = os.path.basename(filename).lower()

        # Global check
        for pat in GLOBAL_RISKY_PATTERNS:
            pat_lower = pat.lower()
            if pat_lower.startswith("*."):
                if base.endswith(pat_lower[1:]):
                    return True, f"Pola berisiko tinggi terdeteksi: {pat}"
            elif base == pat_lower:
                return True, f"File konfigurasi sensitif global terdeteksi: {pat}"

        # Per-language check
        specs = [self.get(lang_id)] if lang_id else list(self._languages.values())
        for spec in specs:
            if spec and spec.is_risky_file(filename):
                return True, f"File build/manifest berisiko untuk {spec.display_name}: {base}"

        return False, ""

    def list_supported_languages(self) -> List[Dict[str, Any]]:
        """Mendaftar seluruh bahasa yang didukung beserta status ketersediaan toolchain-nya."""
        results = []
        for lang_id, spec in self._languages.items():
            status = self.check_toolchain(lang_id)
            results.append({
                "id": spec.id,
                "display_name": spec.display_name,
                "extensions": spec.extensions,
                "available": status["available"],
                "missing_tools": status["missing_tools"],
            })
        return results


# Singleton global
_registry = LanguageRegistry()


def get_language_registry() -> LanguageRegistry:
    return _registry
