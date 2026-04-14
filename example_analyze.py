#!/usr/bin/env python3
"""
Dry-run analyzer. Prints current Arc sidebar state — spaces, folders, tabs,
duplicates, empty folders, domain distribution.

Usage:
    python3 example_analyze.py [space_name]

If a space name is given, renders only that space's tree. Otherwise summary of all.

Read-only. Does NOT modify Arc's state.
"""
import os
import sys
from collections import Counter
from urllib.parse import urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from arc_sidebar import ArcSidebar, normalize_url


def main():
    s = ArcSidebar().load()

    print("=" * 70)
    print("ARC SIDEBAR ANALYSIS")
    print("=" * 70)
    print(s.summary())
    print()

    stats = s.stats()
    print(f"Item kinds: {stats['kinds']}")
    print(f"Duplicate URL groups: {stats['duplicate_url_groups']}")
    print(f"Removable dupes: {stats['removable_dupes']}")
    print()

    # Empty folders
    empty = [(iid, it.get('title')) for iid, it in s.main.items()
             if s.is_folder(it) and not it.get('childrenIds')]
    print(f"Empty folders: {len(empty)}")
    for iid, title in empty:
        print(f"  📁 {title!r}  (id={iid[:8]})")
    print()

    # Top domains
    doms = Counter()
    for it in s.main.values():
        if s.is_tab(it):
            try:
                doms[urlparse(s.tab_url(it)).netloc] += 1
            except Exception:
                pass
    print("Top 15 domains:")
    for dom, n in doms.most_common(15):
        print(f"  {n:3d}  {dom}")
    print()

    # Tree render
    if len(sys.argv) > 1:
        print(f"=== tree: {sys.argv[1]} ===")
        print(s.render_tree(sys.argv[1]))
    else:
        print("=== tree (all spaces) ===")
        print(s.render_tree())


if __name__ == '__main__':
    main()
