
import streamlit as st
import pandas as pd
import requests
import json
import re
from datetime import date
from io import StringIO

st.set_page_config(
    page_title="0050 新掛牌權證查詢器",
    page_icon="📈",
    layout="wide"
)

st.title("📈 0050 新掛牌權證查詢器")
st.caption("只查詢正式掛牌日期當天，名稱以「台灣50」開頭的認購／認售權證。")

HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json,text/plain,*/*"
}

TPEx_URL = "https://www.tpex.org.tw/openapi/v1/tpex_warrant_issue"
TWSE_URL = "https://openapi.twse.com.tw/v1/opendata/t187ap37_L"


def get_json(url):
    response = requests.get(
        url,
        headers=HEADERS,
        timeout=25
    )
    response.raise_for_status()

    text = response.text.strip()

    if not text:
        raise ValueError("官方來源回傳空資料")

    try:
        return response.json()
    except Exception:
        raise ValueError(
            "官方來源沒有回傳有效 JSON：" +
            text[:200]
        )


def to_dataframe(data):
    if isinstance(data, list):
        return pd.DataFrame(data)

    if isinstance(data, dict):
        for key in ["data", "aaData", "result", "records"]:
            if key in data and isinstance(data[key], list):
                return pd.DataFrame(data[key])

    raise ValueError("無法辨識官方資料結構")


def normalize_date(value):
    if pd.isna(value):
        return None

    value = str(value).strip()

    if not value:
        return None

    digits = re.sub(r"\D", "", value)

    if len(digits) == 7:
        year = int(digits[:3]) + 1911
        return f"{year}{digits[3:]}"

    if len(digits) == 8:
        return digits

    return None


def find_column(df, candidates):
    columns = list(df.columns)

    for candidate in candidates:
        for col in columns:
            if str(col).strip() == candidate:
                return col

    return None


def filter_taiwan50(df, name_col):
    if name_col is None:
        raise ValueError(
            "官方資料找不到權證名稱欄位。實際欄位：" +
            str(list(df.columns))
        )

    names = df[name_col].astype(str).str.strip()

    return df[
        names.str.startswith("台灣50", na=False)
    ].copy()


def query_tpex(selected_date):
    data = get_json(TPEx_URL)
    df = to_dataframe(data)

    name_col = find_column(
        df,
        ["權證中文名稱", "權證名稱", "證券名稱", "名稱"]
    )

    date_col = find_column(
        df,
        ["上櫃日期", "掛牌日期", "上市櫃日期"]
    )

    if name_col is None or date_col is None:
        raise ValueError(
            "櫃買中心欄位不符合預期。\n實際欄位：" +
            str(list(df.columns))
        )

    df = filter_taiwan50(df, name_col)

    df["_正式掛牌日期"] = df[date_col].apply(
        normalize_date
    )

    target = selected_date.strftime("%Y%m%d")

    result = df[
        df["_正式掛牌日期"] == target
    ].copy()

    result.insert(0, "市場", "上櫃")

    return result, len(df), list(df.columns)


def query_twse(selected_date):
    # TWSE t187ap37_L 是權證基本資料，
    # 沒有正式上市日期欄位。
    # 因此不能用出表日期或發行日冒充上市日。
    data = get_json(TWSE_URL)
    df = to_dataframe(data)

    name_col = find_column(
        df,
        ["權證簡稱", "權證名稱", "名稱"]
    )

    if name_col is None:
        raise ValueError(
            "證交所資料找不到權證名稱欄位。"
        )

    df = filter_taiwan50(df, name_col)

    raise ValueError(
        "已取得上市權證基本資料，共找到 " +
        str(len(df)) +
        " 筆台灣50名稱權證；"
        "但官方此資料表沒有正式上市日期欄位，"
        "不能確認指定日期的新掛牌名單。"
    )


selected_date = st.date_input(
    "選擇正式掛牌日期",
    value=date.today(),
    format="YYYY/MM/DD"
)

if st.button(
    "查詢當日新掛牌台灣50權證",
    type="primary",
    use_container_width=True
):

    st.divider()

    target = selected_date.strftime("%Y%m%d")

    st.subheader(
        "查詢日期：" +
        selected_date.strftime("%Y/%m/%d")
    )

    results = []
    errors = []

    progress = st.progress(0)

    # 查詢上市市場
    st.info("正在讀取證交所上市權證資料...")

    try:
        twse_result, twse_count, twse_columns = query_twse(
            selected_date
        )
        results.append(twse_result)
        st.success(
            "上市市場查詢成功：" +
            str(len(twse_result)) +
            " 筆"
        )

    except Exception as e:
        errors.append("上市市場：" + str(e))
        st.error("上市市場無法確認：" + str(e))

    progress.progress(50)

    # 查詢上櫃市場
    st.info("正在讀取櫃買中心上櫃權證資料...")

    try:
        tpex_result, tpex_count, tpex_columns = query_tpex(
            selected_date
        )

        results.append(tpex_result)

        st.success(
            "上櫃市場查詢成功：" +
            str(len(tpex_result)) +
            " 筆"
        )

    except Exception as e:
        errors.append("上櫃市場：" + str(e))
        st.error("上櫃市場查詢失敗：" + str(e))

    progress.progress(100)

    st.divider()

    if results:
        final_df = pd.concat(
            results,
            ignore_index=True
        )

        st.subheader("查詢結果")

        if len(final_df) > 0:
            st.success(
                "找到 " +
                str(len(final_df)) +
                " 筆符合條件的資料。"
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
                file_name=f"台灣50新掛牌權證_{target}.csv",
                mime="text/csv"
            )

        else:
            st.warning(
                "目前成功取得的資料中，"
                "沒有找到符合條件的權證。"
            )

    if errors:
        st.error(
            "至少一個市場無法確認，"
            "因此本次不能視為全市場完整查詢。"
        )

        with st.expander("查看錯誤細節"):
            for error in errors:
                st.write(error)

    st.caption(
        "篩選條件：名稱以台灣50開頭，"
        "正式掛牌日期必須等於選擇日期。"
    )

st.divider()

st.caption(
    "資料來源：臺灣證券交易所 TWSE、"
    "證券櫃檯買賣中心 TPEx。"
)
