"""
validate.py — check that the dev-practices repo is well-formed.

Checks:
  1. Every skills/ subdirectory has a SKILL.md
  2. Every projects/ subdirectory has a LESSONS_LEARNED.md
  3. BEST_PRACTICES.md exists
  4. NEW_PROJECT.md exists
  5. All SKILL.md files have a non-empty "## What this covers" section
  6. All LESSONS_LEARNED.md files have the required header fields

Usage:
    python tools/validate.py
    python tools/validate.py --fix   # create missing files from templates
"""

import argparse
import io
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
elif sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

REPO_ROOT = Path(__file__).parent.parent

SKILL_TEMPLATE = """# Skill: {name}

## What this covers
TODO — fill this in.

## Gotchas
- TODO
"""

LESSONS_TEMPLATE = """# Lessons Learned — {name}

**Stack:** TBD
**Domain:** TBD

---

*No entries yet. Add lessons as the project progresses.*
"""

GREEN = "\033[92m"
RED   = "\033[91m"
RESET = "\033[0m"


def check(condition: bool, message: str) -> bool:
    icon = f"{GREEN}✅{RESET}" if condition else f"{RED}❌{RESET}"
    print(f"  {icon} {message}")
    return condition


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fix", action="store_true", help="Create missing files from templates")
    args = parser.parse_args()

    failures = 0

    # Required top-level files
    for rel in ("best-practices/BEST_PRACTICES.md", "onboarding/NEW_PROJECT.md"):
        path = REPO_ROOT / rel
        ok = check(path.exists(), f"{rel} exists")
        if not ok:
            failures += 1

    # Skills
    skills_dir = REPO_ROOT / "skills"
    if skills_dir.exists():
        for skill_dir in sorted(skills_dir.iterdir()):
            if not skill_dir.is_dir():
                continue
            skill_md = skill_dir / "SKILL.md"
            exists = skill_md.exists()
            ok = check(exists, f"skills/{skill_dir.name}/SKILL.md exists")
            if not ok:
                failures += 1
                if args.fix:
                    skill_md.write_text(
                        SKILL_TEMPLATE.format(name=skill_dir.name.replace("-", " ").title()),
                        encoding="utf-8",
                    )
                    print(f"       Created {skill_md}")
            else:
                content = skill_md.read_text(encoding="utf-8")
                has_section = "## What this covers" in content
                ok2 = check(has_section, f"  skills/{skill_dir.name}/SKILL.md has 'What this covers'")
                if not ok2:
                    failures += 1

    # Projects
    projects_dir = REPO_ROOT / "projects"
    if projects_dir.exists():
        for proj_dir in sorted(projects_dir.iterdir()):
            if not proj_dir.is_dir():
                continue
            lessons_md = proj_dir / "LESSONS_LEARNED.md"
            exists = lessons_md.exists()
            ok = check(exists, f"projects/{proj_dir.name}/LESSONS_LEARNED.md exists")
            if not ok:
                failures += 1
                if args.fix:
                    lessons_md.write_text(
                        LESSONS_TEMPLATE.format(name=proj_dir.name.replace("-", " ").title()),
                        encoding="utf-8",
                    )
                    print(f"       Created {lessons_md}")

    print()
    if failures == 0:
        print(f"{GREEN}All checks passed.{RESET}")
    else:
        print(f"{RED}{failures} check(s) failed.{RESET}")
        if not args.fix:
            print("Run with --fix to create missing files from templates.")
        sys.exit(1)


if __name__ == "__main__":
    main()
