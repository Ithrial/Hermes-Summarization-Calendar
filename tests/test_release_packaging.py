"""Release packaging contract for the community-shareable v1.1 snapshot."""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parent.parent
REQUIRED_RELEASE_FILES = [
    "README.md",
    "CHANGELOG.md",
    "CONTRIBUTING.md",
    "SECURITY.md",
    "LICENSE",
    "requirements-dev.txt",
    "docs/RELEASE.md",
    ".github/workflows/ci.yml",
    "scripts/build-release.sh",
    "scripts/run-tests.sh",
    "scripts/validate-release.py",
    "scripts/pytest_no_external_network.py",
    "dashboard/manifest.json",
    "dashboard/dist/index.js",
    "dashboard/dist/style.css",
    "dashboard/plugin_api.py",
    "plugin.yaml",
    "desktop/plugin.js",
    "desktop/test/helpers.test.mjs",
]
PUBLIC_DOCS = [
    "README.md",
    "CHANGELOG.md",
    "CONTRIBUTING.md",
    "SECURITY.md",
    "docs/RELEASE.md",
]


def test_required_release_files_exist() -> None:
    missing = [path for path in REQUIRED_RELEASE_FILES if not (REPO / path).is_file()]
    assert not missing, f"missing release files: {missing}"


def test_manifest_declares_v1_semver_and_expected_runtime_files() -> None:
    manifest = json.loads((REPO / "dashboard" / "manifest.json").read_text())
    assert manifest["name"] == "summarization-calendar"
    assert manifest["version"] == "1.3.1"
    assert re.fullmatch(r"\d+\.\d+\.\d+", manifest["version"])
    for field in ("entry", "css", "api"):
        assert (REPO / "dashboard" / manifest[field]).is_file(), field


def test_release_scripts_are_executable() -> None:
    for relative in ("scripts/build-release.sh", "scripts/run-tests.sh"):
        assert os.access(REPO / relative, os.X_OK), relative


def test_public_docs_have_no_operator_specific_paths_or_backend_names() -> None:
    forbidden = (
        "/home/operator",
        "private-backend.example",
        "private-model-name",
        "private-profile-name",
    )
    for relative in PUBLIC_DOCS:
        text = (REPO / relative).read_text(encoding="utf-8")
        hits = [term for term in forbidden if term in text]
        assert not hits, f"{relative} contains operator-specific terms: {hits}"


def test_bundle_is_prebuilt_sdk_iife() -> None:
    source = (REPO / "dashboard" / "dist" / "index.js").read_text(encoding="utf-8")
    assert source.lstrip().startswith("(function ()")
    assert "window.__HERMES_PLUGIN_SDK__" in source
    assert 'register(\'summarization-calendar\'' in source or 'register("summarization-calendar"' in source


# --- Desktop package release gate tests ---


