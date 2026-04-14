---
name: arc-tab-organizer
description: Reorganize Arc browser sidebar directly by editing StorableSidebar.json — delete duplicate tabs, delete empty folders, rename tabs/folders/spaces with clearer names, create new folders, move tabs into folders, merge or delete spaces. Use when the user wants to clean up, dedupe, restructure, or rename anything in Arc's sidebar. Trigger keywords: "整理 Arc tab", "Arc 侧边栏乱", "Arc tab 太多", "清理重复 tab", "合并 Arc space", "重命名 Arc 文件夹", "Arc folder 管理".
---

# Arc Tab Organizer Skill

Reorganize Arc browser's sidebar (Pinned tabs, Folders, Spaces) by directly editing Arc's JSON state file. Reverse-engineered from `~/Library/Application Support/Arc/StorableSidebar.json`.

## When to use

Invoke this skill when the user asks to:
- Delete duplicate tabs in Arc
- Delete empty folders
- Rename tabs/folders/spaces to clearer names
- Merge, split, or delete Spaces
- Move tabs across folders or across Spaces
- Reorganize Arc's sidebar by topic/structure
- Build a Personal/Work separation inside Arc
- Batch-rename tabs with clean prefixes (`[CD]`, `[CR]`, etc.)

Do NOT use for:
- Opening/closing actual browser tabs at runtime (that's AppleScript or Chromium API territory)
- Modifying Arc's Archive (`StorableArchiveItems.json`)
- Anything touching `encodedCKRecordFields` (binary plists — leave alone)

## ⚠️ Safety protocol — follow every time

**1. Always back up first.**
```bash
cp ~/Library/Application\ Support/Arc/StorableSidebar.json \
   /tmp/arc-backup-$(date +%Y%m%d-%H%M%S).json
```
Report the backup path to the user — they need it for rollback.

**2. Always quit Arc before writing.**
```bash
osascript -e 'tell application "Arc" to quit'
sleep 1
pgrep -l Arc | grep -v TrialArchivingS  # verify empty
```
`TrialArchivingS` is `TrialArchivingService`, a macOS system process — ignore it.

**3. Plan first, execute second.** For any destructive change (delete tab, delete space, cross-space move, delete folder), generate a concrete plan, show the user as markdown, and wait for approval. Only skip the plan step if user has explicitly said "just do it" or "go aggressive".

**4. Validate before writing.** Use `ArcSidebar.validate()` — every `childrenId` must reference an existing item, every `parentID` must be null or reference an existing item. Never write if validation fails.

**5. Write atomically.** The library does this via `path + '.tmp'` + `os.replace` — don't bypass.

**6. Don't reopen Arc yourself.** Tell the user to open Arc and report what they see. Re-opening Arc is their verification step, not part of the execution.

**7. If the user reports "no change" after they opened Arc:** it means Arc's reconcile kicked in and reverted your edits. Procedure:
  - Kill Arc again
  - Re-run the same write (experimental: sometimes it sticks on the second try after Arc has fully flushed)
  - If still reverted: the changes are structural (delete space / move across space) and Arc is pulling from either `encodedCKRecordFields` binary plists or iCloud sync. Ask user to check Arc Settings for iCloud sync toggle and disable it, then retry.

**8. Rollback path** should always be one shell command away. Give it to user after every write:
```bash
osascript -e 'tell application "Arc" to quit' && \
cp /tmp/arc-backup-XXX.json ~/Library/Application\ Support/Arc/StorableSidebar.json
```

## The library: `arc_sidebar.py`

All mutations go through `ArcSidebar` class. Typical flow:

```python
import os
import sys
sys.path.insert(0, os.path.expanduser('~/path/to/arc-tab-organizer'))
from arc_sidebar import ArcSidebar

s = ArcSidebar()
s.load()

# Inspect
print(s.summary())
print(s.render_tree('Work'))

# Dedupe
n = s.delete_duplicate_tabs()
print(f"deleted {n} dupes")

# Delete empty folders
n = s.delete_empty_folders()

# Rename
old_sid, _ = s.space_by_title('Untitled')
s.rename_space(old_sid, 'Work')

# Find a tab and move it
tab_id = s.find_tab_by_url('https://example.com/foo')
work_pinned = s.get_pinned_container('Work')
folder_id = s.ensure_folder(work_pinned, 'References')
s.move_item(tab_id, folder_id)

# Save (validates internally)
s.save()
```

## Typical workflow for a full reorganization

Based on the session this skill came from, the canonical pattern is:

**Phase 1 — Dedupe + structural cleanup**
1. Delete duplicate tabs (URL-normalized)
2. Delete empty folders
3. Cross-space moves: move tabs/folders from obsolete spaces into a target space's container
4. Delete now-empty spaces
5. Rename spaces

**Phase 2 — Title cleanup**
6. Rename tabs by URL pattern with clearer prefixed titles (`[CD]`, `[CR]`, `[Diamond]`, etc.)
7. Rename folders for consistency

**Phase 3 — In-space organization**
8. Create new topic folders (e.g., `Personal / 工具`, `Yuque / 文档`, `IdeaTALK`)
9. Move loose top-level tabs into their matching folders via URL rules
10. Rename existing folders to cleaner names

Doing all three phases in one script works, but **tell user to verify after Phase 1** before doing Phase 2/3 — structural changes are the riskiest and catching a bug early is cheaper.

## URL pattern rules — pattern

Build a list of `(regex, new_title)` tuples for batch rename, and `(regex, space_name, target_folder_name)` for batch move. Match order matters — put most-specific rules first.

Example:
```python
TITLE_RULES = [
    (r'github\.com/.+/pull/\d+',        '[PR] GitHub'),
    (r'github\.com/.+/issues/\d+',      '[Issue] GitHub'),
    (r'linear\.app/.+/issue/',          '[Linear] Ticket'),
    (r'notion\.so',                     'Notion'),
    (r'^https?://localhost:\d+',        '[Local] Dev'),
]

MOVE_RULES = [
    (r'github\.com',    'Work',     'GitHub'),
    (r'arxiv\.org',     'Learning', 'Papers'),
    (r'youtube\.com',   'Personal', 'Videos'),
]
```

## Data model quick reference

See `DATA_MODEL.md` for the full schema. Critical points:

- `sidebar.containers[1].items` is an **alternating list** `[id, obj, id, obj, ...]`, not a dict. Use `parse_alt` / `ser_alt`.
- `sidebarSyncState.items` is a **mirror** wrapped as `{value: {...}, encodedCKRecordFields: "<base64>"}`. Always mirror your mutations to both.
- `encodedCKRecordFields` is a binary plist containing CloudKit metadata. **Never touch it.** New items can omit it entirely — Arc will regenerate.
- Each item's `data` has exactly one of: `tab`, `list` (= folder), `itemContainer` (= space pinned/unpinned root), `splitView`.
- A Space's `containerIDs` is alternating `[tag, id, tag, id]` where tag is `pinned` or `unpinned`.

## Known gotchas

- **"Recently recovered" folder appearing** → You broke a parent-child invariant. Arc salvages orphan items here. Validate before writing.
- **Changes revert after Arc reopens** → Arc reconciled against local snapshots or iCloud. See protocol step 7.
- **File size dropping dramatically** → You serialized without `indent=2` (Python compact mode). Arc still accepts this, but re-run with `indent=2` + Swift-style `" : "` separator regex for readability and future-proofing. The library's `save()` handles this.
- **`pgrep Arc` returning `TrialArchivingS`** → Not Arc, it's a macOS system service. Filter it out.
- **`createdAt` values** → Swift reference date (seconds since 2001-01-01 UTC), not Unix epoch. Use `time.time() - 978307200`.
- **New folder UUIDs** → Must be uppercase per Arc's format. Use `str(uuid.uuid4()).upper()`.
- **Dingtalk docs with invisible unicode in titles** → They have chars in U+2060-U+2080 range. Detect via `sum(ord(c) in range(0x2060, 0x2080) for c in title) > 5`. Rename by URL-based heuristic.

## Files in this skill

- `SKILL.md` — this file
- `arc_sidebar.py` — reusable library (`ArcSidebar` class)
- `DATA_MODEL.md` — detailed schema reference
- `example_analyze.py` — prints current sidebar tree + stats
- `example_reorganize.py` — skeleton for a full reorg session

## History

Built 2026-04 after a real reorganization session that reverse-engineered Arc's `StorableSidebar.json` format from scratch. Took a cluttered sidebar (6 spaces / 145 tabs / 22 folders / 25+ duplicates) down to 3 clean topic-organized spaces. All findings — including the reconcile-revert gotcha and the empty `encodedCKRecordFields` trick for new items — are captured in this skill.
