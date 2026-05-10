"""
update_skills.py — add or overwrite a skill from stdin or a file.

Usage:
    python tools/update_skills.py railway-fastapi-react          # open editor
    python tools/update_skills.py my-new-skill --from file.md    # from file
    cat notes.md | python tools/update_skills.py my-skill --stdin
    python tools/update_skills.py --list                          # show all skills
"""

import argparse
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent
SKILLS_DIR = REPO_ROOT / "skills"

SKILL_TEMPLATE = """# Skill: {name}

## What this covers
TODO

## Key pattern

```python
# TODO
```

## Gotchas
- TODO
"""


def list_skills() -> None:
    for d in sorted(SKILLS_DIR.iterdir()):
        if (d / "SKILL.md").exists():
            first_line = (d / "SKILL.md").read_text(encoding="utf-8").splitlines()[0]
            print(f"  {d.name:30s}  {first_line.lstrip('# ')}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Add or update a skill")
    parser.add_argument("name", nargs="?", help="Skill directory name (kebab-case)")
    parser.add_argument("--from", dest="from_file", help="Read skill content from file")
    parser.add_argument("--stdin", action="store_true", help="Read skill content from stdin")
    parser.add_argument("--list", action="store_true", help="List all skills")
    args = parser.parse_args()

    if args.list:
        list_skills()
        return

    if not args.name:
        parser.print_help()
        sys.exit(1)

    skill_dir = SKILLS_DIR / args.name
    skill_dir.mkdir(parents=True, exist_ok=True)
    skill_file = skill_dir / "SKILL.md"

    if args.stdin:
        content = sys.stdin.read()
    elif args.from_file:
        content = Path(args.from_file).read_text(encoding="utf-8")
    elif skill_file.exists():
        # Open existing file in editor
        editor = "notepad" if sys.platform == "win32" else (
            subprocess.run(["git", "config", "core.editor"], capture_output=True, text=True).stdout.strip()
            or "nano"
        )
        subprocess.run([editor, str(skill_file)])
        return
    else:
        content = SKILL_TEMPLATE.format(name=args.name.replace("-", " ").title())

    skill_file.write_text(content, encoding="utf-8")
    print(f"Written: {skill_file}")
    print(f"  git add {skill_file.relative_to(REPO_ROOT)} && git commit -m 'skill: update {args.name}'")


if __name__ == "__main__":
    main()
