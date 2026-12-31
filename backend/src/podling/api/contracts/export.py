"""CLI exporting ``contracts/openapi.yaml`` and generated frontend TypeScript types."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

from .openapi import render_openapi_yaml
from .ts_codegen import render_typescript_contracts


def _find_repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "backend" / "pyproject.toml").is_file() and (
            parent / "frontend" / "package.json"
        ).is_file():
            return parent
    raise RuntimeError("Could not locate Podling repository root")


def export_contracts(repo_root: Path, *, check: bool = False) -> int:
    openapi_yaml = render_openapi_yaml()
    openapi_spec = yaml.safe_load(openapi_yaml)
    ts_code = render_typescript_contracts(openapi_spec)

    targets = (
        (repo_root / "contracts" / "openapi.yaml", openapi_yaml),
        (
            repo_root / "frontend" / "src" / "contracts" / "generated" / "openapi.ts",
            ts_code,
        ),
    )
    if check:
        drifted: list[str] = []
        for path, expected in targets:
            if not path.is_file():
                drifted.append(f"missing: {path.relative_to(repo_root)}")
                continue
            actual = path.read_text(encoding="utf-8")
            if actual != expected:
                drifted.append(f"drifted: {path.relative_to(repo_root)}")
        if drifted:
            for item in drifted:
                print(item, file=sys.stderr)
            print("Run `just contracts` to regenerate.", file=sys.stderr)
            return 1
        return 0

    for path, content in targets:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=None)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify generated artifacts match current Python contracts without writing",
    )
    args = parser.parse_args(argv)
    repo_root = args.repo_root.resolve() if args.repo_root else _find_repo_root()
    return export_contracts(repo_root, check=args.check)


if __name__ == "__main__":
    raise SystemExit(main())
