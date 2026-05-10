"""
coalesce.py — merge all SKILL.md and LESSONS_LEARNED.md files into a single
context document suitable for pasting into a new Claude Code session.

Usage:
    python tools/coalesce.py                  # full output to stdout
    python tools/coalesce.py --skills-only    # skills only
    python tools/coalesce.py --project herb-drug-checker  # one project
    python tools/coalesce.py --out context.md             # write to file
"""

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent


def collect_skills() -> list[tuple[str, str]]:
    results = []
    for skill_dir in sorted((REPO_ROOT / "skills").iterdir()):
        md = skill_dir / "SKILL.md"
        if md.exists():
            results.append((skill_dir.name, md.read_text(encoding="utf-8")))
    return results


def collect_lessons(project: str | None = None) -> list[tuple[str, str]]:
    results = []
    projects_dir = REPO_ROOT / "projects"
    dirs = [projects_dir / project] if project else sorted(projects_dir.iterdir())
    for proj_dir in dirs:
        md = proj_dir / "LESSONS_LEARNED.md"
        if md.exists():
            content = md.read_text(encoding="utf-8")
            if "*No entries yet*" not in content and "No entries yet" not in content:
                results.append((proj_dir.name, content))
    return results


def collect_best_practices() -> str:
    bp = REPO_ROOT / "best-practices" / "BEST_PRACTICES.md"
    return bp.read_text(encoding="utf-8") if bp.exists() else ""


def build_output(skills_only: bool = False, project: str | None = None) -> str:
    parts = []

    if not skills_only:
        bp = collect_best_practices()
        if bp:
            parts.append("# Best Practices\n\n" + bp)

    skills = collect_skills()
    if skills:
        parts.append("# Skills\n")
        for name, content in skills:
            parts.append(f"## Skill: {name}\n\n{content}")

    if not skills_only:
        lessons = collect_lessons(project)
        if lessons:
            parts.append("# Lessons Learned\n")
            for name, content in lessons:
                parts.append(f"## Project: {name}\n\n{content}")

    return "\n\n---\n\n".join(parts)


def main() -> None:
    parser = argparse.ArgumentParser(description="Coalesce dev-practices into one doc")
    parser.add_argument("--skills-only", action="store_true")
    parser.add_argument("--project", help="Only include one project's lessons")
    parser.add_argument("--out", help="Write output to this file instead of stdout")
    args = parser.parse_args()

    output = build_output(skills_only=args.skills_only, project=args.project)

    if args.out:
        Path(args.out).write_text(output, encoding="utf-8")
        print(f"Written to {args.out} ({len(output)} chars)")
    else:
        sys.stdout.write(output)


if __name__ == "__main__":
    main()
