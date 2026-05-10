"""
Coalesce Agent — reads LESSONS_LEARNED.md from all registered projects,
calls Claude API to synthesize patterns, updates BEST_PRACTICES.md.

Usage: python tools/coalesce.py
Auto-triggered: after each QA run via qa_agent.py
"""
import os
import json
import pathlib
from datetime import datetime

PROJECTS_DIR = pathlib.Path(__file__).parent.parent / "projects"
BEST_PRACTICES_FILE = pathlib.Path(__file__).parent.parent / "best-practices" / "BEST_PRACTICES.md"
HISTORY_DIR = pathlib.Path(__file__).parent.parent / "best-practices" / "history"

def load_all_lessons() -> dict:
    lessons = {}
    for project_dir in PROJECTS_DIR.iterdir():
        lessons_file = project_dir / "LESSONS_LEARNED.md"
        if lessons_file.exists():
            lessons[project_dir.name] = lessons_file.read_text(encoding="utf-8")
    return lessons

def synthesize_with_claude(lessons: dict) -> str:
    import anthropic
    client = anthropic.Anthropic()

    lessons_text = "\n\n---\n\n".join(
        f"## Project: {name}\n\n{content}"
        for name, content in lessons.items()
    )

    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=4000,
        messages=[{
            "role": "user",
            "content": f"""You are a senior software architect analyzing lessons learned across multiple projects.

Read the following lessons learned from different projects and synthesize them into a refined best practices document.

For each pattern:
1. Identify if it appears in multiple projects (higher confidence)
2. Note any conflicts between projects
3. Provide a clear, actionable recommendation
4. Include code examples where relevant

Format as a markdown document with sections:
- Architecture Patterns
- Database Patterns
- Deployment Patterns
- Testing Patterns
- Common Pitfalls
- Recommended Project Structure

LESSONS LEARNED:
{lessons_text}

Produce BEST_PRACTICES.md content only, no preamble."""
        }]
    )
    return response.content[0].text

def update_best_practices(content: str):
    # Archive current version
    HISTORY_DIR.mkdir(exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    if BEST_PRACTICES_FILE.exists():
        archive = HISTORY_DIR / f"BEST_PRACTICES_{timestamp}.md"
        archive.write_text(BEST_PRACTICES_FILE.read_text(encoding="utf-8"), encoding="utf-8")

    # Write new version
    BEST_PRACTICES_FILE.parent.mkdir(exist_ok=True)
    BEST_PRACTICES_FILE.write_text(content, encoding="utf-8")
    print(f"[coalesce] Updated BEST_PRACTICES.md")

def main():
    print("[coalesce] Loading lessons from all projects...")
    lessons = load_all_lessons()
    if not lessons:
        print("[coalesce] No lessons found — add projects to projects/ folder")
        return

    print(f"[coalesce] Synthesizing {len(lessons)} projects with Claude...")
    refined = synthesize_with_claude(lessons)
    update_best_practices(refined)
    print("[coalesce] Done.")

if __name__ == "__main__":
    main()
