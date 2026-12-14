"""判斷「現在真的便宜」：一律跟「平常價」比，不跟上一個價格比（2026-12-14 改）。

平常價＝這次變價之前、過去 30 天裡，這個商品大部分時間賣的價格（依停留時數取中位數）。
  偶爾漲一下或降一下都不會影響它，所以「先漲價、再降回原價」不會被當成降價。
上榜（現在真的便宜）：追蹤滿 min_history_days 天，而且比平常價便宜 deal_min_ratio 以上。
標籤：
- misprice 疑似標錯價：比平常價便宜一半以上（只要有 1 天紀錄就能判斷，比較快抓到）
- low      追蹤以來最低：比之前記到的最低價還低
- bigdrop  便宜 3 成以上
買不買建議（查價用）：low 追蹤以來最低｜cheap 比平常便宜｜normal 差不多｜pricey 比平常貴｜new 紀錄不夠
"""
from store import price_hours

TAG_WEIGHT = {"misprice": 3.0, "low": 2.0, "bigdrop": 1.5}


def median_price(hours):
    """{價格: 停留時數} 的加權中位數；剛好在中間時取較低者（保守，不誇大折扣）。"""
    total = sum(hours.values())
    acc = 0
    for p in sorted(hours):
        acc += hours[p]
        if acc * 2 >= total:
            return p
    return None


def assess(item, now, rules):
    """算出一個商品現在的平常價、最低、最高、折扣、標籤與買不買建議。價格太低或沒紀錄回傳 None。"""
    h = item.get("h", [])
    if not h:
        return None
    price, t_cur = h[-1][1], h[-1][0]
    if price < rules["min_price"]:
        return None
    look = now - rules["typical_lookback_days"] * 24
    before = price_hours(item, look, t_cur)          # 這次變價「之前」的價格紀錄
    window = price_hours(item, look, now + 1)        # 含現在
    days = (now - item.get("fs", now)) / 24
    hrs_before = sum(before.values())
    out = {"price": price, "since": t_cur, "days": round(days, 1),
           "low": min(window), "high": max(window), "typ": None,
           "pct": 0, "tags": [], "deal": False, "verdict": "new"}
    if hrs_before < rules["misprice_min_history_hours"]:
        return out
    typ = median_price(before)
    prev_low = min(before)
    pct = 1 - price / typ if typ else 0
    out.update(typ=typ, pct=round(pct * 100))
    enough = days >= rules["min_history_days"]
    if pct >= rules["misprice_ratio"]:
        out["tags"].append("misprice")
    if enough:
        if price < prev_low:
            out["tags"].append("low")
        if pct >= rules["bigdrop_ratio"]:
            out["tags"].append("bigdrop")
    out["tags"].sort(key=lambda t: -TAG_WEIGHT[t])
    # 上榜一定要比平常便宜 deal_min_ratio 以上；「追蹤以來最低」只低 1 塊錢不算
    out["deal"] = "misprice" in out["tags"] or (enough and pct >= rules["deal_min_ratio"])
    if not out["deal"]:
        out["tags"] = []
    if enough:
        if price <= prev_low and price < typ:
            out["verdict"] = "low"
        elif pct >= rules["cheap_verdict_ratio"]:
            out["verdict"] = "cheap"
        elif price >= typ * (1 + rules["pricey_verdict_ratio"]):
            out["verdict"] = "pricey"
        else:
            out["verdict"] = "normal"
    return out


def refresh_deals(st, now, rules, retention):
    """每輪重算「現在真的便宜」清單：價格還低、而且最近幾小時內確認過的才留著。
    價格漲回去、或太久沒看到，下一輪就自動消失。回傳新上榜幾件。"""
    old = st.get("deals", {})
    deals = {}
    for key, it in st["items"].items():
        if now - it.get("ls", -1e9) >= retention["drop_if_unseen_hours"]:
            continue
        a = assess(it, now, rules)
        if a and a["deal"]:
            deals[key] = {"t": a["since"], "price": a["price"], "ref": a["typ"], "tags": a["tags"],
                          "low": a["low"], "days": a["days"]}
    st["deals"] = deals
    return sum(1 for k in deals if k not in old)


def score(d, now):
    """排序分數：標籤＋折扣深度＋新鮮度（3 天內剛降的加分）。"""
    disc = 1 - d["price"] / d["ref"] if d["ref"] else 0
    tag = (max(TAG_WEIGHT[t] for t in d["tags"]) + 0.3 * (len(d["tags"]) - 1)) if d["tags"] else 0
    fresh = max(0.0, 1 - (now - d["t"]) / 72)
    return round(tag + disc * 5 + fresh, 3)
