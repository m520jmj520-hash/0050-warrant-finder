
import streamlit as st
import pandas as pd
import requests
from datetime import date

st.set_page_config(page_title="0050 新掛牌權證查詢器", layout="wide")

st.title("0050 新掛牌權證查詢器")
st.caption("查詢指定日期正式掛牌、名稱以「台灣50」開頭的認購／認售權證")

target_date = st.date_input("選擇正式掛牌日期", value=date.today())
date_yyyymmdd = target_date.strftime("%Y%m%d")
date_yyyymmdd_dash = target_date.strftime("%Y/%m/%d")

HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json,text/csv,*/*"
}

def fetch_json(url):
    r = requests.get(url, headers=HEADERS, timeout=25)
    r.raise_for_status()
    return r.json()

def normalize_date(value):
    if value is None:
        return ""
    s = str(value).strip().replace("/", "").replace("-", "")
    if s.endswith(".0"):
        s = s[:-2]
    if len(s) == 7 and s.isdigit():
        return str(int(s[:3]) + 1911) + s[3:]
    if len(s) >= 8 and s[:8].isdigit():
        return s[:8]
    return s

def find_col(df, candidates):
    for c in candidates:
        if c in df.columns:
            return c
    return None

st.write(f"查詢日期：**{target_date}**")
if st.button("查詢當日新掛牌台灣50權證", type="primary"):
    results = []
    errors = []

    # 上櫃市場：使用官方 OpenAPI
    try:
        url = "https://www.tpex.org.tw/openapi/v1/tpex_warrant_issue"
        data = fetch_json(url)
        df = pd.DataFrame(data)

        name_col = find_col(df, ["Name", "權證名稱", "權證中文名稱"])
        date_col = find_col(df, ["ListedDate", "上櫃日期", "掛牌日期"])
        code_col = find_col(df, ["Code", "權證代號", "代號"])
        type_col = find_col(df, ["Type", "權證類型", "認購售"])
        underlying_col = find_col(df, ["UnderlyingStockCode", "標的證券代號", "標的代號"])
        strike_col = find_col(df, ["LatestExercisePrice", "最新履約價格", "最新履約價"])
        ratio_col = find_col(df, ["LatestExerciseRatio", "最新ExerciseRatio", "最新行使比例"])
        expiry_col = find_col(df, ["ExpiryDate", "到期日", "到期(履約截止)日期"])
        issuer_col = find_col(df, ["IssuerName", "發行人名稱", "發行人"])

        if not name_col or not date_col:
            raise ValueError(f"找不到名稱或掛牌日期欄位，實際欄位：{list(df.columns)}")

        df["_date"] = df[date_col].apply(normalize_date)
        mask = (
            df[name_col].astype(str).str.startswith("台灣50")
            & (df["_date"] == date_yyyymmdd)
        )
        selected = df[mask].copy()

        for _, row in selected.iterrows():
            results.append({
                "市場": "上櫃",
                "權證代號": row.get(code_col, "") if code_col else "",
                "權證名稱": row.get(name_col, ""),
                "認購／認售": row.get(type_col, "") if type_col else "",
                "標的代號": row.get(underlying_col, "") if underlying_col else "",
                "履約價": row.get(strike_col, "") if strike_col else "",
                "執行比例": row.get(ratio_col, "") if ratio_col else "",
                "到期日": row.get(expiry_col, "") if expiry_col else "",
                "發行商": row.get(issuer_col, "") if issuer_col else "",
                "掛牌日期": row.get(date_col, "")
            })

        st.success(f"上櫃資料取得成功：符合 {len(selected)} 檔")

    except Exception as e:
        errors.append(f"上櫃市場：{type(e).__name__}: {e}")

    # 上市市場：此處不以權證基本資料或發行日期冒充上市日期
    try:
        url = (
            "https://www.twse.com.tw/rwd/zh/warrant/stock"
            f"?date={date_yyyymmdd}&response=json"
        )
        data = fetch_json(url)

        if not isinstance(data, dict) or "data" not in data or "fields" not in data:
            raise ValueError("證交所回傳格式不是預期的每日權證彙總資料")

        twse_df = pd.DataFrame(data["data"], columns=data["fields"])

        name_col = find_col(twse_df, ["權證簡稱", "權證名稱"])
        date_col = find_col(twse_df, ["上市日期"])
        code_col = find_col(twse_df, ["權證代號"])
        type_col = find_col(twse_df, ["權證類型"])
        underlying_col = find_col(twse_df, ["標的代號"])
        strike_col = find_col(twse_df, ["履約價格(元)/點數", "履約價格", "履約價"])
        ratio_col = find_col(twse_df, ["行使比例"])
        expiry_col = find_col(twse_df, ["履約截止日", "到期日"])

        if not name_col or not date_col:
            raise ValueError(f"上市資料缺少必要欄位：{list(twse_df.columns)}")

        twse_df["_date"] = twse_df[date_col].apply(normalize_date)
        selected = twse_df[
            twse_df[name_col].astype(str).str.startswith("台灣50")
            & (twse_df["_date"] == date_yyyymmdd)
        ]

        for _, row in selected.iterrows():
            results.append({
                "市場": "上市",
                "權證代號": row.get(code_col, "") if code_col else "",
                "權證名稱": row.get(name_col, ""),
                "認購／認售": row.get(type_col, "") if type_col else "",
                "標的代號": row.get(underlying_col, "") if underlying_col else "",
                "履約價": row.get(strike_col, "") if strike_col else "",
                "執行比例": row.get(ratio_col, "") if ratio_col else "",
                "到期日": row.get(expiry_col, "") if expiry_col else "",
                "發行商": "",
                "掛牌日期": row.get(date_col, "")
            })

        st.success(f"上市資料取得成功：符合 {len(selected)} 檔")

    except Exception as e:
        errors.append(f"上市市場：{type(e).__name__}: {e}")

    st.divider()
    st.subheader("查詢結果")

    if results:
        result_df = pd.DataFrame(results)
        result_df = result_df.sort_values(["市場", "權證代號"])
        st.success(f"找到 {len(result_df)} 檔當日新掛牌台灣50權證")
        st.dataframe(result_df, use_container_width=True, hide_index=True)
        st.download_button(
            "下載 CSV",
            result_df.to_csv(index=False, encoding="utf-8-sig"),
            file_name=f"0050新掛牌權證_{date_yyyymmdd}.csv",
            mime="text/csv"
        )
    elif not errors:
        st.info("兩個市場均查詢成功，但當日沒有符合條件的權證。")

    if errors:
        st.error("以下市場查詢未能確認，不能把結果當成全市場完整清單：")
        for err in errors:
            st.write("• " + err)
