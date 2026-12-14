#!/usr/bin/env python3
"""每小時執行一次：抓價格 → 更新歷史 → 判斷標籤 → 輸出 site/data/deals.json

用法：
  python scanner/scan.py                     # 用環境變數裡的 API 金鑰
  python scanner/scan.py --mock              # 沒有金鑰時，用示範資料跑
  python scanner/scan.py --mock --now-hour N # 指定時間（模擬用）
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from coupang_api import ApiError, BudgetExceeded, CoupangClient  # noqa: E402
from detect import evaluate, expire_deals, score, update_deal  # noqa: E402
from store import item_key, load_state, prune, record, save_state  # noqa: E402

ROOT = os.path.dirname(HERE)


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def local_keys():
    """在自己電腦跑時，沿用 J-agent/.env 的「Access Key」「Secret Key」（key 名含空格，不能改名）。
    GitHub 上跑時用 Secrets 傳進來的環境變數，不會讀這裡。"""
    ak, sk = os.environ.get("COUPANG_ACCESS_KEY"), os.environ.get("COUPANG_SECRET_KEY")
    if ak and sk:
        return ak, sk
    env = os.path.join(ROOT, "..", "..", ".env")
    if os.path.exists(env):
        for line in open(env, encoding="utf-8", errors="ignore"):
            if "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip().lower(), v.strip().strip('"').strip("'")
            if k == "access key":
                ak = ak or v
            elif k == "secret key":
                sk = sk or v
    return ak, sk


def collect(client, cfg, st):
    """依預算抓資料。回傳 [(product, 來源)]。"""
    src = cfg["sources"]
    out, errors = [], 0

    def run(label, fn, *args):
        nonlocal errors
        try:
            for p in fn(*args):
                out.append((p, label))
            return True
        except BudgetExceeded:
            return False
        except ApiError as e:
            errors += 1
            log("  !", e)
            return True

    if src.get("goldbox"):
        run("goldbox", client.goldbox)
    # 分類熱銷：每輪只掃 categories_per_run 個，輪流掃（熱銷榜變化慢，省下額度給關鍵字）
    cats = src.get("categories", [])
    per = src.get("categories_per_run") or len(cats)
    if cats:
        cur = st.get("cat_cursor", 0) % len(cats)
        done = 0
        for cid in (cats[cur:] + cats[:cur])[:per]:
            if not run(f"cat:{cid}", client.best_category, cid, src.get("category_limit", 100)):
                break
            done += 1
        st["cat_cursor"] = (cur + done) % len(cats)

    # 關鍵字：先重查目前上榜商品的來源關鍵字，再輪流掃其他的
    kws = src.get("keywords", [])
    priority = []
    for key in st["deals"]:
        for s in st["items"].get(key, {}).get("src", []):
            if s.startswith("kw:") and s[3:] not in priority:
                priority.append(s[3:])
    queue = list(priority)
    if kws:
        cur = st.get("kw_cursor", 0) % len(kws)
        rotated = kws[cur:] + kws[:cur]
        queue += [k for k in rotated if k not in priority]
    scanned_rotation = 0
    for kw in queue:
        if client.calls_left <= 0:
            break
        if not run(f"kw:{kw}", client.search, kw, src.get("keyword_limit", 10)):
            break
        if kw not in priority:
            scanned_rotation += 1
    if kws:
        st["kw_cursor"] = (st.get("kw_cursor", 0) + scanned_rotation) % len(kws)
    return out, errors


def history(it, now, hours=7 * 24):
    """近 7 天價格變動點，給前端畫走勢圖：[[幾小時前, 價格], ...]，最後一點是現在。"""
    pts, start = [], now - hours
    for t, p in it.get("h", []):
        if t < start:
            pts = [[hours, p]]
        else:
            pts.append([now - t, p])
    last_seen = it.get("ls", now)
    if pts:
        pts.append([max(0, now - last_seen), pts[-1][1]])
    return pts


def first_price(it, now):
    """24 小時內確認過、而且比現價低的新會員首購價；沒有就回 None。"""
    fp, fps = it.get("fp"), it.get("fps")
    if fp and fps is not None and now - fps <= 24 and it.get("h") and fp < it["h"][-1][1]:
        return fp
    return None


def card(key, it, now, cfg):
    """官方特價／最近降價共用的商品基本欄位。"""
    return {
        "g": group(it, cfg),
        "fp": first_price(it, now),
        "id": key,
        "name": it["n"],
        "image": it.get("img", ""),
        "url": it.get("url", ""),
        "category": it.get("cat", ""),
        "rocket": bool(it.get("r")),
        "price": it["h"][-1][1],
        "history": history(it, now),
    }


def recent_drops(st, now, cfg):
    """這一輪有看到、而且最近一次變價是降價的商品（還沒上三個主要標籤的）。
    跟「降價前的那個價格」比，降幅達門檻才列。不靠酷澎的劃線原價。"""
    rules = cfg["rules"]
    ratio = rules.get("recent_drop_ratio", 0.1)
    window = rules.get("recent_drop_window_hours", 48)
    out = []
    for key, it in st["items"].items():
        h = it.get("h", [])
        # 分類與關鍵字是輪流掃的，所以看「最近幾小時內有確認過價格」而不是只看這一輪
        if key in st["deals"] or now - it.get("ls", -1e9) > rules.get("recent_seen_hours", 4) or len(h) < 2:
            continue
        (t_prev, prev), (t_now, price) = h[-2], h[-1]
        if price < rules["min_price"] or now - t_now > window:
            continue
        if price <= prev * (1 - ratio):
            c = card(key, it, now, cfg)
            c.update({"prev_price": prev, "saved": prev - price,
                      "discount_pct": round((1 - price / prev) * 100),
                      "dropped_at": datetime.fromtimestamp(t_now * 3600, timezone.utc).isoformat()})
            out.append(c)
    out.sort(key=lambda x: (-x["discount_pct"], -x["saved"]))
    return out[: rules.get("recent_drop_max", 40)]


def group(it, cfg):
    """商品歸哪個分類（頁面分類按鈕用）：最近一次從哪個分類熱銷看到就歸哪類；
    只從關鍵字搜到的歸 keyword_group（3C 家電關鍵字＝家電數位）；只出現在金盒的歸「其他」。"""
    src = cfg["sources"]
    names = src.get("category_names", {})
    labels = it.get("src", [])
    for s in reversed(labels):
        if s.startswith("cat:") and s[4:] in names:
            return names[s[4:]]
    if any(s.startswith("kw:") for s in labels):
        return src.get("keyword_group", "其他")
    return "其他"


def priority_groups(cfg):
    """3C 家電相關的分類名（金盒與分類按鈕排前面）。"""
    src = cfg["sources"]
    names = src.get("category_names", {})
    return [names[str(c)] for c in src.get("priority_categories", []) if str(c) in names]


def group_list(st, now, cfg):
    """分類按鈕：3C 家電相關的排前面，其餘照商品數多到少。只算 7 天內還看得到的商品。"""
    cnt = {}
    for it in st["items"].values():
        if it.get("h") and now - it.get("ls", now) <= 7 * 24:
            g = group(it, cfg)
            cnt[g] = cnt.get(g, 0) + 1
    pri = priority_groups(cfg)
    order = sorted(cnt, key=lambda g: (g not in pri, pri.index(g) if g in pri else 0, g == "其他", -cnt[g]))
    return [{"name": g, "count": cnt[g]} for g in order]


def goldbox_now(st, now, cfg):
    """這一輪酷澎官方每日特價（金盒）裡的商品。3C 家電（也出現在 3C 分類／關鍵字的）排前面，
    其餘照酷澎給的排名。若比我們記到的上一個價格便宜，順便標出降了多少。"""
    pri = set(priority_groups(cfg))
    out = []
    for key, rank in st.get("goldbox_now", []):
        it = st["items"].get(key)
        if not it or it.get("ls") != now:
            continue
        c = card(key, it, now, cfg)
        c["rank"] = rank
        c["c3"] = c["g"] in pri
        h = it["h"]
        if len(h) >= 2 and h[-1][1] < h[-2][1]:
            c["prev_price"] = h[-2][1]
            c["discount_pct"] = round((1 - h[-1][1] / h[-2][1]) * 100)
        out.append(c)
    out.sort(key=lambda x: (not x["c3"], x["rank"]))
    return out


def price_check(st, now, cfg):
    """查價用：每個追蹤中的商品，給 30 天最低／平常價／最高與「買不買」建議。
    v（建議）：new 紀錄不夠｜low 30天最低｜cheap 比平常便宜｜normal 差不多｜pricey 比平常貴"""
    from detect import typical_price
    from store import price_hours
    rules = cfg["rules"]
    out = []
    for key, it in st["items"].items():
        h = it.get("h", [])
        ls = it.get("ls", now)
        if not h or now - ls > 7 * 24:
            continue
        p = h[-1][1]
        if p < rules["min_price"]:
            continue
        hrs30 = price_hours(it, now - 30 * 24, now + 1)
        low, high = min(hrs30), max(hrs30)
        typ = typical_price(it, now - 7 * 24, now + 1) or p
        days = (now - it.get("fs", now)) / 24
        if days < 3:
            v = "new"
        elif p <= low and low < high:
            v = "low"
        elif p <= typ * 0.95:
            v = "cheap"
        elif p >= typ * 1.10:
            v = "pricey"
        else:
            v = "normal"
        out.append({
            "id": key, "n": it["n"], "g": group(it, cfg), "img": it.get("img", ""), "url": it.get("url", ""),
            "r": 1 if it.get("r") else 0, "p": p, "low": low, "typ": typ, "high": high,
            "d": round(days, 1), "seen": now - ls, "v": v, "fp": first_price(it, now),
            "h": history(it, now, 30 * 24),
        })
    out.sort(key=lambda x: x["n"])
    return {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "count": len(out), "items": out}


def build_output(st, now, demo, cfg):
    deals = []
    for key, d in st["deals"].items():
        it = st["items"][key]
        deals.append({
            "id": key,
            "name": it["n"],
            "image": it.get("img", ""),
            "url": it.get("url", ""),
            "category": it.get("cat", ""),
            "g": group(it, cfg),
            "rocket": bool(it.get("r")),
            "price": d["price"],
            "ref_price": d["ref"],
            "saved": d["ref"] - d["price"],
            "discount_pct": round((1 - d["price"] / d["ref"]) * 100) if d["ref"] else 0,
            "tags": d["tags"],
            "found_at": datetime.fromtimestamp(d["t"] * 3600, timezone.utc).isoformat(),
            "expires_at": datetime.fromtimestamp(
                (d["t"] + cfg["retention"]["deal_max_hours"]) * 3600, timezone.utc).isoformat(),
            "score": score(d, now),
            "fp": first_price(it, now),
            "history": history(it, now),
        })
    deals.sort(key=lambda x: -x["score"])
    return {
        "generated_at": datetime.fromtimestamp(now * 3600, timezone.utc).isoformat()
        if demo else datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "demo": demo,
        "tracked": len(st["items"]),
        "deals": deals,
        "groups": group_list(st, now, cfg),
        "recent_drops": recent_drops(st, now, cfg),
        "goldbox": goldbox_now(st, now, cfg) if cfg["sources"].get("goldbox") else [],
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=os.path.join(HERE, "config.json"))
    ap.add_argument("--state", default=os.path.join(ROOT, "state", "state.json.gz"))
    ap.add_argument("--out", default=os.path.join(ROOT, "site", "data", "deals.json"))
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--now-hour", type=int)
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--max-calls", type=int, help="這次最多呼叫幾次 API（測試用，避免超過每小時上限）")
    a = ap.parse_args(argv)

    with open(a.config, encoding="utf-8") as f:
        cfg = json.load(f)
    now = a.now_hour if a.now_hour is not None else int(time.time() // 3600)
    st = load_state(a.state)

    if a.max_calls:
        cfg["budget"]["max_calls_per_run"] = min(a.max_calls, cfg["budget"]["max_calls_per_run"])
    if a.mock:
        from mock_api import MockClient
        client = MockClient(now, cfg["budget"]["max_calls_per_run"])
    else:
        client = CoupangClient(*local_keys(), cfg["api"], cfg["budget"])

    products, errors = collect(client, cfg, st)
    if not products and errors:
        log("全部請求都失敗，這次不更新狀態。")
        return 1

    rules = cfg["rules"]
    seen = set()
    new_flags = 0
    gold = []
    for p, label in products:
        try:
            price = int(float(p.get("productPrice") or 0))
        except (TypeError, ValueError):
            continue
        if price <= 0 or not p.get("productId"):
            continue
        key = item_key(p)
        it = st["items"].setdefault(key, {})
        it["n"] = p.get("productName", "")
        it["img"] = p.get("productImage", "")
        it["url"] = p.get("productUrl", "")
        it["cat"] = p.get("categoryName", "")
        it["r"] = 1 if p.get("isRocket") else 0
        # 新會員首購價：只有搜尋結果有這欄；比現價低才記，搜尋看到但沒比較低就清掉
        if "firstPurchasePrice" in p:
            try:
                fp = int(float(p.get("firstPurchasePrice") or 0))
            except (TypeError, ValueError):
                fp = 0
            if 0 < fp < int(float(p.get("productPrice") or 0)):
                it["fp"], it["fps"] = fp, now
            else:
                it.pop("fp", None); it.pop("fps", None)
        srcs = it.setdefault("src", [])
        if label not in srcs:
            srcs.append(label)
            del srcs[:-5]
        if label == "goldbox" and all(k != key for k, _ in gold):
            gold.append([key, int(p.get("rank") or len(gold) + 1)])
        if key in seen:          # 同一輪多個來源重複出現
            continue
        seen.add(key)
        prev_price, prev_seen = record(it, now, price)
        tags, ref = evaluate(it, now, price, prev_price, prev_seen, rules)
        if tags and key not in st["deals"]:
            new_flags += 1
        update_deal(st, key, it, now, price, tags, ref)

    if gold:                     # 金盒這輪沒抓到（失敗）就沿用上一輪的清單
        st["goldbox_now"] = gold
    ret = cfg["retention"]
    expire_deals(st, now, ret)
    prune(st, now, rules["low_lookback_days"] * 24 + 1, ret["forget_item_after_days"] * 24)
    st["last_run"] = now
    save_state(st, a.state)

    out = build_output(st, now, a.mock, cfg)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    # 查價資料另存一個檔（較大，頁面要搜尋時才載入）
    with open(os.path.join(os.path.dirname(os.path.abspath(a.out)), "items.json"), "w", encoding="utf-8") as f:
        json.dump(price_check(st, now, cfg), f, ensure_ascii=False, separators=(",", ":"))
    if not a.quiet:
        log(f"API 呼叫 {client.calls} 次｜看到 {len(seen)} 個商品｜追蹤 {len(st['items'])} 個｜"
            f"新上榜 {new_flags}｜目前上榜 {len(st['deals'])}｜錯誤 {errors}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
