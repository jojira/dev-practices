"""
Generate a tailored NEW_PROJECT.md onboarding checklist for a specific project type.

Usage: python tools/generate_onboarding.py --type "fastapi-react-railway"
"""
import argparse
import pathlib
import anthropic

SKILLS_DIR = pathlib.Path(__file__).parent.parent / "skills"
BEST_PRACTICES = pathlib.Path(__file__).parent.parent / "best-practices" / "BEST_PRACTICES.md"
OUTPUT = pathlib.Path(__file__).parent.parent / "onboarding" / "NEW_PROJECT.md"

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--type", required=True, help="Project type description")
    args = parser.parse_args()

    skills_content = ""
    for skill_dir in SKILLS_DIR.iterdir():
        skill_file = skill_dir / "SKILL.md"
        if skill_file.exists():
            skills_content += f"\n\n## {skill_dir.name}\n\n{skill_file.read_text(encoding='utf-8')}"

    best_practices = BEST_PRACTICES.read_text(encoding="utf-8") if BEST_PRACTICES.exists() else ""

    client = anthropic.Anthropic()
    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=3000,
        messages=[{
            "role": "user",
            "content": f"""Generate a NEW_PROJECT.md onboarding checklist for a {args.type} project.

Use the following skills and best practices as your source of truth.

BEST PRACTICES:
{best_practices}

AVAILABLE SKILLS:
{skills_content}

Produce a checklist with:
1. Project setup steps (in order)
2. Required files to create
3. Common gotchas to watch for
4. First-hour checklist
5. Pre-deploy checklist

Be specific and actionable. Include exact commands and code snippets."""
        }]
    )

    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text(response.content[0].text, encoding="utf-8")
    print(f"[onboarding] Generated {OUTPUT}")

if __name__ == "__main__":
    main()
