
import streamlit as st
import pandas as pd
import requests
from datetime import date
from io import BytesIO

st.set_page_config(
    page_title="0050 新掛牌權證查詢器",
    page_icon="📊",
    layout="wide"
)

st.title("0050 新掛牌權證查詢器")
st.caption("查詢指定日期正式掛牌、名稱以「台灣50」開頭的認購／認售權證")

st.info(
    "篩選條件：權證名稱以「台灣50」開頭；"
    "必須符合正式掛牌日期；同時查詢上市及上櫃市場。"
)

target_date = st.date_input(
    "選擇正式掛牌日期",
    value=date.today()
)

target_ymd = target_date.strftime("%Y%m%d")

st.divider()

def get_json(url):
    response = requests.get(
        url,
        headers={
            "User-Agent": "Mozilla/5.0",
            "Accept": "application/json"
        },
        timeout=30
    )
    response.raise_for_status()
    return response.json()

def normalize_date(value):
    if value is None:
        return ""

    s = str(value).strip()
    s = s.replace("/", "").replace("-", "")

    if s.endswith(".0"):
        s = s[:-2]

    if len(s) == 7 and s.isdigit():
        return str(int(s[:3]) + 1911) + s[3:]

    if len(s) >= 8 and s[:8].isdigit():
        return s[:8]

    return s

def find_column(df, candidates):
    for col in candidates:
        if col in df.columns:
            return col
    return None

def make_result(market, row, columns):
    def value(key):
        col = columns.get(key)
        return row.get(col, "") if col else ""

    return {
        "市場": market,
        "權證代號": value("code"),
        "權證名稱": value("name"),
        "認購／認售": value("type"),
        "標的代號": value("underlying"),
        "履約價": value("strike"),
        "執行比例": value("ratio"),
        "到期日": value("expiry"),
        "發行商": value("issuer"),
        "正式掛牌日": value("listed")
    }

