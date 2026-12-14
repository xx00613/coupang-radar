#!/usr/bin/env python3
"""把一份 deals.json 內嵌進 index.html，產生可直接打開的單檔預覽 preview.html。

  python scanner/build_preview.py snapshot.json preview.html
"""
import json
import sys
from datetime import datetime, timezone

src, dst = sys.argv[1], sys.argv[2]
data = json.load(open(src, encoding="utf-8"))
# 把時間平移到「現在」，預覽時的「幾小時前」才合理
shift = datetime.now(timezone.utc) - datetime.fromisoformat(data["generated_at"])
for d in data["deals"]:
    for k in ("found_at", "expires_at"):
        d[k] = (datetime.fromisoformat(d[k]) + shift).isoformat()
data["generated_at"] = datetime.now(timezone.utc).isoformat()
html = open("site/index.html", encoding="utf-8").read()
import os
inject = "<script>window.__DEALS__=" + json.dumps(data, ensure_ascii=False).replace("</", "<\\/") + ";</script>\n"
items_path = os.path.join(os.path.dirname(os.path.abspath(src)), "items.json")
if os.path.exists(items_path):   # 查價資料（scan.py 寫在 deals.json 旁邊）
    items = json.load(open(items_path, encoding="utf-8"))
    inject += "<script>window.__ITEMS__=" + json.dumps(items, ensure_ascii=False).replace("</", "<\\/") + ";</script>\n"
inject += "<script>"
html = html.replace("<script>", inject, 1)
open(dst, "w", encoding="utf-8").write(html)
print("已產生", dst)
