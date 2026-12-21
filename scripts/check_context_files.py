"""Check per-folder AGENTS/CLAUDE coverage and direct-file ownership inventories."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXCLUDED = {".git", "node_modules", "dist", "__pycache__", ".pytest_cache", ".venv", ".worktrees"}
ASSET_DIRS = {"tests/golden", "frontend/public"}
SOURCE_SUFFIXES = {".py", ".pyi", ".ts", ".tsx", ".js", ".jsx", ".css", ".html", ".sql", ".toml", ".yml", ".yaml", ".sh", ".ps1", ".md", ".json", ".txt", ".lock", ".ini"}


def main() -> int:
    errors: list[str] = []
    for directory in sorted(p for p in ROOT.rglob("*") if p.is_dir()):
        rel = directory.relative_to(ROOT).as_posix()
        if any(part in EXCLUDED or part.endswith(".egg-info") for part in directory.relative_to(ROOT).parts):
            continue
        agents, claude = directory / "AGENTS.md", directory / "CLAUDE.md"
        if not agents.is_file():
            errors.append(f"missing {agents.relative_to(ROOT)}")
            continue
        if not claude.is_file() or claude.read_text(encoding="utf-8").strip() != "@AGENTS.md":
            errors.append(f"{rel}/CLAUDE.md must contain exactly @AGENTS.md")
        context = agents.read_text(encoding="utf-8")
        if rel not in ASSET_DIRS:
            for child in directory.iterdir():
                if not child.is_file() or child.name in {"AGENTS.md", "CLAUDE.md"}:
                    continue
                mentioned = f"`{child.name}`" in context
                if rel == "docs/memory/decisions" and child.name.startswith("K") and child.suffix == ".md":
                    mentioned = "`K###-slug.md`" in context
                if child.suffix.lower() in SOURCE_SUFFIXES and not mentioned:
                    errors.append(f"{rel}/AGENTS.md Owns does not name source file {child.name}")
    root_agents = ROOT / "AGENTS.md"
    if root_agents.exists():
        text = root_agents.read_text(encoding="utf-8")
        if len(text.encode("utf-8")) > 32 * 1024:
            errors.append("root AGENTS.md exceeds 32 KiB")
        if len(text.splitlines()) > 150:
            errors.append("root AGENTS.md exceeds 150 lines")
    if errors:
        print("Context check failed:")
        print("\n".join(f"- {item}" for item in errors))
        return 1
    print("Context check passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
