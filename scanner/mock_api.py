"""示範用假資料來源：介面和 CoupangClient 一樣，用來在沒有 API 金鑰時測試整套流程。

價格是依 (商品, 時間) 決定的，所以同一個小時重跑結果一樣。
會隨機產生：一般小折扣、持續兩天的大降價、短短幾小時的標錯價、緩慢降價。
"""
import random

NAMES = [
    ("抽取式衛生紙 100抽", 120, 300), ("洗衣精補充包 2kg", 199, 450), ("洗碗精 1000ml", 79, 160),
    ("含氟牙膏 120g", 69, 150), ("洗髮精 750ml", 199, 420), ("沐浴乳 1000ml", 159, 380),
    ("黏貼型尿布 M", 399, 699), ("純水濕紙巾 80抽", 49, 99), ("咖啡豆 1磅", 350, 800),
    ("濾掛咖啡 10g", 199, 450), ("氣泡水 500ml", 299, 499), ("即食燕麥片 1kg", 149, 299),
    ("綜合堅果 30包", 399, 899), ("乳清蛋白粉 2.27kg", 1299, 2499), ("綜合維他命 60錠", 299, 799),
    ("貓砂 6L", 199, 399), ("無穀貓飼料 2kg", 499, 1199), ("成犬飼料 3kg", 599, 1299),
    ("真無線藍牙耳機", 690, 2990), ("行動電源 10000mAh", 399, 999), ("USB-C 快充充電器 65W", 490, 1290),
    ("無線滑鼠", 299, 990), ("機械式鍵盤", 1290, 3490), ("27吋 IPS 螢幕", 3990, 7990),
    ("microSD 記憶卡 128GB", 249, 599), ("M.2 SSD 1TB", 1690, 3290), ("無線吸塵器", 2990, 8990),
    ("掃地機器人", 4990, 12990), ("空氣清淨機", 2990, 8990), ("除濕機 12L", 4990, 9990),
    ("氣炸鍋 5L", 1490, 3490), ("電鍋 10人份", 1990, 3990), ("負離子吹風機", 990, 2990),
    ("電動牙刷", 890, 2490), ("真空保溫瓶 500ml", 390, 990), ("玻璃保鮮盒 5入", 399, 899),
    ("20吋登機行李箱", 1990, 4990), ("防潑水後背包", 690, 1990), ("運動短襪 6雙", 199, 399),
    ("鹼性電池 3號 20入", 199, 399),
]
VARIANTS = ["", " 2入組", " 3入組", " 箱購", " 大容量"]
CATS = ["居家生活", "清潔用品", "母嬰", "食品飲料", "保健", "寵物", "3C", "家電", "美妝", "運動戶外"]


def _r(*seed):
    return random.Random("|".join(map(str, seed)))


class MockClient:
    def __init__(self, now_hour, max_calls=25, n_products=400):
        self.now = now_hour
        self.max_calls = max_calls
        self.calls = 0
        self.catalog = []
        for i in range(n_products):
            r = _r("prod", i)
            name, lo, hi = NAMES[i % len(NAMES)]
            variant = VARIANTS[(i // len(NAMES)) % len(VARIANTS)]
            base = int(r.uniform(lo, hi) / 10) * 10 + 9
            if variant.strip() in ("2入組", "3入組", "箱購"):
                base = int(base * {"2入組": 1.9, "3入組": 2.8, "箱購": 3.5}[variant.strip()] / 10) * 10 + 9
            self.catalog.append({
                "productId": 9000000 + i,
                "productName": "示範商品｜" + name + variant,
                "base": base,
                "categoryName": CATS[i % len(CATS)],
                "isRocket": r.random() < 0.6,
            })

    @property
    def calls_left(self):
        return self.max_calls - self.calls

    def _price(self, p, hour):
        base = p["base"]
        day = hour // 24
        rd = _r("day", p["productId"], day)
        # 緩慢的長期漂移
        drift = 1 + 0.06 * _r("drift", p["productId"], day // 10).uniform(-1, 1)
        price = base * drift
        if rd.random() < 0.18:
            price *= rd.choice([0.85, 0.9, 0.92])          # 一般小特價
        # 大降價：持續 2 天，約每 120 天一次
        for d in (day, day - 1):
            if _r("big", p["productId"], d).random() < 1 / 120:
                price = base * 0.55
        # 標錯價：持續 3 小時，約每 2500 小時一次
        for h in range(hour - 2, hour + 1):
            if _r("err", p["productId"], h).random() < 1 / 2500:
                price = base * 0.3
        return max(10, int(round(price)))

    def _emit(self, p):
        return {
            "productId": p["productId"],
            "productName": p["productName"],
            "productPrice": self._price(p, self.now),
            "productImage": "",
            "productUrl": "https://www.tw.coupang.com/",
            "categoryName": p["categoryName"],
            "isRocket": p["isRocket"],
        }

    def _tick(self):
        from coupang_api import BudgetExceeded
        if self.calls >= self.max_calls:
            raise BudgetExceeded()
        self.calls += 1

    def goldbox(self):
        self._tick()
        r = _r("gold", self.now // 24)
        return [self._emit(p) for p in r.sample(self.catalog, 40)]

    def best_category(self, category_id, limit=100):
        self._tick()
        idx = int(category_id) % len(CATS)
        items = [p for p in self.catalog if CATS.index(p["categoryName"]) == idx]
        return [self._emit(p) for p in items[:limit]]

    def search(self, keyword, limit=10):
        self._tick()
        r = _r("kw", keyword)
        out = []
        for p in r.sample(self.catalog, limit):
            e = self._emit(p)
            # 真實 API 的搜尋結果有新會員首購價；約 1/4 商品比現價低
            e["firstPurchasePrice"] = int(e["productPrice"] * 0.88) if p["productId"] % 4 == 0 else e["productPrice"]
            out.append(e)
        return out
