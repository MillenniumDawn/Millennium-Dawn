"""Check project skills and the docs index, and optionally link .agents clients."""

import argparse
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / ".claude/skills"
DOCS_INDEX = ROOT / ".claude/docs/documentation-references.md"
LINK = ROOT / ".agents/skills"
REPO_PATH = re.compile(r"(?<![\w/])(?:\.[\w-]+|docs|tools)/[\w./-]+\.(?:md|py|json)\b")
LOCAL_LINK = re.compile(r"\]\(([^:/#\s][^:#\s)]*\.md)(?:#[^)]*)?\)")


def check_skills() -> None:
    folders = sorted(path for path in SKILLS.iterdir() if path.is_dir())
    if not folders:
        raise SystemExit(f"No skills found in {SKILLS}")
    for folder in folders:
        skill = folder / "SKILL.md"
        if not skill.is_file():
            raise SystemExit(f"Missing skill definition: {skill}")
        text = skill.read_text(encoding="utf-8")
        header, end, _ = text.removeprefix("---\n").partition("\n---\n")
        if (
            not text.startswith("---\n")
            or not end
            or f"name: {folder.name}" not in header.splitlines()
        ):
            raise SystemExit(f"{skill}: expected name: {folder.name} in frontmatter")
        if not re.search(r"^description: \S", header, re.MULTILINE):
            raise SystemExit(f"{skill}: missing description in frontmatter")
        for path in folder.rglob("*.md"):
            body = text if path == skill else path.read_text(encoding="utf-8")
            for pattern, base in ((REPO_PATH, ROOT), (LOCAL_LINK, path.parent)):
                for target in pattern.findall(body):
                    if not (base / target).is_file():
                        raise SystemExit(f"{path}: missing reference {target}")
    print(f"Checked {len(folders)} project skills.")


def check_docs_index() -> None:
    index = DOCS_INDEX.read_text(encoding="utf-8")
    unlisted = [
        doc.name
        for doc in sorted(DOCS_INDEX.parent.glob("*.md"))
        if doc != DOCS_INDEX and f"`{doc.name}`" not in index
    ]
    if unlisted:
        raise SystemExit(
            f"Not listed in {DOCS_INDEX.name}, add or delete: {', '.join(unlisted)}"
        )


def link_skills() -> None:
    if LINK.parent.is_symlink() or LINK.parent.is_junction():
        raise SystemExit(f"Refusing to modify a linked directory: {LINK.parent}")
    LINK.parent.mkdir(exist_ok=True)
    if LINK.is_symlink() or LINK.is_junction():
        if LINK.resolve() != SKILLS:
            raise SystemExit(f"Refusing to redirect {LINK}")
        return

    backup = LINK.with_name("skills.backup")
    previous = LINK.exists()
    if previous:
        if not LINK.is_dir() or backup.exists(follow_symlinks=False):
            raise SystemExit(f"Cannot safely back up {LINK} to {backup}")
        LINK.rename(backup)
    try:
        LINK.symlink_to("../.claude/skills", target_is_directory=True)
    except OSError:
        if previous and not LINK.exists(follow_symlinks=False):
            backup.rename(LINK)
        raise
    if previous:
        print(f"Saved previous skills in {backup}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--link",
        action="store_true",
        help="Back up local copies and link .agents/skills",
    )
    args = parser.parse_args()
    check_skills()
    check_docs_index()
    if args.link:
        link_skills()
    if LINK.exists(follow_symlinks=False) and LINK.resolve() != SKILLS:
        raise SystemExit(f"{LINK} does not point to {SKILLS}")
