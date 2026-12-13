#!/usr/bin/env python3
"""用示範資料連跑 N 小時，檢查三種標籤是否正常出現。

  python scanner/simulate.py --hours 400
"""
import argparse
import json
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import scan  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=int, default=400)
    ap.add_argument("--out", default=os.path.join(scan.ROOT, "site", "data", "deals.json"))
    ap.add_argument("--snapshot", help="另存上榜最熱鬧的那一小時結果（做預覽用）")
    a = ap.parse_args()

    start = int(time.time() // 3600) - a.hours
    state = os.path.join(tempfile.mkdtemp(), "state.json.gz")
    first_seen = {}
    counts = {"misprice": 0, "low": 0, "bigdrop": 0}
    max_live = 0
    best, best_rank = None, (-1, -1)
    for h in range(start, start + a.hours):
        scan.main(["--mock", "--now-hour", str(h), "--state", state, "--out", a.out, "--quiet"])
        with open(a.out, encoding="utf-8") as f:
            out = json.load(f)
        max_live = max(max_live, len(out["deals"]))
        rank = (len({t for d in out["deals"] for t in d["tags"]}), len(out["deals"]))
        if rank >= best_rank:
            best, best_rank = out, rank
        for d in out["deals"]:
            k = (d["id"], d["found_at"])
            if k not in first_seen:
                first_seen[k] = d
                for t in d["tags"]:
                    counts[t] += 1
    print(f"模擬 {a.hours} 小時｜追蹤 {out['tracked']} 個商品｜共上榜 {len(first_seen)} 次｜"
          f"同時最多 {max_live} 個｜標籤次數 {counts}｜最後一小時上榜 {len(out['deals'])} 個")
    if a.snapshot:
        with open(a.snapshot, "w", encoding="utf-8") as f:
            json.dump(best, f, ensure_ascii=False, indent=1)
    for d in out["deals"][:8]:
        print(f"  {d['tags']} {d['name']} ${d['price']} (近期 ${d['ref_price']}, -{d['discount_pct']}%)")


if __name__ == "__main__":
    main()
