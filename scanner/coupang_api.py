"""酷澎分潤（Coupang Partners）Open API 用戶端。只用 Python 標準函式庫。

簽章方式：HMAC-SHA256，訊息 = signed-date + method + path + query。
"""
import hashlib
import hmac
import json
import time
import urllib.error
import urllib.parse
import urllib.request


class BudgetExceeded(Exception):
    pass


class ApiError(Exception):
    pass


class CoupangClient:
    def __init__(self, access_key, secret_key, api_cfg, budget_cfg):
        if not access_key or not secret_key:
            raise ValueError("缺少 COUPANG_ACCESS_KEY / COUPANG_SECRET_KEY")
        self.ak = access_key
        self.sk = secret_key
        self.base = api_cfg["base_url"].rstrip("/")
        self.prefix = api_cfg["path_prefix"].rstrip("/")
        self.sub_id = api_cfg.get("sub_id") or ""
        self.image_size = api_cfg.get("image_size") or ""
        self.timeout = api_cfg.get("timeout_sec", 20)
        self.max_calls = budget_cfg["max_calls_per_run"]
        self.sleep = budget_cfg.get("sleep_between_calls_sec", 2)
        self.calls = 0

    @property
    def calls_left(self):
        return self.max_calls - self.calls

    def _authorization(self, method, path, query):
        signed_date = time.strftime("%y%m%dT%H%M%SZ", time.gmtime())
        message = signed_date + method + path + query
        sig = hmac.new(self.sk.encode(), message.encode(), hashlib.sha256).hexdigest()
        # 台灣區實測：逗號後不加空格
        return (f"CEA algorithm=HmacSHA256,access-key={self.ak},"
                f"signed-date={signed_date},signature={sig}")

    def _get(self, endpoint, params):
        if self.calls >= self.max_calls:
            raise BudgetExceeded()
        if self.calls:
            time.sleep(self.sleep)
        self.calls += 1
        params = {k: v for k, v in params.items() if v not in (None, "")}
        path = self.prefix + endpoint
        query = urllib.parse.urlencode(params)
        req = urllib.request.Request(
            self.base + path + ("?" + query if query else ""),
            headers={
                "Authorization": self._authorization("GET", path, query),
                "Content-Type": "application/json;charset=UTF-8",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                body = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise ApiError(f"HTTP {e.code} {endpoint}: {e.read()[:300]!r}") from e
        except urllib.error.URLError as e:
            raise ApiError(f"連線失敗 {endpoint}: {e}") from e
        if str(body.get("rCode", "0")) != "0":
            raise ApiError(f"API 錯誤 {endpoint}: {body.get('rCode')} {body.get('rMessage')}")
        return body.get("data")

    def goldbox(self):
        data = self._get("/v1/products/goldbox",  # 台灣區 goldbox 要多一層 /v1

                         {"subId": self.sub_id, "imageSize": self.image_size})
        return data or []

    def best_category(self, category_id, limit=100):
        data = self._get(f"/products/bestcategories/{category_id}",
                         {"limit": limit, "subId": self.sub_id,
                          "imageSize": self.image_size})
        return data or []

    def search(self, keyword, limit=10):
        data = self._get("/products/search",
                         {"keyword": keyword, "limit": limit, "subId": self.sub_id,
                          "imageSize": self.image_size})
        if isinstance(data, dict):
            return data.get("productData") or []
        return data or []
