# 0050 新掛牌權證查詢器

## 部署
1. 將 `app.py`、`requirements.txt` 上傳到 GitHub Repository 根目錄。
2. 前往 https://share.streamlit.io/，使用 GitHub 登入。
3. Create app，選擇 Repository、Branch `main`、Main file path `app.py`。
4. 按 Deploy。

## 官方資料來源
- TWSE 上市權證基本資料：https://openapi.twse.com.tw/v1/opendata/t187ap37_L
- TPEx 上櫃權證發行基本資料：https://www.tpex.org.tw/openapi/v1/tpex_warrant_issue

## 注意
本工具以官方基本資料中的上市／上櫃日期篩選。若端點只提供現行有效商品，較早日期已到期或終止掛牌的權證可能不會出現在結果中。請先用近期日期與官方頁面核對。
