"""
generate_onboarding.py — generate a project-specific onboarding document
by combining NEW_PROJECT.md with relevant skills and existing lessons.

Usage:
    python tools/generate_onboarding.py --project herb-drug-checker
    python tools/generate_onboarding.py --project regime-flip-indicator --skills railway-fastapi-react yfinance-scanner qa-agent
    python tools/generate_onboarding.py --project my-new-project --out onboarding.md
"""

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent


def read_file(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate project onboarding doc")
    parser.add_argument("--project", required=True, help="Project name (matches projects/ directory)")
    parser.add_argument("--skills", nargs="*", help="Skill names to include")
    parser.add_argument("--out", help="Output file path (default: stdout)")
    args = parser.parse_args()

    parts = []

    # Base onboarding checklist
    base = read_file(REPO_ROOT / "onboarding" / "NEW_PROJECT.md")
    if base:
        parts.append(f"# Onboarding: {args.project}\n\n{base}")

    # Project-specific lessons (if the project already exists)
    lessons_path = REPO_ROOT / "projects" / args.project / "LESSONS_LEARNED.md"
    lessons = read_file(lessons_path)
    if lessons and "No entries yet" not in lessons:
        parts.append(f"# Prior Lessons — {args.project}\n\n{lessons}")

    # Requested skills
    if args.skills:
        skill_parts = []
        for skill_name in args.skills:
            skill_path = REPO_ROOT / "skills" / skill_name / "SKILL.md"
            content = read_file(skill_path)
            if content:
                skill_parts.append(f"## {skill_name}\n\n{content}")
            else:
                print(f"  Warning: skill '{skill_name}' not found", file=sys.stderr)
        if skill_parts:
            parts.append("# Relevant Skills\n\n" + "\n\n---\n\n".join(skill_parts))

    # Best practices (always include)
    bp = read_file(REPO_ROOT / "best-practices" / "BEST_PRACTICES.md")
    if bp:
        parts.append(f"# Best Practices\n\n{bp}")

    output = "\n\n---\n\n".join(parts)

    if args.out:
        Path(args.out).write_text(output, encoding="utf-8")
        print(f"Written to {args.out} ({len(output):,} chars)")
    else:
        sys.stdout.write(output)


if __name__ == "__main__":
    main()
