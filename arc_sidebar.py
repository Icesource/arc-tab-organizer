"""
Arc Sidebar reader/writer library.

Parses and mutates ~/Library/Application Support/Arc/StorableSidebar.json safely.

Usage:
    from arc_sidebar import ArcSidebar
    s = ArcSidebar().load()
    print(s.summary())
    s.delete_duplicate_tabs()
    s.rename_item(some_id, "new title")
    s.save()

IMPORTANT: Always quit Arc before saving. See SKILL.md safety protocol.
"""
import json
import os
import re
import time
import uuid
from collections import OrderedDict, defaultdict
from typing import Optional, Tuple, List
from urllib.parse import urlparse, parse_qsl, urlunparse

DEFAULT_PATH = os.path.expanduser("~/Library/Application Support/Arc/StorableSidebar.json")

# Swift reference date is 2001-01-01 UTC. Subtract from time.time() to get Swift timestamps.
SWIFT_EPOCH_OFFSET = 978307200.0

# Query params stripped during URL normalization (tracking/session params)
TRACKING_PARAM_PREFIXES = ('spm', 'scm', 'utm', '_t', 'sid', 'referer', 'from', 'source')


def parse_alt(lst):
    """Parse alternating [id, dict, id, dict, ...] list into an OrderedDict preserving order."""
    out = OrderedDict()
    i = 0
    while i < len(lst):
        if isinstance(lst[i], str) and i + 1 < len(lst) and isinstance(lst[i + 1], dict):
            out[lst[i]] = lst[i + 1]
            i += 2
        else:
            i += 1
    return out


def ser_alt(od):
    """Serialize an OrderedDict back to an alternating [id, dict, id, dict, ...] list."""
    out = []
    for k, v in od.items():
        out.append(k)
        out.append(v)
    return out


def normalize_url(u):
    """Normalize URL for deduplication: strip tracking params, lowercase host, drop trailing slash."""
    if not u:
        return u
    try:
        p = urlparse(u)
        qs = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
              if not any(k.startswith(pref) for pref in TRACKING_PARAM_PREFIXES)]
        qs.sort()
        new_q = '&'.join(f"{k}={v}" for k, v in qs)
        return urlunparse((p.scheme, p.netloc.lower(), p.path.rstrip('/'), '', new_q, ''))
    except Exception:
        return u


