import streamlit as st
import pandas as pd
import requests
import re
import io
import json
from datetime import date, datetime

st.set_page_config(
    page_title="0050 新掛牌權證查詢器",
    page_icon="📊",
    layout="wide"
)

st.title("0050 新掛牌權證查詢器")
st.caption("自動查詢指定日期新掛牌、名稱以「台灣50」開頭的認購／認售權證")

st.markdown("""
**查詢規則**
- 以正式上市日／上櫃日判斷是否為當日新掛牌。
- 權證名稱必須以「台灣50」開頭。
- 同時查詢上市及上櫃市場。
- 不使用指定權證清單，不以發行日代替掛牌日。
""")

HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json,text/csv,*/*",
    "Referer": "https://www.twse.com.tw/"
}

def roc_date(value):
    """將民國日期轉成西元 YYYYMMDD。"""
    if value is None:
        return ""

    s = str(value).strip()

    if not s or s.lower() in ("nan", "none", "nat"):
        return ""

    s = s.replace("-", "").replace("/", "").replace(".", "")

    if re.fullmatch(r"\d{7}", s):
        year = int(s[:3]) + 1911
        return f"{year}{s[3:]}"

    if re.fullmatch(r"\d{8}", s):
        if int(s[:4]) < 1911:
            return f"{int(s[:4]) + 1911}{s[4:]}"
        return s

    return ""


def date_display(value):
    s = roc_date(value)
    if len(s) == 8:
        return f"{s[:4]}/{s[4:6]}/{s[6:]}"
    return str(value)


def clean_name(value):
    return str(value).strip().replace(" ", "")


def find_col(df, candidates):
    for col in df.columns:
        name = str(col).strip()
        for candidate in candidates:
            if candidate in name:
                return col
    return None


def get_json(url, params=None, timeout=25):
    response = requests.get(
        url,
        params=params,
        headers=HEADERS,
        timeout=timeout
    )
    response.raise_for_status()
    return response.json()


def fetch_twse(selected_date):
    """
    證交所上市權證每日收盤行情彙總表。
    這份資料包含正式上市日期。
    """
    url = "https://www.twse.com.tw/rwd/zh/warrant/MI_WARRANT"

    params = {
        "date": selected_date.strftime("%Y%m%d"),
        "response": "json"
    }

    data = get_json(url, params)

    if not isinstance(data, dict):
        raise ValueError("證交所回傳格式不是預期的 JSON。")

    if data.get("stat") not in (None, "OK"):
        raise ValueError(str(data.get("stat")))

    fields = data.get("fields", [])
    rows = data.get("data", [])

    if not fields or not rows:
        raise ValueError("證交所沒有回傳可用的權證行情資料。")

    df = pd.DataFrame(rows, columns=fields)
    return df


def fetch_tpex(selected_date):
    """
    櫃買中心上櫃權證發行基本資料。
    使用正式上櫃日期欄位判斷。
    """
    url = "https://www.tpex.org.tw/openapi/v1/tpex_warrant_issue"

    data = get_json(url)

    if isinstance(data, dict):
        if "data" in data:
            data = data["data"]
        else:
            raise ValueError("櫃買中心回傳格式不完整。")

    if not isinstance(data, list) or not data:
        raise ValueError("櫃買中心沒有回傳權證基本資料。")

    return pd.DataFrame(data)


def filter_twse(df, selected_date):
    name_col = find_col(df, ["權證簡稱", "權證名稱"])
    date_col = find_col(df, ["上市日期"])
    code_col = find_col(df, ["權證代號"])
    type_col = find_col(df, ["權證類型"])
    strike_col = find_col(df, ["履約價格"])
    ratio_col = find_col(df, ["行使比例"])
    expiry_col = find_col(df, ["履約截止日", "到期日"])
    issuer_col = find_col(df, ["發行商", "發行人"])

    if name_col is None:
        raise ValueError("上市資料找不到權證名稱欄位。")

    if date_col is None:
        raise ValueError("上市資料找不到正式上市日期欄位。")

    target = selected_date.strftime("%Y%m%d")
    result = df.copy()

    result["_名稱"] = result[name_col].astype(str).map(clean_name)
    result["_掛牌日期"] = result[date_col].astype(str).map(roc_date)

    result = result[
        result["_名稱"].str.startswith("台灣50", na=False)
        & (result["_掛牌日期"] == target)
    ].copy()

    output = pd.DataFrame()

    output["市場"] = ["上市"] * len(result)
    output["權證代號"] = result[code_col] if code_col else ""
    output["權證名稱"] = result[name_col]
    output["權證類型"] = result[type_col] if type_col else ""
    output["發行商"] = result[issuer_col] if issuer_col else ""
    output["履約價"] = result[strike_col] if strike_col else ""
    output["執行比例"] = result[ratio_col] if ratio_col else ""
    output["到期日"] = result[expiry_col] if expiry_col else ""
    output["掛牌日期"] = result["_掛牌日期"].map(date_display)

    return output


def filter_tpex(df, selected_date):
    name_col = find_col(df, ["權證中文名稱", "權證名稱", "權證簡稱"])
    date_col = find_col(df, ["上櫃日期"])
    code_col = find_col(df, ["權證代號"])
    type_col = find_col(df, ["權證類型"])
    issuer_col = find_col(df, ["發行人名稱"])
    strike_col = find_col(df, ["最新履約價格", "履約價格"])
    ratio_col = find_col(df, ["最新行使比例", "行使比例"])
    expiry_col = find_col(df, ["到期", "履約截止日"])

    if name_col is None:
        raise ValueError("上櫃資料找不到權證名稱欄位。")

    if date_col is None:
        raise ValueError("上櫃資料找不到正式上櫃日期欄位。")

    target = selected_date.strftime("%Y%m%d")
    result = df.copy()

    result["_名稱"] = result[name_col].astype(str).map(clean_name)
    result["_掛牌日期"] = result[date_col].astype(str).map(roc_date)

    result = result[
        result["_名稱"].str.startswith("台灣50", na=False)
        & (result["_掛牌日期"] == target)
    ].copy()

    output = pd.DataFrame()

    output["市場"] = ["上櫃"] * len(result)
    output["權證代號"] = result[code_col] if code_col else ""
    output["權證名稱"] = result[name_col]
    output["權證類型"] = result[type_col] if type_col else ""
    output["發行商"] = result[issuer_col] if issuer_col else ""
    output["履約價"] = result[strike_col] if strike_col else ""
    output["執行比例"] = result[ratio_col] if ratio_col else ""
    output["到期日"] = result[expiry_col] if expiry_col else ""
    output["掛牌日期"] = result["_掛牌日期"].map(date_display)

    return output


selected_date = st.date_input(
    "選擇正式掛牌日期",
    value=date.today(),
    format="YYYY/MM/DD"
)

if st.button("查詢當日新掛牌台灣50權證", type="primary", use_container_width=True):

    all_results = []
    errors = []

    progress = st.progress(0)
    status = st.empty()

    status.info("正在查詢證交所上市權證資料……")

    try:
        twse_raw = fetch_twse(selected_date)
        twse_result = filter_twse(twse_raw, selected_date)
        all_results.append(twse_result)
        st.success(f"上市資料查詢完成，符合條件 {len(twse_result)} 筆。")
    except Exception as e:
        errors.append(f"上市市場：{type(e).__name__}: {e}")
        st.error(f"上市市場查詢失敗：{e}")

    progress.progress(50)

    status.info("正在查詢櫃買中心上櫃權證資料……")

    try:
        tpex_raw = fetch_tpex(selected_date)
        tpex_result = filter_tpex(tpex_raw, selected_date)
        all_results.append(tpex_result)
        st.success(f"上櫃資料查詢完成，符合條件 {len(tpex_result)} 筆。")
    except Exception as e:
        errors.append(f"上櫃市場：{type(e).__name__}: {e}")
        st.error(f"上櫃市場查詢失敗：{e}")

    progress.progress(100)
    status.success("查詢流程結束。")

    if all_results:
        final_df = pd.concat(all_results, ignore_index=True)

        if not final_df.empty:
            final_df = final_df.drop_duplicates(
                subset=["市場", "權證代號"],
                keep="first"
            )

            st.success(
                f"共找到 {len(final_df)} 檔當日新掛牌的台灣50權證。"
            )

            st.dataframe(
                final_df,
                use_container_width=True,
                hide_index=True
            )

            csv = final_df.to_csv(
                index=False,
                encoding="utf-8-sig"
            )

            st.download_button(
                "下載 CSV",
                data=csv,
                file_name=f"台灣50新掛牌權證_{selected_date}.csv",
                mime="text/csv",
                use_container_width=True
            )

        elif not errors:
            st.warning(
                "兩個市場都取得資料，但指定日期沒有找到符合條件的權證。"
            )

    if errors:
        st.error(
            "至少一個官方資料來源查詢失敗，結果可能不完整，"
            "不能視為全市場完整查詢。"
        )

        with st.expander("查看錯誤細節"):
            for error in errors:
                st.code(error)

st.divider()

st.caption(
    "資料來源：臺灣證券交易所、證券櫃檯買賣中心。"
    "本工具以正式上市日／上櫃日篩選，不以發行日代替掛牌日。"
)
