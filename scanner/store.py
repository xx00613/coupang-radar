"""價格歷史儲存。

每個「商品＋規格」只存價格變動點 [小時, 價格]，30 天內的資料量很小，
整份狀態用 gzip JSON 存成一個檔案。時間單位一律是 epoch 小時（int）。
"""
import gzip
import hashlib
import json
import os

STATE_VERSION = 1


def item_key(product):
    """商品 ID + 規格。API 沒給規格欄位，規格通常寫在商品名稱裡，所以用名稱雜湊區分。"""
    pid = str(product.get("productId", ""))
    vid = product.get("vendorItemId") or product.get("itemId")
    if vid:
        return f"{pid}:{vid}"
    name = (product.get("productName") or "").strip()
    return f"{pid}:{hashlib.sha1(name.encode()).hexdigest()[:8]}"


def load_state(path):
    if path and os.path.exists(path) and os.path.getsize(path) > 0:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            st = json.load(f)
        if st.get("version") == STATE_VERSION:
            return st
    return {"version": STATE_VERSION, "items": {}, "deals": {}, "kw_cursor": 0, "last_run": None}


def save_state(st, path):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


def record(item, now, price):
    """寫入一筆觀測。回傳寫入前的 (上次價格, 上次看到的小時)。"""
    h = item.setdefault("h", [])
    prev_price = h[-1][1] if h else None
    prev_seen = item.get("ls")
    if not h or h[-1][1] != price:
        if h and h[-1][0] == now:          # 同一小時重跑：覆蓋
            h[-1][1] = price
            if len(h) >= 2 and h[-2][1] == price:
                h.pop()
        else:
            h.append([now, price])
    item.setdefault("fs", now)
    item["ls"] = now
    return prev_price, prev_seen


def prune(st, now, lookback_hours, forget_hours):
    cutoff = now - lookback_hours
    for key in list(st["items"]):
        it = st["items"][key]
        if now - it.get("ls", now) > forget_hours:
            del st["items"][key]
            continue
        h = it["h"]
        # 保留 cutoff 之前最後一個點（把時間截到 cutoff），讓區間計算仍正確
        i = 0
        while i + 1 < len(h) and h[i + 1][0] <= cutoff:
            i += 1
        if i:
            del h[:i]
        if h and h[0][0] < cutoff:
            h[0][0] = cutoff


def price_hours(item, start, end):
    """[start, end) 期間內每個價格持續幾小時。只算有看到商品的時段（到 last_seen 為止）。"""
    h = item.get("h", [])
    stop = min(end, item.get("ls", end) + 1)
    out = {}
    for i, (t, p) in enumerate(h):
        seg_end = h[i + 1][0] if i + 1 < len(h) else stop
        a, b = max(t, start), min(seg_end, stop)
        if b > a:
            out[p] = out.get(p, 0) + (b - a)
    return out