class ArcSidebar:
    """
    Load, mutate, save Arc's sidebar state.

    Mutations always keep sidebarSyncState.items in sync with sidebar.containers[1].items.
    encodedCKRecordFields binary plists are never touched — Arc regenerates them.
    """

    def __init__(self, path: str = DEFAULT_PATH):
        self.path = path
        self.data = None
        self.main = None          # OrderedDict[item_id -> item dict]
        self.spaces = None        # OrderedDict[space_id -> space dict]
        self.sync = None          # OrderedDict[item_id -> {value, encodedCKRecordFields}]
        self.sync_spaces = None   # OrderedDict[space_id -> {value, encodedCKRecordFields}]

    # ---------------- IO ----------------

    def load(self):
        with open(self.path) as f:
            self.data = json.load(f)
        self.main = parse_alt(self.data['sidebar']['containers'][1]['items'])
        self.spaces = parse_alt(self.data['sidebar']['containers'][1]['spaces'])
        self.sync = parse_alt(self.data['sidebarSyncState']['items'])
        self.sync_spaces = parse_alt(self.data['sidebarSyncState']['spaceModels'])
        return self

    def save(self):
        """Validate and write atomically. Raises ValueError if validation fails."""
        errors = self.validate()
        if errors:
            raise ValueError(f"Validation failed: {len(errors)} errors. First: {errors[0]}")
        self.data['sidebar']['containers'][1]['items'] = ser_alt(self.main)
        self.data['sidebar']['containers'][1]['spaces'] = ser_alt(self.spaces)
        self.data['sidebarSyncState']['items'] = ser_alt(self.sync)
        self.data['sidebarSyncState']['spaceModels'] = ser_alt(self.sync_spaces)
        text = json.dumps(self.data, indent=2, ensure_ascii=False)
        # Match Arc's Swift-style " : " around dict keys
        text = re.sub(r'^(\s*)"([^"]*)": ', r'\1"\2" : ', text, flags=re.MULTILINE)
        tmp = self.path + '.tmp'
        with open(tmp, 'w') as f:
            f.write(text)
        os.replace(tmp, self.path)
        return os.path.getsize(self.path)

    # ---------------- Classification ----------------

    @staticmethod
    def is_tab(it):
        return isinstance(it, dict) and 'tab' in (it.get('data') or {})

    @staticmethod
    def is_folder(it):
        return isinstance(it, dict) and 'list' in (it.get('data') or {})

    @staticmethod
    def is_container(it):
        return isinstance(it, dict) and 'itemContainer' in (it.get('data') or {})

    @staticmethod
    def is_splitview(it):
        return isinstance(it, dict) and 'splitView' in (it.get('data') or {})

    @staticmethod
    def tab_url(it):
        t = (it.get('data') or {}).get('tab') or {}
        return (t.get('savedURL') or t.get('currentURL') or '') or ''

    # ---------------- Lookups ----------------

    def space_by_title(self, title) -> Tuple[Optional[str], Optional[dict]]:
        for sid, sp in self.spaces.items():
            if sp.get('title') == title:
                return sid, sp
        return None, None

    def _resolve_space(self, space_id_or_title):
        if space_id_or_title in self.spaces:
            return space_id_or_title, self.spaces[space_id_or_title]
        return self.space_by_title(space_id_or_title)

    def get_pinned_container(self, space_id_or_title) -> Optional[str]:
        _, sp = self._resolve_space(space_id_or_title)
        if not sp:
            return None
        cids = sp.get('containerIDs') or []
        for i in range(0, len(cids) - 1, 2):
            if cids[i] == 'pinned':
                return cids[i + 1]
        return None

    def get_unpinned_container(self, space_id_or_title) -> Optional[str]:
        _, sp = self._resolve_space(space_id_or_title)
        if not sp:
            return None
        cids = sp.get('containerIDs') or []
        for i in range(0, len(cids) - 1, 2):
            if cids[i] == 'unpinned':
                return cids[i + 1]
        return None

    def find_folder_in_container(self, container_id, title) -> Optional[str]:
        """Find a folder directly under this container with the given title."""
        if container_id not in self.main:
            return None
        for k in self.main[container_id].get('childrenIds') or []:
            it = self.main.get(k)
            if it and self.is_folder(it) and it.get('title') == title:
                return k
        return None

    def find_tab_by_url(self, url, normalized=True) -> Optional[str]:
        target = normalize_url(url) if normalized else url
        for iid, it in self.main.items():
            if self.is_tab(it):
                u = self.tab_url(it)
                if (normalize_url(u) if normalized else u) == target:
                    return iid
        return None

    def find_space_containing(self, item_id) -> Optional[str]:
        """Walk parentID chain to find which space an item belongs to."""
        cur = item_id
        seen = set()
        while cur and cur not in seen:
            seen.add(cur)
            it = self.main.get(cur)
            if not it:
                return None
            if self.is_container(it):
                ct = it['data']['itemContainer'].get('containerType') or {}
                sid = (ct.get('spaceItems') or {}).get('_0')
                return sid
            cur = it.get('parentID')
        return None

    def _template_device(self) -> str:
        for it in self.main.values():
            if it.get('originatingDevice'):
                return it['originatingDevice']
        return ''

    # ---------------- Sync mirror helpers ----------------

    def _sync_value(self, iid):
        if iid in self.sync and isinstance(self.sync[iid].get('value'), dict):
            return self.sync[iid]['value']
        return None

    # ---------------- Primitive mutations ----------------

    def _rm_from_parent_children(self, iid):
        if iid not in self.main:
            return
        pid = self.main[iid].get('parentID')
        if pid and pid in self.main:
            ks = self.main[pid].get('childrenIds') or []
            if iid in ks:
                ks.remove(iid)
        sv = self._sync_value(pid) if pid else None
        if sv:
            ks = sv.get('childrenIds') or []
            if iid in ks:
                ks.remove(iid)

    def _set_parent(self, iid, new_pid):
        if iid in self.main:
            self.main[iid]['parentID'] = new_pid
        sv = self._sync_value(iid)
        if sv:
            sv['parentID'] = new_pid

    def _append_child(self, pid, iid):
        if pid in self.main:
            ks = self.main[pid].setdefault('childrenIds', [])
            if iid not in ks:
                ks.append(iid)
        sv = self._sync_value(pid)
        if sv:
            ks = sv.setdefault('childrenIds', [])
            if iid not in ks:
                ks.append(iid)

    # ---------------- Public mutations ----------------

    def delete_item(self, iid):
        """Delete a single item (tab, folder, etc.). If it's a folder, its children become orphans — call recursively first if needed."""
        self._rm_from_parent_children(iid)
        self.main.pop(iid, None)
        self.sync.pop(iid, None)

    def delete_item_recursive(self, iid):
        """Delete an item and all its descendants."""
        if iid not in self.main:
            return
        for child in list(self.main[iid].get('childrenIds') or []):
            self.delete_item_recursive(child)
        self.delete_item(iid)

    def move_item(self, iid, new_parent_id):
        """Move an item to a new parent (folder or container)."""
        self._rm_from_parent_children(iid)
        self._set_parent(iid, new_parent_id)
        self._append_child(new_parent_id, iid)

    def rename_item(self, iid, new_title):
        """Rename a tab, folder, or any item."""
        if iid in self.main:
            self.main[iid]['title'] = new_title
        sv = self._sync_value(iid)
        if sv:
            sv['title'] = new_title

    def rename_space(self, sid, new_title):
        if sid in self.spaces:
            self.spaces[sid]['title'] = new_title
        if sid in self.sync_spaces and isinstance(self.sync_spaces[sid].get('value'), dict):
            self.sync_spaces[sid]['value']['title'] = new_title

    def delete_space(self, sid):
        """Delete a space from the spaces list. Caller must move children elsewhere first."""
        self.spaces.pop(sid, None)
        self.sync_spaces.pop(sid, None)

    def create_folder(self, parent_id, title) -> str:
        """Create a new folder under parent_id. Returns the new folder's UUID."""
        fid = str(uuid.uuid4()).upper()
        now = time.time() - SWIFT_EPOCH_OFFSET
        item = {
            "title": title,
            "createdAt": now,
            "id": fid,
            "isUnread": False,
            "parentID": parent_id,
            "data": {"list": {}},
            "childrenIds": [],
            "originatingDevice": self._template_device(),
        }
        self.main[fid] = item
        self.sync[fid] = {"value": json.loads(json.dumps(item))}
        self._append_child(parent_id, fid)
        return fid

    def ensure_folder(self, container_id, title) -> str:
        """Find or create a folder with this title directly under this container."""
        existing = self.find_folder_in_container(container_id, title)
        if existing:
            return existing
        return self.create_folder(container_id, title)

    # ---------------- Bulk operations ----------------

    def delete_duplicate_tabs(self) -> int:
        """Delete tabs with duplicate normalized URLs, keeping the first occurrence. Returns deletion count."""
        by_url = defaultdict(list)
        for iid, it in self.main.items():
            if self.is_tab(it):
                url = self.tab_url(it)
                by_url[normalize_url(url)].append(iid)
        deleted = 0
        for u, ids in by_url.items():
            if len(ids) > 1:
                for x in ids[1:]:
                    self.delete_item(x)
                    deleted += 1
        return deleted

    def delete_empty_folders(self) -> int:
        """Delete folders with no children. Returns deletion count."""
        deleted = 0
        for iid in list(self.main.keys()):
            it = self.main.get(iid)
            if it and self.is_folder(it) and not it.get('childrenIds'):
                self.delete_item(iid)
                deleted += 1
        return deleted

    def apply_title_rules(self, rules: List[Tuple[str, str]]) -> int:
        """
        Apply URL-pattern -> new title rules to all tabs.
        rules: list of (url_regex, new_title) tuples.
        Returns rename count.
        """
        renamed = 0
        for iid, it in list(self.main.items()):
            if not self.is_tab(it):
                continue
            url = self.tab_url(it)
            for pattern, new_title in rules:
                if re.search(pattern, url):
                    self.rename_item(iid, new_title)
                    renamed += 1
                    break
        return renamed

    def apply_move_rules(self, rules: List[Tuple[str, str, str]]) -> int:
        """
        Move loose tabs into folders by URL pattern.
        rules: list of (url_regex, space_title, target_folder_title) tuples.
        Only moves tabs whose parent is a pinned container (not already in a folder).
        Creates target folders if they don't exist.
        Returns move count.
        """
        # Map pinned container id -> space title
        pinned_to_space = {}
        for sid, sp in self.spaces.items():
            pc = self.get_pinned_container(sid)
            if pc:
                pinned_to_space[pc] = sp.get('title')

        moves = 0
        for iid, it in list(self.main.items()):
            if not self.is_tab(it):
                continue
            pid = it.get('parentID')
            if not pid or pid not in self.main:
                continue
            parent = self.main[pid]
            if 'itemContainer' not in (parent.get('data') or {}):
                continue  # already in a folder
            cur_space = pinned_to_space.get(pid)
            if not cur_space:
                continue
            url = self.tab_url(it)
            for pattern, rspace, folder in rules:
                if rspace != cur_space:
                    continue
                if re.search(pattern, url):
                    pc = self.get_pinned_container(rspace)
                    if pc:
                        target = self.ensure_folder(pc, folder)
                        if target != iid:
                            self.move_item(iid, target)
                            moves += 1
                    break
        return moves

    # ---------------- Validation ----------------

    def validate(self) -> List[str]:
        """Check invariants: every childrenId must exist, every parentID must be null or exist."""
        errors = []
        for iid, it in self.main.items():
            for c in (it.get('childrenIds') or []):
                if c not in self.main:
                    errors.append(f"dangling child {c[:8]} in {iid[:8]} ({it.get('title')!r})")
            pid = it.get('parentID')
            if pid and pid not in self.main:
                errors.append(f"dangling parent {pid[:8]} for {iid[:8]} ({it.get('title')!r})")
        return errors

    # ---------------- Reporting ----------------

    def summary(self) -> str:
        lines = [f"Spaces: {len(self.spaces)}  Total items: {len(self.main)}"]
        for sid, sp in self.spaces.items():
            pc = self.get_pinned_container(sid)
            count = len(self.main.get(pc, {}).get('childrenIds') or []) if pc else 0
            lines.append(f"  {sp.get('title', '(untitled)'):20s} pinned top-level: {count}")
        return "\n".join(lines)

    def render_tree(self, space_title: Optional[str] = None) -> str:
        """Render one space or all spaces as an ASCII tree."""
        lines = []
        for sid, sp in self.spaces.items():
            name = sp.get('title')
            if space_title and name != space_title:
                continue
            lines.append(f"╔═ {name}")
            pc = self.get_pinned_container(sid)
            if pc and pc in self.main:
                lines.extend(self._render_children(pc, 1))
        return "\n".join(lines)

    def _render_children(self, parent_id, depth):
        lines = []
        indent = '  ' * depth
        for k in self.main.get(parent_id, {}).get('childrenIds') or []:
            it = self.main.get(k)
            if not it:
                continue
            if self.is_tab(it):
                title = (it.get('title') or '')[:55]
                url = self.tab_url(it)[:70]
                lines.append(f"{indent}• {title}  {url}")
            elif self.is_folder(it):
                n = len(it.get('childrenIds') or [])
                lines.append(f"{indent}📁 {it.get('title')!r} ({n})")
                lines.extend(self._render_children(k, depth + 1))
            elif self.is_splitview(it):
                lines.append(f"{indent}⊞ splitView ({len(it.get('childrenIds') or [])})")
                lines.extend(self._render_children(k, depth + 1))
        return lines

    def stats(self) -> dict:
        """Return counts by kind and top-N duplicate URLs."""
        kinds = defaultdict(int)
        by_url = defaultdict(int)
        for it in self.main.values():
            data = it.get('data') or {}
            if data:
                kinds[list(data.keys())[0]] += 1
            if self.is_tab(it):
                by_url[normalize_url(self.tab_url(it))] += 1
        dupes = {u: n for u, n in by_url.items() if n > 1}
        return {
            'spaces': len(self.spaces),
            'items': len(self.main),
            'kinds': dict(kinds),
            'duplicate_url_groups': len(dupes),
            'removable_dupes': sum(n - 1 for n in dupes.values()),
        }
