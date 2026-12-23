"""Shows what the parser extracts from each sample (no database).   python tests/dump_samples.py [substring]"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engine import PARSERS, detect_type
root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "samples")
flt = sys.argv[1] if len(sys.argv) > 1 else ""
for d, _, fs in sorted(os.walk(root)):
    for fn in sorted(fs):
        p = os.path.join(d, fn); rel = os.path.relpath(p, root)
        if flt not in rel: continue
        print(f"\n=== {rel}")
        k = detect_type(p, fn) if os.path.getsize(p) else None
        if not k: print("  REJECTED at upload"); continue
        try:
            n = 0
            for ds in PARSERS[k](p, fn):
                rows = list(ds["rows"]); n += 1
                cols = list(dict.fromkeys(l for r in rows for l, _ in r["pairs"]))
                print(f"  [{ds['name']}] {len(rows)} rows, cols={cols}")
                for r in rows[:2]: print("     ", [v for _, v in r["pairs"]])
            if n == 0: print("  (no datasets)")
        except Exception as e:
            print(f"  ERROR: {type(e).__name__}: {e}")
