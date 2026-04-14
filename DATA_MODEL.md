# Arc StorableSidebar.json Data Model

Reverse-engineered from Arc 1.x (Mac) via manual inspection. Not official — may break on future Arc versions.

File location: `~/Library/Application Support/Arc/StorableSidebar.json`

## Top-level shape

```json
{
  "sidebarSyncState": { ... },   // CloudKit sync mirror
  "sidebar": { ... },             // The authoritative local state
  "version": 1,
  "firebaseSyncState": { ... }    // Firebase sync, usually empty
}
```

Both `sidebarSyncState` and `sidebar` are important — mutations must be mirrored.

## `sidebar.containers`

```json
"sidebar": {
  "containers": [
    {"global": {}},                           // [0] empty global container
    {                                         // [1] the actual user sidebar
      "spaces": [sid, sp, sid, sp, ...],      // alternating list
      "items": [iid, item, iid, item, ...],   // alternating list
      "topAppsContainerIDs": [...]            // top apps / favorites — don't touch
    }
  ]
}
```

**Alternating list format**: `[id_string, obj_dict, id_string, obj_dict, ...]`. This is how Arc's Swift `Dictionary`-with-preserved-order serializes to JSON. Parse into an `OrderedDict` and serialize back.

## Item shape

Every item in `containers[1].items` has:

```json
{
  "id": "UUID-UPPERCASE",
  "title": "user-visible title" | null,
  "parentID": "UUID-of-parent" | null,
  "childrenIds": ["UUID", "UUID", ...],
  "createdAt": 772946222.54363,       // Swift reference date (secs since 2001-01-01 UTC)
  "isUnread": false,
  "originatingDevice": "UUID",
  "data": { ... }                      // exactly one of the type variants below
}
```

### `data` variants

| Variant | Meaning | Visible in Arc UI |
|---|---|---|
| `{"tab": {...}}` | A tab | Yes, as a tab |
| `{"list": {}}` | A folder | Yes, as a user-clickable folder |
| `{"itemContainer": {...}}` | Root container of a space's pinned or unpinned area | No — it's the parent of the Space's top-level children |
| `{"splitView": {...}}` | A multi-tab split view | Yes, as grouped tabs |

### `data.tab` subfields

```json
"tab": {
  "savedURL": "https://...",          // the canonical URL
  "currentURL": "https://...",        // may differ if user navigated
  "savedTitle": "...",                // fallback title
  "activeTabURL": "...",
  // ... plus other fields Arc uses for tab state
}
```

Prefer `savedURL`, fall back to `currentURL`.

### `data.itemContainer` subfields

```json
"itemContainer": {
  "containerType": {
    "spaceItems": {"_0": "SPACE-UUID"}   // links back to the Space
  }
}
```

The `parentID` of an `itemContainer` item is always `null` (containers are tree roots).

## Space shape

```json
{
  "id": "UUID",
  "title": "Space name",
  "containerIDs": ["pinned", "PINNED-CID", "unpinned", "UNPINNED-CID"],
  "customInfo": { ... },              // theme, colors, icons
  // ... plus Arc UI state
}
```

`containerIDs` is alternating `[tag, container_id, tag, container_id]` where tag is `"pinned"` or `"unpinned"`. Each CID matches an item in `containers[1].items` with `data.itemContainer`.

## Sync mirror: `sidebarSyncState`

```json
"sidebarSyncState": {
  "lastSuccessfulSyncDate": 797852587.363433,
  "spaceModels": [sid, wrapper, sid, wrapper, ...],  // alternating mirror of spaces
  "container": {...},
  "items": [iid, wrapper, iid, wrapper, ...],        // alternating mirror of items
  "syncMetadata": {...}
}
```

Each `wrapper`:

```json
{
  "value": { ...same shape as the item in sidebar.containers[1].items... },
  "encodedCKRecordFields": "YnBsaXN0MDD..."    // base64 of binary plist — CloudKit metadata
}
```

### Critical rules

1. **Every mutation in `sidebar.containers[1].items` must be mirrored to `sidebarSyncState.items[iid].value`.** The library handles this.
2. **Never touch `encodedCKRecordFields`.** It's a binary plist containing CloudKit CKRecord state. Arc regenerates it when the record is next synced.
3. **For newly created items**, you can omit `encodedCKRecordFields` entirely in the sync mirror — just provide `{"value": {...}}`. Arc will generate it on next save.

## Tree navigation

To traverse a space's contents:

```
Space (in .spaces)
  └── Pinned Container (itemContainer)
       ├── Folder (list)
       │    ├── Tab
       │    └── Tab
       ├── Tab (loose top-level)
       └── SplitView
            ├── Tab
            └── Tab
  └── Unpinned Container (itemContainer)
       └── ... (Today / archived tabs)
```

Walk `parent.childrenIds` to enumerate children; each child's `parentID` points back.

## Invariants (validated by `ArcSidebar.validate()`)

1. Every `childrenIds[i]` must reference an existing item in `main`.
2. Every `parentID` must be `null` or reference an existing item.
3. (Weaker, not enforced) Every item except containers should have a non-null `parentID`.
4. (Not enforced) Tree should be acyclic — parentID chain terminates at a container.

## Known quirks

- `createdAt` uses Swift reference date (seconds since 2001-01-01 UTC), not Unix epoch. Convert: `time.time() - 978307200`.
- UUIDs are upper-case (`A1B2C3D4-...`), not lower-case.
- Arc's JSON uses space-around-colon style (`"key" : value`) unusual for JSON. Standard `": "` works fine for Arc's parser but the library re-inserts the space style for byte-level similarity to Arc's own output.
- `title` can be `null` on tabs — Arc falls back to `data.tab.savedTitle` or derives from URL.
- Dingtalk docs often have titles filled with invisible Unicode characters (U+2060 to U+2080 range). Detect with:
  ```python
  sum(1 for c in title if 0x2060 <= ord(c) < 0x2080) > 5
  ```
- Arc creates a "Recently recovered" folder automatically when it finds orphan items (items whose parent got removed but the item itself still exists). If one appears after an edit, your edit broke parent-child integrity.

## Related files (do NOT modify from this skill)

- `StorableArchiveItems.json` — archived (expired Today) tabs, references item IDs
- `StorableWindows.json` — current window state, open tabs
- `StorableSidebar.YYYY-MM-DD-HH-MM-SS-XXX.json` — Arc's own backup rotations
- `StorableHome.json` — home page config

## Related Arc-native mechanisms

- **iCloud sync**: Arc syncs sidebar state via CloudKit. When enabled, cloud state can overwrite local edits on Arc startup. Disable in Arc Settings if automation fights with sync.
- **Firebase sync**: A separate sync mechanism in `firebaseSyncState`, typically not active.
- **CloudKit CKRecord**: The binary blobs in `encodedCKRecordFields` are Apple's CloudKit record format. Decoding requires Apple's `bplist00` parser.
