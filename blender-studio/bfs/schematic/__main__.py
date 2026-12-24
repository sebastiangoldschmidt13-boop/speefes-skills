"""python -m bfs.schematic <command>

  catalog [--source DIR] [--write | --stdout]   read every schematic in place; --write saves library/schematics/catalog.json
                                                (refuses to overwrite); default prints a one-line-per-file summary
  pick [--min-blocks 200] [--source DIR]        name the smallest readable build with at least that many non-air blocks
"""

import argparse
import json
import sys

from . import catalog as cat


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m bfs.schematic", description="Read the owner's schematics (pure Python)")
    sub = p.add_subparsers(dest="command", required=True)
    c = sub.add_parser("catalog")
    c.add_argument("--source", default=cat.SOURCE_DIR)
    c.add_argument("--write", action="store_true")
    c.add_argument("--stdout", action="store_true")
    k = sub.add_parser("pick")
    k.add_argument("--source", default=cat.SOURCE_DIR)
    k.add_argument("--min-blocks", type=int, default=200)
    a = p.parse_args(argv)

    catalog = cat.build_catalog(a.source)
    if a.command == "pick":
        e = cat.pick_set_piece(catalog, a.min_blocks)
        print(json.dumps(e, indent=2, ensure_ascii=False) if e else "no readable build with that many blocks")
        return 0 if e else 1
    if a.write:
        print(cat.write_catalog(catalog))
    elif a.stdout:
        print(json.dumps(catalog, indent=2, ensure_ascii=False))
    for e in catalog["entries"]:
        print(f"{e['status'][:7]:8} {str(e.get('format')):14} {e.get('total_non_air')!s:>8}  {e['relative_path']}")
    print(f"{catalog['read_count']} read, {catalog['skipped_count']} skipped, {catalog['file_count']} files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
