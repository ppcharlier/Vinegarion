import os
from datetime import datetime
from pathlib import Path


VINEGARION_DIR = "_vinegarion"


def get_artifacts_dir(repo_root: str) -> Path:
    """Get or create the _vinegarion artifacts directory."""
    artifacts = Path(repo_root) / VINEGARION_DIR
    artifacts.mkdir(exist_ok=True)
    return artifacts


def generate_task_id(prompt: str) -> str:
    """Generate a task ID from date + sanitized prompt."""
    date = datetime.now().strftime("%Y-%m-%d")
    slug = prompt[:40].lower()
    slug = "".join(c if c.isalnum() or c == "-" else "-" for c in slug)
    slug = slug.strip("-")
    return f"{date}-{slug}"


def write_spec(repo_root: str, task_id: str, content: str) -> str:
    """Write a spec file and return its path."""
    specs_dir = get_artifacts_dir(repo_root) / "specs"
    specs_dir.mkdir(exist_ok=True)
    path = specs_dir / f"{task_id}.md"
    path.write_text(content, encoding="utf-8")
    return str(path)


def write_review(repo_root: str, task_id: str, iteration: int, content: str) -> str:
    """Write a review file and return its path."""
    reviews_dir = get_artifacts_dir(repo_root) / "reviews"
    reviews_dir.mkdir(exist_ok=True)
    path = reviews_dir / f"{task_id}_r{iteration}.md"
    path.write_text(content, encoding="utf-8")
    return str(path)


def read_spec(repo_root: str, task_id: str) -> str:
    """Read a spec file. Returns empty string if not found."""
    path = Path(repo_root) / VINEGARION_DIR / "specs" / f"{task_id}.md"
    if path.exists():
        return path.read_text(encoding="utf-8")
    return ""


def ensure_aiderignore(repo_root: str):
    """Ensure _vinegarion/ is in .aiderignore so it doesn't pollute repo-map."""
    ignore_path = Path(repo_root) / ".aiderignore"
    entry = VINEGARION_DIR + "/"

    if ignore_path.exists():
        content = ignore_path.read_text(encoding="utf-8")
        if entry in content:
            return
        content = content.rstrip("\n") + "\n" + entry + "\n"
    else:
        content = entry + "\n"

    ignore_path.write_text(content, encoding="utf-8")
