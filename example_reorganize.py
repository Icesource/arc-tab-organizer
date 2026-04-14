#!/usr/bin/env python3
"""
Template for a full Arc sidebar reorganization session.

This is the exact pattern used in the 2026-04-14 session: dedupe →
delete empty folders → rename spaces → apply title rules → create
new folders → move loose tabs into folders → validate → write.

⚠️ Customize the RULES sections for your own situation before running.
⚠️ MAKE SURE ARC IS QUIT before running:
       osascript -e 'tell application "Arc" to quit'
⚠️ BACK UP FIRST:
       cp ~/Library/Application\\ Support/Arc/StorableSidebar.json \\
          /tmp/arc-backup-$(date +%Y%m%d-%H%M%S).json

Usage:
    python3 example_reorganize.py
"""
import os
import sys
import subprocess

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from arc_sidebar import ArcSidebar


# ============================================================================
# CUSTOMIZE THESE RULES
# ============================================================================

# Title rewrite rules: (url_regex, new_title)
# Order matters — most specific first.
TITLE_RULES = [
    # Examples — replace with your own URLs/titles:
    (r'github\.com/.+/pull/\d+',                       '[PR] GitHub'),
    (r'github\.com/.+/issues/\d+',                     '[Issue] GitHub'),
    (r'linear\.app/.+/issue/',                         '[Linear] Ticket'),
    (r'notion\.so',                                    'Notion'),
    (r'stackoverflow\.com/questions',                  '[SO] Question'),
    (r'news\.ycombinator\.com',                        'Hacker News'),
    (r'^https?://localhost:\d+',                       '[Local] Dev'),
]

# Move rules: (url_regex, space_title, target_folder_title)
# Only applies to loose tabs (directly under a pinned container).
# Target folder is created if not present.
MOVE_RULES = [
    # Examples — replace with your own:
    (r'github\.com',                         'Work',     'GitHub'),
    (r'linear\.app',                         'Work',     'Linear'),
    (r'figma\.com',                          'Work',     'Figma'),
    (r'stackoverflow\.com',                  'Work',     'References'),
    (r'youtube\.com|bilibili\.com',          'Personal', '视频'),
    (r'twitter\.com|x\.com',                 'Personal', '社交'),
    (r'arxiv\.org',                          'Learning', '论文'),
]

# Folder renames: (space_title, old_title, new_title)
FOLDER_RENAMES = [
    # Example: ('Work', 'inbox', 'Inbox'),
]

# Space renames: (old_title, new_title)
SPACE_RENAMES = [
    # Example: ('Untitled', 'Work'),
]


# ============================================================================
# EXECUTION
# ============================================================================

def require_arc_quit():
    """Abort if Arc is running."""
    try:
        out = subprocess.check_output(['pgrep', '-x', 'Arc'], text=True).strip()
        if out:
            print(f"ERROR: Arc is still running (pid {out}).", file=sys.stderr)
            print("Run: osascript -e 'tell application \"Arc\" to quit'", file=sys.stderr)
            sys.exit(1)
    except subprocess.CalledProcessError:
        pass  # pgrep returns nonzero when nothing matches — good


def main():
    require_arc_quit()

    s = ArcSidebar().load()

    print("BEFORE:")
    print(s.summary())
    print(s.stats())
    print()

    # Phase 1: dedupe & empty folders
    n_dupes = s.delete_duplicate_tabs()
    n_empty = s.delete_empty_folders()
    print(f"Phase 1: deleted {n_dupes} dupes, {n_empty} empty folders")

    # Phase 2: rename spaces
    for old, new in SPACE_RENAMES:
        sid, sp = s.space_by_title(old)
        if sid:
            s.rename_space(sid, new)
            print(f"Phase 2: renamed space {old!r} -> {new!r}")

    # Phase 2b: rename folders
    for space, old, new in FOLDER_RENAMES:
        pc = s.get_pinned_container(space)
        if pc:
            fid = s.find_folder_in_container(pc, old)
            if fid:
                s.rename_item(fid, new)
                print(f"Phase 2b: renamed folder [{space}] {old!r} -> {new!r}")

    # Phase 3: rename tabs by URL rules
    n_renamed = s.apply_title_rules(TITLE_RULES)
    print(f"Phase 3: renamed {n_renamed} tabs by URL rules")

    # Phase 4: move loose tabs into folders
    n_moved = s.apply_move_rules(MOVE_RULES)
    print(f"Phase 4: moved {n_moved} loose tabs into folders")

    # Validate
    errors = s.validate()
    if errors:
        print(f"\nVALIDATION FAILED: {len(errors)} errors", file=sys.stderr)
        for e in errors[:10]:
            print(f"  {e}", file=sys.stderr)
        sys.exit(1)

    # Save
    size = s.save()
    print(f"\nSAVED {size} bytes")

    # Final report
    s2 = ArcSidebar().load()
    print("\nAFTER:")
    print(s2.summary())
    print()
    print("Now open Arc and verify. Rollback with:")
    print("  osascript -e 'tell application \"Arc\" to quit'")
    print("  cp /tmp/arc-backup-XXXXX.json ~/Library/Application\\ Support/Arc/StorableSidebar.json")


if __name__ == '__main__':
    main()
