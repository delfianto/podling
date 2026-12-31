"""Contract tests enforcing backend package import direction."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

PODLING_ROOT = Path(__file__).resolve().parents[2] / "src" / "podling"

FORBIDDEN_IMPORTS: dict[str, tuple[str, ...]] = {
    "core": (
        "podling.domains",
        "podling.integrations",
        "podling.api",
        "podling.mcp",
        "podling.runtime",
        "starlette",
        "uvicorn",
        "mcp",
    ),
    "domains": (
        "podling.api",
        "podling.mcp",
        "podling.runtime",
        "starlette",
        "uvicorn",
        "mcp",
    ),
    "integrations": (
        "podling.api",
        "podling.mcp",
        "podling.runtime",
        "starlette",
        "uvicorn",
        "mcp",
    ),
    "api": (
        "podling.mcp",
        "mcp",
    ),
}


def _imported_targets(py_file: Path, module_name: str) -> list[str]:
    tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
    package_parts = module_name.split(".")[:-1]
    targets: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            targets.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level > 0:
                base_len = len(package_parts) - (node.level - 1)
                prefix = ".".join(package_parts[: max(base_len, 0)])
                if node.module:
                    resolved = f"{prefix}.{node.module}" if prefix else node.module
                    targets.append(resolved)
                elif prefix:
                    targets.append(prefix)
            elif node.module:
                targets.append(node.module)
    return targets


def _matches_forbidden(target: str, forbidden: str) -> bool:
    return target == forbidden or target.startswith(f"{forbidden}.")


class BackendArchitectureBoundaryTests(unittest.TestCase):
    def test_layer_import_direction_invariants(self) -> None:
        violations: list[str] = []
        for layer, forbidden_list in FORBIDDEN_IMPORTS.items():
            layer_dir = PODLING_ROOT / layer
            self.assertTrue(layer_dir.is_dir(), f"Missing layer directory: {layer_dir}")
            for py_file in sorted(layer_dir.rglob("*.py")):
                rel = py_file.relative_to(PODLING_ROOT.parent).with_suffix("")
                module_name = ".".join(rel.parts)
                for target in _imported_targets(py_file, module_name):
                    for forbidden in forbidden_list:
                        if _matches_forbidden(target, forbidden):
                            violations.append(
                                f"{module_name} imports forbidden {target} (rule: {forbidden})"
                            )
        self.assertEqual(violations, [], "\n".join(violations))
