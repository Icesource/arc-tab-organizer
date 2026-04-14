# arc-tab-organizer

Reorganize [Arc browser](https://arc.net/)'s sidebar programmatically by editing its local JSON state file directly. Delete duplicate tabs, merge/split Spaces, create Folders, batch-rename tabs with URL rules — all without touching Arc's UI.

Built as a **Claude Code skill** (`SKILL.md` is the agent-facing entry point), but the Python library `arc_sidebar.py` is completely standalone and usable from any script.

> ⚠️ **Unofficial.** This edits Arc's private data file (`~/Library/Application Support/Arc/StorableSidebar.json`) which Arc may change in any future version. Always back up before running. Always quit Arc before writing.

## Why

Arc's sidebar has no bulk-edit UI. Once you have 150 tabs across 8 Spaces with dupes everywhere, cleaning it manually is painful. This library lets an agent (or you) script the cleanup.

It was built in a single session reverse-engineering Arc's `StorableSidebar.json` format, going from a cluttered 6-space / 145-tab / 22-folder / 25-dupe sidebar to 3 clean topic-organized spaces with prefix-tagged tab titles.

## What it can do

- ✅ Delete duplicate tabs (URL-normalized, strips tracking params)
- ✅ Delete empty folders
- ✅ Rename tabs / folders / spaces
- ✅ Batch-rename tabs via URL regex → title rules
- ✅ Move tabs across folders and across Spaces
- ✅ Create new folders at any level
- ✅ Delete entire Spaces (with children relocated)
- ✅ Validate tree integrity before writing (`parentID` ↔ `childrenIds` symmetry)
- ✅ Atomic writes with Swift-style JSON formatting

## Installation

```bash
git clone https://github.com/YOUR_USERNAME/arc-tab-organizer.git ~/Codee/arc-tab-organizer
```

No dependencies beyond Python 3.8+ standard library.

## Quick start

**1. Inspect your current state (read-only):**

```bash
python3 ~/Codee/arc-tab-organizer/example_analyze.py
```

You'll see a summary of Spaces, duplicate counts, empty folders, top domains, and a tree render.

**2. Run a full reorganization:**

First customize the rules in `example_reorganize.py`:

```python
TITLE_RULES = [
    (r'github\.com/.+/pull/\d+',  '[PR] GitHub'),
    (r'linear\.app/.+/issue/',    '[Linear] Ticket'),
]

MOVE_RULES = [
    (r'github\.com',     'Work',     'GitHub'),
    (r'arxiv\.org',      'Learning', 'Papers'),
    (r'youtube\.com',    'Personal', 'Videos'),
]
```

Then:

```bash
# 1. Backup
cp ~/Library/Application\ Support/Arc/StorableSidebar.json \
   /tmp/arc-backup-$(date +%Y%m%d-%H%M%S).json

# 2. Quit Arc
osascript -e 'tell application "Arc" to quit'

# 3. Run
python3 ~/Codee/arc-tab-organizer/example_reorganize.py

# 4. Open Arc and verify
```

Rollback is always one line:

```bash
osascript -e 'tell application "Arc" to quit' && \
cp /tmp/arc-backup-XXXXX.json ~/Library/Application\ Support/Arc/StorableSidebar.json
```

## Library API

```python
from arc_sidebar import ArcSidebar

s = ArcSidebar().load()

# Inspect
print(s.summary())
print(s.render_tree('Work'))
print(s.stats())

# Mutate
s.rename_item(tab_id, 'New Title')
s.delete_item(tab_id)
s.move_item(tab_id, new_parent_id)
s.rename_space(space_id, 'Archive')
folder_id = s.create_folder(parent_container_id, 'References')
folder_id = s.ensure_folder(parent_container_id, 'References')  # idempotent

# Bulk
n = s.delete_duplicate_tabs()
n = s.delete_empty_folders()
n = s.apply_title_rules([(regex, new_title), ...])
n = s.apply_move_rules([(regex, space, folder), ...])

# Validate & save
errors = s.validate()
s.save()  # also validates internally
```

All mutations automatically mirror to Arc's internal `sidebarSyncState.items` shadow copy. The binary `encodedCKRecordFields` (CloudKit metadata) is never touched — Arc regenerates it.

## Files

| File | Purpose |
|---|---|
| [`SKILL.md`](SKILL.md) | Agent-facing entry point with safety protocol, workflow, gotchas |
| [`arc_sidebar.py`](arc_sidebar.py) | Standalone Python library — the `ArcSidebar` class |
| [`DATA_MODEL.md`](DATA_MODEL.md) | Full schema reference for `StorableSidebar.json` |
| [`example_analyze.py`](example_analyze.py) | Read-only analyzer |
| [`example_reorganize.py`](example_reorganize.py) | Template for a full reorg session |

## Safety

This tool modifies Arc's private state file. Before every run:

1. **Back up.** One `cp` command. Keep the backup somewhere you'll remember.
2. **Quit Arc.** Verify with `pgrep -x Arc` — must return empty.
3. **Validate.** The library does it automatically in `save()`, but you can call `validate()` explicitly.
4. **Let the user verify.** Don't reopen Arc in automation — the user should see the result and confirm.
5. **Know your rollback command.** Always have it ready.

See `SKILL.md` → "Safety protocol" for the full checklist.

## Known gotchas

- **Arc reconcile on startup** may revert large structural changes on first open. If so, kill Arc cleanly, wait, and re-apply. Field-level edits (titles) survive reliably.
- **iCloud sync** (if enabled) will overwrite local edits from cloud. Disable in Arc Settings first if conflicts happen.
- **"Recently recovered" folder appearing** after an edit means you broke a parent-child invariant — rollback and check `validate()`.
- **Arc version drift** — this was built against Arc 1.x. Future Arc versions may change the schema.

Full gotcha list in [`SKILL.md`](SKILL.md) and [`DATA_MODEL.md`](DATA_MODEL.md).

## Compatibility

- macOS (Arc is Mac-only)
- Arc 1.x (tested; later versions may need schema updates)
- Python 3.8+
- No external dependencies

## License

MIT — see [`LICENSE`](LICENSE).

## Disclaimer

This project is not affiliated with The Browser Company of New York. Arc is a trademark of The Browser Company. Use at your own risk; always back up your data.
