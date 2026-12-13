"""三種標籤判斷與上榜清單維護。

- misprice 疑似標錯價：和約 1 小時前的價格比，突然砍半以上
- low      歷史新低  ：比近 30 天最低價還低（需累積 7 天以上歷史）
- bigdrop  大降價    ：比近 7 天常見價（停留時數最多的價格）低 4 成以上（需 7 天歷史）
"""
from store import price_hours

TAG_WEIGHT = {"misprice": 3.0, "low": 2.0, "bigdrop": 1.5}


def typical_price(item, start, end):
    hours = price_hours(item, start, end)
    if not hours:
        return None
    # 停留最久的價格；同分時取較低者（比較保守，不會誇大折扣）
    return min(hours, key=lambda p: (-hours[p], p))


def evaluate(item, now, price, prev_price, prev_seen, rules):
    """回傳 (tags, 參考價) 或 ([], None)。"""
    if price < rules["min_price"]:
        return [], None
    tags, refs = [], []

    if (prev_price and prev_seen is not None
            and now - prev_seen <= rules["misprice_window_hours"]
            and price <= prev_price * (1 - rules["misprice_drop_ratio"])):
        tags.append("misprice")
        refs.append(prev_price)

    age = now - item.get("fs", now)
    if age >= rules["history_required_days"] * 24:
        low_hours = price_hours(item, now - rules["low_lookback_days"] * 24, now)
        if low_hours:
            low30 = min(low_hours)
            if price < low30 * (1 - rules["low_min_margin"]):
                tags.append("low")
                refs.append(typical_price(item, now - 7 * 24, now) or low30)
        typ = typical_price(item, now - rules["bigdrop_lookback_days"] * 24, now)
        if typ and price <= typ * (1 - rules["bigdrop_ratio"]):
            tags.append("bigdrop")
            refs.append(typ)

    if not tags:
        return [], None
    return tags, max(refs)


def update_deal(st, key, item, now, price, tags, ref):
    deals = st["deals"]
    d = deals.get(key)
    if d:
        if price > d["price"]:                      # 價格回升 → 下架
            del deals[key]
            item["x"] = None
            return
        if tags:
            d["tags"] = sorted(set(d["tags"]) | set(tags), key=lambda t: -TAG_WEIGHT[t])
            d["ref"] = max(d["ref"], ref)
        d["price"] = price
        return
    if not tags:
        return
    # 24 小時到期後，同價位不再重複上榜，要再跌才算
    if item.get("x") is not None and price >= item["x"]:
        return
    deals[key] = {"t": now, "price": price, "ref": ref,
                  "tags": sorted(tags, key=lambda t: -TAG_WEIGHT[t])}


def expire_deals(st, now, retention):
    for key in list(st["deals"]):
        d = st["deals"][key]
        it = st["items"].get(key)
        if it is None:
            del st["deals"][key]
            continue
        if now - d["t"] >= retention["deal_max_hours"]:
            it["x"] = d["price"]
            del st["deals"][key]
        elif now - it.get("ls", now) >= retention["drop_if_unseen_hours"]:
            del st["deals"][key]


def score(d, now):
    disc = 1 - d["price"] / d["ref"] if d["ref"] else 0
    tag = max(TAG_WEIGHT[t] for t in d["tags"]) + 0.3 * (len(d["tags"]) - 1)
    fresh = max(0.0, 1 - (now - d["t"]) / 24)
    return round(tag + disc * 5 + fresh, 3)
