
import streamlit as st
import pandas as pd
import requests
import json
import re
import time
from datetime import date, datetime, timedelta

# ==========================================
# 0050 新掛牌權證查詢器
# ==========================================

st.set_page_config(
    page_title="0050 新掛牌權證查詢器",
    page_icon="📊",
    layout="wide"
)

st.title("0050 新掛牌權證查詢器")
st.caption("查詢指定日期正式新掛牌、名稱以「台灣50」開頭的認購／認售權證")

st.markdown("""
**查詢規則**
- 上市：比較指定日與前一交易日的權證代號，找出當日首次出現的權證。
- 上櫃：使用櫃買中心官方 `ListedDate` 掛牌日期欄位。
- 名稱必須以「台灣50」開頭。
- 不使用發行日代替掛牌日，也不使用指定測試權證。
""")

# ==========================================
# 共用設定
# ==========================================

HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json,text/plain,*/*"
}

TIMEOUT = 25

def clean_text(value):
    if value is None:
        return ""
    return str(value).strip().replace("\u3000", "")

def normalize_date(value):
    """將日期轉為 YYYYMMDD"""
    s = clean_text(value)
    if not s:
        return ""

    s = re.sub(r"[^0-9]", "", s)

    if len(s) == 7:
        # 民國年日期
        s = str(int(s[:3]) + 1911) + s[3:]

    if len(s) >= 8:
        return s[:8]

    return ""

def is_taiwan50(name):
    name = clean_text(name)
    return name.startswith("台灣50")

def is_warrant_type(value):
    value = clean_text(value)
    return any(x in value for x in ["認購", "認售", "購", "售", "Call", "Put"])

def progress(percent, message):
    percent = max(0, min(100, int(percent)))
    st.markdown(f"### {percent}%｜{message}")
    st.progress(percent / 100)

def request_json(url, params=None):
    response = requests.get(
        url,
        params=params,
        headers=HEADERS,
        timeout=TIMEOUT
    )
    response.raise_for_status()

    text = response.text.strip()

    if not text:
        raise ValueError("官方來源回傳空白內容")

    try:
        return response.json()
    except Exception:
        raise ValueError(
            "官方來源沒有回傳 JSON。"
            "可能是網站限制、資料尚未更新或 API 格式變更。"
        )

# ==========================================
# 上市市場：抓指定日期權證行情
# ==========================================

def get_twse_warrant_codes(query_date):
    """
    證交所上市權證每日收盤行情彙總表。
    透過每日資料取得當日權證代號及名稱。
    """

    url = "https://www.twse.com.tw/rwd/zh/afterTrading/WRTAVOL"

    data = request_json(
        url,
        params={
            "date": query_date,
            "response": "json"
        }
    )

    rows = []

    # TWSE 回傳可能包含多個 tables
    tables = data.get("tables", [])

    for table in tables:
        fields = table.get("fields", [])
        records = table.get("data", [])

        if not fields or not records:
            continue

        field_text = "".join(str(x) for x in fields)

        if "權證代號" not in field_text:
            continue

        code_index = None
        name_index = None

        for i, field in enumerate(fields):
            f = clean_text(field)

            if "權證代號" in f:
                code_index = i

            if "權證名稱" in f or "權證簡稱" in f:
                name_index = i

        if code_index is None:
            continue

        for row in records:
            if len(row) <= code_index:
                continue

            code = clean_text(row[code_index])

            name = ""
            if name_index is not None and len(row) > name_index:
                name = clean_text(row[name_index])

            if code:
                rows.append({
                    "權證代號": code,
                    "權證名稱": name
                })

    # 部分版本可能使用 data 欄位
    if not rows and isinstance(data.get("data"), list):
        fields = data.get("fields", [])

        if fields:
            code_index = None
            name_index = None

            for i, field in enumerate(fields):
                f = clean_text(field)

                if "權證代號" in f:
                    code_index = i

                if "權證名稱" in f or "權證簡稱" in f:
                    name_index = i

            if code_index is not None:
                for row in data["data"]:
                    if len(row) <= code_index:
                        continue

                    code = clean_text(row[code_index])
                    name = ""

                    if name_index is not None and len(row) > name_index:
                        name = clean_text(row[name_index])

                    if code:
                        rows.append({
                            "權證代號": code,
                            "權證名稱": name
                        })

    if not rows:
        raise ValueError(
            "行情資料中找不到權證代號欄位或沒有資料。"
        )

    df = pd.DataFrame(rows)
    df = df.drop_duplicates(subset=["權證代號"])

    return df

def get_previous_trading_data(target_date):
    """
    向前尋找最近一個有權證行情資料的交易日。
    """

    target = datetime.strptime(target_date, "%Y%m%d").date()

    for offset in range(1, 11):
        previous = target - timedelta(days=offset)
        previous_str = previous.strftime("%Y%m%d")

        try:
            df = get_twse_warrant_codes(previous_str)

            if not df.empty:
                return previous_str, df

        except Exception:
            continue

    raise ValueError("找不到指定日期之前的上市權證交易日資料")

def query_twse(target_date):
    # 指定日資料
    today_df = get_twse_warrant_codes(target_date)

    # 前一個有資料的交易日
    previous_date, previous_df = get_previous_trading_data(target_date)

    today_codes = set(today_df["權證代號"].astype(str))
    previous_codes = set(previous_df["權證代號"].astype(str))

    # 當日首次出現的權證
    new_codes = today_codes - previous_codes

    result = today_df[
        today_df["權證代號"].astype(str).isin(new_codes)
    ].copy()

    result = result[
        result["權證名稱"].apply(is_taiwan50)
    ]

    result["市場"] = "上市"
    result["掛牌日期"] = target_date
    result["類型"] = result["權證名稱"].apply(
        lambda x: "認購" if "購" in x else (
            "認售" if "售" in x else "未辨識"
        )
    )

    return result, previous_date, len(today_df), len(new_codes)

# ==========================================
# 上櫃市場：官方 ListedDate
# ==========================================

def query_tpex(target_date):
    url = "https://www.tpex.org.tw/openapi/v1/tpex_warrant_issue"

    data = request_json(url)

    if not isinstance(data, list):
        raise ValueError("櫃買中心回傳格式不是資料列表")

    df = pd.DataFrame(data)

    required = ["ListedDate", "Code", "Name"]

    missing = [x for x in required if x not in df.columns]

    if missing:
        raise ValueError(
            "櫃買中心缺少必要欄位：" + ", ".join(missing)
        )

    df["掛牌日期標準化"] = df["ListedDate"].apply(normalize_date)

    result = df[
        (df["掛牌日期標準化"] == target_date) &
        (df["Name"].apply(is_taiwan50))
    ].copy()

    result["市場"] = "上櫃"
    result["權證代號"] = result["Code"].astype(str)
    result["權證名稱"] = result["Name"].astype(str)
    result["掛牌日期"] = target_date

    if "Type" in result.columns:
        result["類型"] = result["Type"].astype(str)
    else:
        result["類型"] = result["權證名稱"].apply(
            lambda x: "認購" if "購" in x else (
                "認售" if "售" in x else "未辨識"
            )
        )

    return result

# ==========================================
# 使用者介面
# ==========================================

selected_date = st.date_input(
    "選擇正式掛牌日期",
    value=date.today(),
    format="YYYY/MM/DD"
)

target_date = selected_date.strftime("%Y%m%d")

if st.button("查詢當日新掛牌台灣50權證", type="primary", use_container_width=True):

    st.divider()

    progress(5, "開始查詢")

    twse_result = pd.DataFrame()
    tpex_result = pd.DataFrame()

    twse_error = None
    tpex_error = None

    # 上市市場
    progress(15, "正在讀取證交所上市權證資料")

    try:
        twse_result, previous_date, total_twse, new_twse = query_twse(
            target_date
        )
        progress(45, "上市市場查詢完成")

    except Exception as e:
        twse_error = str(e)
        progress(45, "上市市場查詢發生錯誤")

    # 上櫃市場
    progress(55, "正在讀取櫃買中心上櫃權證資料")

    try:
        tpex_result = query_tpex(target_date)
        progress(85, "上櫃市場查詢完成")

    except Exception as e:
        tpex_error = str(e)
        progress(85, "上櫃市場查詢發生錯誤")

    # 合併結果
    all_results = []

    if not twse_result.empty:
        all_results.append(
            twse_result[[
                "市場", "權證代號", "權證名稱", "類型", "掛牌日期"
            ]]
        )

    if not tpex_result.empty:
        all_results.append(
            tpex_result[[
                "市場", "權證代號", "權證名稱", "類型", "掛牌日期"
            ]]
        )

    if all_results:
        final_df = pd.concat(
            all_results,
            ignore_index=True
        )
    else:
        final_df = pd.DataFrame(
            columns=[
                "市場", "權證代號", "權證名稱", "類型", "掛牌日期"
            ]
        )

    progress(100, "查詢流程結束")

    st.divider()

    st.subheader(f"查詢日期：{selected_date.strftime('%Y/%m/%d')}")

    # 資料來源狀態
    st.subheader("資料來源狀態")

    if twse_error:
        st.error("上市市場查詢失敗：" + twse_error)
    else:
        st.success(
            f"上市：成功取得當日行情 {total_twse:,} 筆；"
            f"與前一交易日比較新增 {new_twse:,} 個代號；"
            f"符合台灣50名稱 {len(twse_result):,} 筆。"
        )
        st.caption(
            f"比較日期：{previous_date} → {target_date}"
        )

    if tpex_error:
        st.error("上櫃市場查詢失敗：" + tpex_error)
    else:
        st.success(
            f"上櫃：成功取得 {len(tpex_result):,} 筆"
            f"符合指定掛牌日期及台灣50名稱的權證。"
        )

    if twse_error or tpex_error:
        st.warning(
            "至少一個市場無法確認，本次結果不完整，"
            "不能視為全市場完整查詢。"
        )

    st.divider()

    st.subheader("查詢結果")

    if final_df.empty:
        st.info(
            "目前沒有取得符合條件的權證，"
            "或官方來源未能確認資料。請先查看上方資料來源狀態。"
        )
    else:
        st.success(f"找到 {len(final_df)} 檔台灣50新掛牌權證")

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
            file_name=f"0050新掛牌權證_{target_date}.csv",
            mime="text/csv",
            use_container_width=True
        )

    st.caption(
        "資料來源：臺灣證券交易所、證券櫃檯買賣中心。"
        "上市市場以每日行情代號差集辨識新出現權證；"
        "上櫃市場使用官方 ListedDate 欄位。"
    )
