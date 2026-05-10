"""
Compares each skill against current BEST_PRACTICES.md and proposes updates.
Usage: python tools/update_skills.py
"""
import io
import sys
import pathlib
import anthropic

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
elif sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

SKILLS_DIR = pathlib.Path(__file__).parent.parent / "skills"
BEST_PRACTICES = pathlib.Path(__file__).parent.parent / "best-practices" / "BEST_PRACTICES.md"

def check_skill(skill_name: str, skill_content: str, best_practices: str) -> str:
    client = anthropic.Anthropic()
    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=2000,
        messages=[{
            "role": "user",
            "content": f"""Compare this skill against the current best practices.

Identify:
1. Anything in the skill that contradicts best practices
2. Anything in best practices that should be added to the skill
3. Rate alignment: HIGH / MEDIUM / LOW

SKILL ({skill_name}):
{skill_content}

BEST PRACTICES:
{best_practices}

Be concise. List specific line-level changes needed, if any."""
        }]
    )
    return response.content[0].text

def main():
    if not BEST_PRACTICES.exists():
        print("[update_skills] No BEST_PRACTICES.md found — run coalesce.py first")
        return

    best_practices = BEST_PRACTICES.read_text(encoding="utf-8")

    for skill_dir in SKILLS_DIR.iterdir():
        skill_file = skill_dir / "SKILL.md"
        if not skill_file.exists():
            continue
        print(f"\n[update_skills] Checking {skill_dir.name}...")
        result = check_skill(skill_dir.name, skill_file.read_text(encoding="utf-8"), best_practices)
        print(result)
        print("-" * 60)

if __name__ == "__main__":
    main()
