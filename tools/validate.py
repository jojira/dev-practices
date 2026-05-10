"""
End-to-end validation of the coalesce engine.
Runs the full pipeline and produces a validation report.

Usage: python tools/validate.py --projects regime-flip-indicator trading-for-dummies
"""
import argparse
import io
import pathlib
import subprocess
import sys
from datetime import datetime

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
elif sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

ROOT = pathlib.Path(__file__).parent.parent

def run_step(name: str, cmd: list) -> bool:
    print(f"\n{'='*60}")
    print(f"STEP: {name}")
    print(f"{'='*60}")
    result = subprocess.run(cmd, cwd=ROOT / "tools")
    return result.returncode == 0

def validate_outputs() -> list:
    issues = []

    bp = ROOT / "best-practices" / "BEST_PRACTICES.md"
    if not bp.exists():
        issues.append("❌ BEST_PRACTICES.md not generated")
    elif len(bp.read_text(encoding="utf-8")) < 500:
        issues.append("❌ BEST_PRACTICES.md seems too short")
    else:
        print(f"✅ BEST_PRACTICES.md generated ({len(bp.read_text(encoding='utf-8'))} chars)")

    op = ROOT / "onboarding" / "NEW_PROJECT.md"
    if not op.exists():
        issues.append("❌ NEW_PROJECT.md not generated")
    else:
        print(f"✅ NEW_PROJECT.md generated ({len(op.read_text(encoding='utf-8'))} chars)")

    for project_dir in (ROOT / "projects").iterdir():
        ll = project_dir / "LESSONS_LEARNED.md"
        if not ll.exists():
            issues.append(f"❌ {project_dir.name}/LESSONS_LEARNED.md missing")
        elif len(ll.read_text(encoding="utf-8")) < 200:
            issues.append(f"⚠️  {project_dir.name}/LESSONS_LEARNED.md seems thin")
        else:
            print(f"✅ {project_dir.name}/LESSONS_LEARNED.md present")

    return issues

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--projects", nargs="+", default=["regime-flip-indicator"])
    args = parser.parse_args()

    print(f"\n🔍 Validating coalesce engine with projects: {args.projects}")
    print(f"   Timestamp: {datetime.now().isoformat()}\n")

    steps = [
        ("Install requirements", [sys.executable, "-m", "pip", "install", "-r", "requirements.txt", "-q"]),
        ("Run coalesce agent", [sys.executable, "coalesce.py"]),
        ("Generate onboarding", [sys.executable, "generate_onboarding.py", "--type", "fastapi-react-railway-postgresql"]),
        ("Check skill alignment", [sys.executable, "update_skills.py"]),
    ]

    for name, cmd in steps:
        ok = run_step(name, cmd)
        if not ok:
            print(f"❌ Step failed: {name}")
            sys.exit(1)

    print(f"\n{'='*60}")
    print("VALIDATION RESULTS")
    print(f"{'='*60}")
    issues = validate_outputs()

    if issues:
        print("\nIssues found:")
        for issue in issues:
            print(f"  {issue}")
    else:
        print("\n✅ All outputs validated successfully")

    print(f"\nValidation complete. Check:")
    print(f"  best-practices/BEST_PRACTICES.md")
    print(f"  onboarding/NEW_PROJECT.md")

if __name__ == "__main__":
    main()
