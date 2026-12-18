# 0050 新掛牌權證查詢器

手機瀏覽器可使用的 Streamlit 小工具。輸入日期後，分別查詢上市與上櫃權證資料，篩選標的為 0050 且掛牌日期符合所選日期的認購／認售權證。

## 檔案
- `app.py`：主程式
- `requirements.txt`：Python 套件清單

## Streamlit Cloud 設定
- Repository：`0050-warrant-finder`
- Branch：`main`
- Main file path：`app.py`

## 更新方式
將本資料夾內三個檔案放在 GitHub 專案根目錄，檔名必須完全是：
- `app.py`
- `requirements.txt`
- `README.md`

不要把 `app.py` 命名成 `app (9).py`，也不要將檔案放進額外子資料夾。

## 資料來源與限制
- 上市：證交所公開權證資料。
- 上櫃：櫃買中心 OpenAPI，設有備援端點及重試。
- 官方 API 可能逾時或調整欄位；查詢失敗會明確顯示，不會將失敗誤判為當日無新掛牌商品。
- 進度百分比表示處理階段，不是資料下載量的精確百分比。