if st.button("查詢當日新掛牌台灣50權證", type="primary", use_container_width=True):

    progress = st.progress(0)
    status = st.empty()

    source_status = st.container()
    diagnostics = st.expander("展開原始欄位診斷（排錯用）")

    results = []
    errors = []
    diagnostics_data = {}

    # =========================
    # 第一階段：上市市場
    # =========================

    status.info("正在讀取證交所上市權證資料...")
    progress.progress(10)

    try:
        # 這是上市權證基本資料，不含正式上市日期
        url = "https://openapi.twse.com.tw/v1/opendata/t187ap37_L"
        data = get_json(url)
        df = pd.DataFrame(data)

        diagnostics_data["上市市場欄位"] = list(df.columns)

        name_col = find_column(
            df, ["權證簡稱", "權證名稱"]
        )

        # 不使用出表日期、發行日期替代上市日期
        listed_col = find_column(
            df, ["上市日期", "正式上市日期"]
        )

        if not name_col:
            raise ValueError("找不到權證名稱欄位")

        if not listed_col:
            raise ValueError(
                "證交所免費基本資料沒有正式上市日期欄位。"
                "不能用出表日期或發行日期代替。"
            )

        df["_listed"] = df[listed_col].apply(normalize_date)

        selected = df[
            df[name_col].astype(str).str.startswith("台灣50")
            & (df["_listed"] == target_ymd)
        ]

        columns = {
            "code": find_column(df, ["權證代號"]),
            "name": name_col,
            "type": find_column(df, ["權證類型"]),
            "underlying": find_column(df, ["標的證券/指數"]),
            "strike": find_column(df, ["最新履約價格(元)/履約指數"]),
            "ratio": find_column(df, ["最新標的履約配發數量(每仟單位權證)"]),
            "expiry": find_column(df, ["履約截止日"]),
            "issuer": None,
            "listed": listed_col
        }

        for _, row in selected.iterrows():
            results.append(make_result("上市", row, columns))

        diagnostics_data["上市符合筆數"] = len(selected)
        diagnostics_data["上市原始資料筆數"] = len(df)

    except Exception as e:
        errors.append("上市市場：" + repr(e))
        diagnostics_data["上市錯誤"] = repr(e)

    progress.progress(45)

    # =========================
    # 第二階段：上櫃市場
    # =========================

    status.info("正在讀取櫃買中心上櫃權證資料...")

    try:
        url = "https://www.tpex.org.tw/openapi/v1/tpex_warrant_issue"
        data = get_json(url)
        df = pd.DataFrame(data)

        diagnostics_data["上櫃市場欄位"] = list(df.columns)

        name_col = find_column(df, ["Name"])
        listed_col = find_column(df, ["ListedDate"])

        if not name_col:
            raise ValueError("找不到 Name 欄位")

        if not listed_col:
            raise ValueError("找不到 ListedDate 正式掛牌日期欄位")

        df["_listed"] = df[listed_col].apply(normalize_date)

        selected = df[
            df[name_col].astype(str).str.startswith("台灣50")
            & (df["_listed"] == target_ymd)
        ]

        columns = {
            "code": find_column(df, ["Code"]),
            "name": name_col,
            "type": find_column(df, ["Type"]),
            "underlying": find_column(df, ["UnderlyingStockCode"]),
            "strike": find_column(df, ["LatestExercisePrice"]),
            "ratio": find_column(df, ["LatestExerciseRatio"]),
            "expiry": find_column(df, ["ExpiryDate"]),
            "issuer": find_column(df, ["IssuerName"]),
            "listed": listed_col
        }

        for _, row in selected.iterrows():
            results.append(make_result("上櫃", row, columns))

        diagnostics_data["上櫃符合筆數"] = len(selected)
        diagnostics_data["上櫃原始資料筆數"] = len(df)

    except Exception as e:
        errors.append("上櫃市場：" + repr(e))
        diagnostics_data["上櫃錯誤"] = repr(e)

    progress.progress(80)
    status.info("正在整理查詢結果...")

    # =========================
    # 第三階段：結果整理
    # =========================

    result_df = pd.DataFrame(results)

    with source_status:
        st.subheader("資料來源狀態")

        if "上市錯誤" not in diagnostics_data:
            st.success(
                f"上市：查詢成功，符合 {diagnostics_data.get('上市符合筆數', 0)} 筆"
            )
        else:
            st.error("上市：無法確認正式掛牌日期")
            st.caption(diagnostics_data["上市錯誤"])

        if "上櫃錯誤" not in diagnostics_data:
            st.success(
                f"上櫃：取得 {diagnostics_data.get('上櫃原始資料筆數', 0):,} 筆，"
                f"符合 {diagnostics_data.get('上櫃符合筆數', 0)} 筆"
            )
        else:
            st.error("上櫃：查詢失敗")
            st.caption(diagnostics_data["上櫃錯誤"])

    progress.progress(95)

    st.divider()
    st.header(f"查詢日期：{target_date}")

    if not result_df.empty:
        st.success(f"目前找到 {len(result_df)} 檔符合條件的權證")

        st.dataframe(
            result_df,
            use_container_width=True,
            hide_index=True
        )

        csv = result_df.to_csv(
            index=False,
            encoding="utf-8-sig"
        )

        st.download_button(
            "下載 CSV",
            data=csv,
            file_name=f"0050新掛牌權證_{target_ymd}.csv",
            mime="text/csv",
            use_container_width=True
        )

    elif not errors:
        st.info("兩個市場均查詢成功，但當日沒有符合條件的權證。")

    else:
        st.warning(
            "至少一個市場無法確認，這次結果不能視為全市場完整清單。"
        )

    with diagnostics:
        st.subheader("原始資料診斷")
        for key, value in diagnostics_data.items():
            st.write(f"**{key}**")
            st.write(value)

        st.subheader("錯誤明細")
        if errors:
            for error in errors:
                st.code(error)
        else:
            st.success("沒有查詢錯誤")

    progress.progress(100)
    status.success("查詢流程結束。")