def test_plugin_yaml_exists_and_parses() -> None:
    """plugin.yaml is present, parses as flat key:value, and declares the expected name."""
    path = REPO / "plugin.yaml"
    assert path.is_file()
    fields: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(.+)$", line)
        if m:
            fields[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    assert fields.get("name") == "summarization-calendar"
    assert "version" in fields


def test_plugin_yaml_version_matches_manifest_or_dev() -> None:
    """plugin.yaml version equals manifest version or ends in '-dev'."""
    manifest = json.loads((REPO / "dashboard" / "manifest.json").read_text())
    manifest_version = manifest["version"]
    path = REPO / "plugin.yaml"
    fields: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(.+)$", line)
        if m:
            fields[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    plugin_version = fields.get("version", "")
    assert plugin_version == manifest_version or plugin_version.endswith("-dev"), (
        f"plugin.yaml version {plugin_version!r} does not match "
        f"manifest {manifest_version!r} and does not end in '-dev'"
    )


def test_desktop_plugin_js_no_forbidden_constructs() -> None:
    """desktop/plugin.js has no eval, new Function, dynamic import, or hex colours."""
    source = (REPO / "desktop" / "plugin.js").read_text(encoding="utf-8")
    stripped = re.sub(r"/\*[\s\S]*?\*/", "", source)
    stripped = re.sub(r"//[^\n]*", "", stripped)
    assert not re.search(r"(?<!\w)eval\s*\(", stripped), "eval( found"
    assert not re.search(r"(?<!\w)new\s+Function\s*\(", stripped), "new Function( found"
    assert not re.search(r"(?<!\w)import\s*\(", stripped), "dynamic import( found"
    hex_match = re.search(r"#[0-9a-fA-F]{3,8}\b", stripped)
    assert hex_match is None, f"hex colour literal found: {hex_match.group() if hex_match else ''}"


def test_desktop_plugin_js_only_allowed_imports() -> None:
    """desktop/plugin.js static imports reference only permitted modules."""
    source = (REPO / "desktop" / "plugin.js").read_text(encoding="utf-8")
    allowed = {"@hermes/plugin-sdk", "react", "react/jsx-runtime"}
    import_re = re.compile(
        r"""^import\s+(?:\{[^}]*\}|\*\s+as\s+\w+|\w+)\s+from\s+['"]([^'"]+)['"]""",
        re.MULTILINE,
    )
    for m in import_re.finditer(source):
        assert m.group(1) in allowed, f"disallowed import: {m.group(1)!r}"


def test_validate_release_passes_on_repo_as_is() -> None:
    """The full validate-release.py script reports no errors on the current tree."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "validate_release", str(REPO / "scripts" / "validate-release.py")
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    errors = mod.validate()
    assert errors == [], f"validate-release.py reported errors: {errors}"


def test_validate_release_fails_when_plugin_yaml_missing() -> None:
    """validate-release.py reports an error when plugin.yaml is absent."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "validate_release", str(REPO / "scripts" / "validate-release.py")
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    with tempfile.TemporaryDirectory() as tmp:
        tmp_root = Path(tmp)
        # Copy minimal structure
        for rel in mod.REQUIRED:
            src = REPO / rel
            if src.is_file():
                dst = tmp_root / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
        # Remove plugin.yaml
        (tmp_root / "plugin.yaml").unlink()

        with patch.object(mod, "ROOT", tmp_root):
            errors = mod.validate()
        assert any("plugin.yaml" in e for e in errors), f"expected plugin.yaml error, got: {errors}"


def test_validate_release_fails_on_version_mismatch_non_dev() -> None:
    """validate-release.py reports an error when plugin.yaml version != manifest and not -dev."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "validate_release", str(REPO / "scripts" / "validate-release.py")
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    with tempfile.TemporaryDirectory() as tmp:
        tmp_root = Path(tmp)
        for rel in mod.REQUIRED:
            src = REPO / rel
            if src.is_file():
                dst = tmp_root / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
        # Write a non-dev mismatched version
        (tmp_root / "plugin.yaml").write_text(
            "name: summarization-calendar\nversion: \"99.0.0\"\n"
        )

        with patch.object(mod, "ROOT", tmp_root):
            errors = mod.validate()
        assert any("does not match" in e and "dev" in e for e in errors), (
            f"expected version mismatch error, got: {errors}"
        )


def test_validate_release_fails_on_forbidden_desktop_construct() -> None:
    """validate-release.py reports an error when desktop/plugin.js contains eval(."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "validate_release", str(REPO / "scripts" / "validate-release.py")
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    with tempfile.TemporaryDirectory() as tmp:
        tmp_root = Path(tmp)
        for rel in mod.REQUIRED:
            src = REPO / rel
            if src.is_file():
                dst = tmp_root / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
        # Inject eval( into desktop/plugin.js
        desktop_file = tmp_root / "desktop" / "plugin.js"
        original = desktop_file.read_text(encoding="utf-8")
        desktop_file.write_text(original + "\neval('1+1')\n", encoding="utf-8")

        with patch.object(mod, "ROOT", tmp_root):
            errors = mod.validate()
        assert any("forbidden construct" in e for e in errors), (
            f"expected forbidden construct error, got: {errors}"
        )
