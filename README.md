# 省錢仔撿漏雷達（酷澎價格異常）

每小時掃描酷澎價格，自動標出三種異常價格，做成一個靜態網頁：

| 標籤 | 條件 |
|---|---|
| ⚡ 疑似標錯價 | 和約 1 小時前比，價格砍半以上 |
| ⬇ 歷史新低 | 比近 30 天最低價再低 5% 以上（需累積 7 天紀錄） |
| 🔥 大降價 | 比近 7 天常見價低 4 成以上（需累積 7 天紀錄） |

每個商品最多上榜 24 小時；價格回升，或連續 3 小時沒再抓到，就會下架。

整套免費跑在 GitHub 上：**GitHub Actions** 每小時執行掃描，價格歷史存在 `data` 分支，網頁用 **GitHub Pages** 發布，不需要自己的主機。

---

## 架構

```
scanner/
  config.json     ← 所有可調參數：API 位址、呼叫預算、分類、關鍵字、判斷門檻
  coupang_api.py  ← 酷澎分潤 Open API 用戶端（HMAC 簽章）
  store.py        ← 價格歷史（只存價格變動點，gzip JSON）
  detect.py       ← 三種標籤判斷、上榜/下架規則、推薦分數
  scan.py         ← 主程式：抓資料 → 更新歷史 → 判斷 → 輸出 site/data/deals.json
  mock_api.py     ← 示範資料來源（沒有金鑰時用）
  simulate.py     ← 用示範資料連跑幾百小時，檢查判斷邏輯
site/
  index.html      ← 前端頁面（排序、重新整理、標籤說明、FAQ）
  data/deals.json ← 掃描結果（自動產生）
.github/workflows/scan.yml ← 每小時排程 + 部署
```

只用 Python 標準函式庫，不需要安裝任何套件。

---

## 上線步驟

### 1. 建立 GitHub 專案
1. 在 GitHub 建一個新的 repository（公開或私人都可以；私人 repo 的 Pages 需要付費方案）。
2. 把這個資料夾的所有檔案上傳到 `main` 分支。

### 2. 開啟 GitHub Pages
Settings → Pages → Build and deployment → Source 選 **GitHub Actions**。

### 3. 先用示範資料跑一次
Actions → 「每小時掃描酷澎價格」→ **Run workflow**。
跑完後到 Settings → Pages 會看到網址，打開就能看到頁面（上方會顯示「示範資料」）。

> 示範模式一樣要累積 7 天，才會出現「歷史新低」和「大降價」。想立刻看到完整效果，請在自己電腦跑 `python scanner/simulate.py --hours 400`，再打開 `site/index.html`（需用本機伺服器：`python -m http.server -d site`）。

### 4. 填入酷澎分潤金鑰
台灣區的主機、路徑、分類 ID 已經照 `social-media/coupang/coupang_api.py`（2026-08-03 實測）改好，不用再動 `config.json`。

1. 在 GitHub：Settings → Secrets and variables → Actions → New repository secret，新增兩個：
   - Name 填 `COUPANG_ACCESS_KEY`，Secret 貼 J-agent `.env` 裡「Access Key」那行等號後面的值
   - Name 填 `COUPANG_SECRET_KEY`，Secret 貼「Secret Key」那行的值
2. 到 Branches 刪掉 `data` 分支（清掉示範資料的歷史），再手動跑一次 workflow。之後每小時自動執行，「測試用假資料」提示會消失。

> 金鑰只放 GitHub Secrets 和本機 `.env`，**絕不寫進任何檔案上傳**。
> 每小時上限 25 次呼叫；如果 `social-media/coupang/deal_radar.py` 同一小時也在跑，兩邊加起來別超過 30 次（超過會被停權 24 小時）。

### 在自己電腦測試真資料
不用另外設定，腳本會直接讀 J-agent `.env` 的「Access Key」「Secret Key」：

```
python3 scanner/scan.py --max-calls 3 --state /tmp/radar-test.json.gz --out /tmp/radar-test.json
```

---

## 一次能追蹤多少商品？

取決於 API 的呼叫額度。預設每小時 25 次：

- 金盒特價 1 次
- 15 個分類熱銷榜各 1 次（台灣區 1001～1015，每次最多 100 個商品）
- 剩下 9 次輪流搜尋關鍵字（`config.json` 裡有 80 個，大約 9 小時輪完一圈）；目前上榜商品的來源關鍵字會優先重查

大約每小時看到 1,000～1,600 個商品規格。若你的帳號額度更高，調高 `max_calls_per_run`、`keyword_limit` 或增加關鍵字即可。注意關鍵字輪流掃的商品不是每小時都看得到，「疑似標錯價」主要會出現在每小時都會掃到的金盒與熱銷榜商品。

---

## 調整判斷門檻

都在 `scanner/config.json` 的 `rules`：

| 參數 | 預設 | 說明 |
|---|---|---|
| `misprice_drop_ratio` | 0.5 | 跌幅多少算標錯價 |
| `misprice_window_hours` | 2 | 和幾小時內的上一筆比（GitHub 排程偶爾延遲，所以給 2 小時寬限） |
| `history_required_days` | 7 | 新商品要累積幾天才判斷新低/大降價 |
| `low_min_margin` | 0.05 | 新低至少要再低多少，避免 1 元小波動也上榜 |
| `bigdrop_ratio` | 0.4 | 比常見價低多少算大降價 |
| `min_price` | 30 | 低於這個價格的商品不判斷 |

改完可以跑 `python scanner/simulate.py --hours 400` 看看上榜數量是否合理。

---

## 注意

- GitHub 的排程在流量高時可能延遲幾分鐘到十幾分鐘，不保證準時。
- 公開 repo 如果 60 天沒有任何 commit，GitHub 會自動停用排程，記得偶爾更新一下 `main` 分支。
- 請遵守酷澎分潤的使用條款，網頁上要保留分潤揭露文字（已寫在頁面「注意事項」）。
