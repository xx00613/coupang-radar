#!/usr/bin/env python3
"""產生「日本買，還是台灣買？」的商品資料 site/japan/products.json

用法：python3 scanner/build_japan.py <雷達的 items.json 路徑>
商品與價格改下面的 ROWS（日本價＝価格.com 最低含稅價；台灣價＝酷澎或 PChome 當天售價），
改完把 CHECKED 換成查價日期再跑。酷澎商品的價格和分潤連結會從 items.json 用商品名對回來。
"""
import json, pathlib, sys

CHECKED = "2026-12-27"
C, P = "酷澎", "PChome"
# 分類, 名稱, 規格, 日幣含稅價, 稅率%, 台幣價, 來源, 酷澎商品名或 PChome 編號, 價格.com 搜尋字, 提醒
V = "日本版是 100V 專用，台灣是 110V，保固也不通用，買前先確認。"
G = "日本版在台灣不一定有保固，買前先問店員。"
ROWS = [
 ("3C","AirPods Pro 3","", 33000,10, 6350,C,"Apple 2025 AirPods Pro 3 藍牙耳機 白色","AirPods Pro 3 MFHP4J/A",""),
 ("3C","AirPods 5","不含無線充電盒", 21680,10, 4090,C,"Apple 2026 AirPods 5 主動式降噪藍牙耳機, 白色","AirPods 5 MKFW4J/A",""),
 ("3C","AirTag 第 2 代","1 個", 4267,10, 840,C,"Apple AirTag 2代 1個 銀色 A2937 MFE94TA/A","AirTag 第2世代 1個",""),
 ("3C","AirTag 第 2 代","4 個", 15053,10, 2899,C,"Apple AirTag 2代 4個 銀色 A2937 MFEA4TA/A","AirTag 第2世代 4個入り",""),
 ("3C","Apple Watch SE 3","GPS 40mm", 29800,10, 7347,P,"DYAJGA-A900KOP2G","Apple Watch SE 3 GPS 40mm",""),
 ("3C","iPad A16","11 吋 Wi-Fi 128GB", 72867,10, 13900,C,"Apple iPad 2025 11代 A16 11吋 Wi-Fi 128GB 平板電腦 藍色 台灣公司貨 原廠保固 MD4A4TA/A","iPad A16 128GB",""),
 ("3C","iPhone 18 Pro","256GB", 215174,10, 43390,C,"Apple iPhone 18 Pro, 黑色, 256GB","iPhone 18 Pro 256GB SIMフリー","日本版和台灣版規格可能不同，買前先比對。"),
 ("3C","Sony WH-1000XM6","耳罩式降噪耳機", 52000,10, 10200,P,"DYAQ9M-A900IUNDO","WH-1000XM6",G),
 ("3C","Sony WF-1000XM5","真無線降噪耳機", 20798,10, 5290,P,"DSBC01-A900J3OTH","WF-1000XM5",G),
 ("3C","Bose QC Ultra 耳機","第 2 代 耳罩式", 40198,10, 15800,P,"DGCT19-A900J7AH8","Bose QuietComfort Ultra Headphones 第2世代",G),
 ("3C","Sony ULT FIELD 1","藍牙喇叭", 10800,10, 3580,P,"DCAIDH-A900HQ4GO","SRS-ULT10",G),
 ("3C","Anker 直插行動電源","A1653 5000mAh", 3490,10, 690,P,"DYAO47-A900JILZE","Anker A1653","行動電源只能手提上機，不能託運。"),
 ("相機遊戲","Insta360 X5","標準版", 55434,10, 14900,P,"DGCI83-A900IJZQI","Insta360 X5",G),
 ("相機遊戲","GoPro HERO13 Black","單機", 61920,10, 11990,P,"DGCN3A-A900JVAH0","GoPro HERO13 BLACK CHDHX-131-FW",G),
 ("相機遊戲","DJI Osmo Pocket 4","全能套裝", 82831,10, 18590,C,"DJI 大疆創新 Osmo Pocket 4 手持口袋相機全能套裝 OP-041","DJI OSMO POCKET 4 クリエイターコンボ",G),
 ("相機遊戲","Sony ZV-E10 II","單機身", 105234,10, 29080,P,"DGCM5G-A900HZW2H","ZV-E10M2 ボディ","日本版選單可能只有日文，買前請店員開機確認。"),
 ("相機遊戲","Switch 2 Pro 控制器","黑色", 9405,10, 2350,P,"DGBJRF-A900JA0I9","Nintendo Switch 2 Proコントローラー",""),
 ("家電","Panasonic 吹風機","EH-NA0J", 28806,10, 7990,P,"DMAH02-A900FX3N1","EH-NA0J",V),
 ("家電","Dyson Nural 吹風機","HD16", 32800,10, 12900,P,"DMAH39-A900I78TT","Dyson Supersonic Nural HD16",V),
 ("家電","ReFa 護髮梳","ION CARE BRUSH PREMIUM", 8800,10, 2680,P,"DMAHEQ-A900KTZY6","ReFa ION CARE BRUSH PREMIUM",""),
 ("手錶生活","G-SHOCK 農家橡樹","GA-2100-1A1", 11729,10, 2236,P,"DIACLO-A900EN2ES","GA-2100-1A1JF",""),
 ("手錶生活","G-SHOCK 金屬殼","GM-2100-1A", 20799,10, 3969,P,"DIACLO-A900HLJAD","GM-2100-1AJF",""),
 ("手錶生活","G-SHOCK 經典方形","DW-5600UBB-1", 13100,10, 2199,P,"DIACFH-A900I317D","DW-5600UBB-1JF",""),
 ("手錶生活","象印保溫杯","SM-ZB48 480ml", 2680,10, 693,P,"DEBWA9-A900HHHDK","象印 SM-ZB48",""),
 ("手錶生活","HARIO V60 濾紙","02 白色 100 張", 356,10, 195,P,"DMAT7H-A900FMG10","VCF-02-100W",""),
 ("手錶生活","三菱 Jetstream 4+1","0.5mm", 660,10, 480,P,"DEDG1N-A900B5D1G","ジェットストリーム 4&1 MSXE5-1000",""),
 ("手錶生活","百樂 Kakuno 鋼筆","FKA-1SR 透明", 748,10, 364,P,"QFBU8C-B9008EP3H","カクノ FKA-1SR",""),
 ("美妝零食","安耐曬金鑽防曬","60ml", 2636,10, 450,C,"ANESSA 安耐曬 金鑽高效防曬露NA 5X版 SPF50+ PA++++ 60ml 1瓶","アネッサ パーフェクトUV スキンケアミルク N 60ml","台日版本名稱不同（日版 N、台版 NA 5X），配方可能有差。"),
 ("美妝零食","Biore 水凝乳防曬","70g", 780,10, 249,P,"DDABEV-A900H2WYX","ビオレUV アクアリッチ ウォータリーエッセンス 70g","台日版本配方可能有差。"),
 ("美妝零食","肌研極潤化妝水","170ml", 823,10, 229,P,"DDAIGE-A900G1ZFD","肌ラボ 極潤ヒアルロン液 170ml","台日版本配方可能有差。"),
 ("美妝零食","花王蒸氣眼罩","12 片", 828,10, 259,C,"Kao 花王 MegRhythm 美舒律 日本 升級版 新柔舒 蒸氣眼罩 薰衣草 12片 1盒","めぐりズム 蒸気でホットアイマスク 12枚",""),
 ("美妝零食","一蘭拉麵 博多細麵","5 入", 2012,8, 819,P,"DBAY49-A900J0QSF","一蘭ラーメン 博多細麺 5食","含肉塊的泡麵不能帶回台灣，買前先看成分。"),
]

def main():
    items = {x["n"]: x for x in json.load(open(sys.argv[1], encoding="utf-8"))["items"]}
    out, missing = [], []
    for cat, name, spec, jpy, tax, twd, src, ref, q, note in ROWS:
        row = dict(cat=cat, name=name, spec=spec, jpy=jpy, tax=tax, twd=twd, src=src, q=q, note=note)
        if src == C:
            it = items.get(ref)
            if not it:
                missing.append(name + spec); continue
            row.update(twd=it["p"], url=it["url"], aff=True)
        else:
            row.update(url=f"https://24h.pchome.com.tw/prod/{ref}", aff=False)
        out.append(row)
    p = pathlib.Path(__file__).resolve().parent.parent / "site/japan/products.json"
    p.write_text(json.dumps(dict(checked=CHECKED, items=out), ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"寫入 {len(out)} 樣 → {p}")
    if missing: print("酷澎找不到，已略過：", "、".join(missing))

if __name__ == "__main__":
    main()
