
import streamlit as st
import pandas as pd
import requests
from datetime import date

st.set_page_config(
    page_title="0050 新掛牌權證查詢器",
    page_icon="📊",
    layout="wide"
)

st.title("0050 新掛牌權證查詢器")
st.caption("自動查詢指定日期正式掛牌、名稱以「台灣50」開頭的認購／認售權證")

st.info(
    "篩選規則：名稱必須以「台灣50」開頭；"
    "依正式上市日／上櫃日判斷；同時查詢兩個市場。"
    "不使用發行日代替掛牌日。"
)

target_date = st.date_input(
    "選擇正式掛牌日期",
    value=date.today()
)

target_ymd = target_date.strftime("%Y%m%d")

def get_json(url):
    r = requests.get(
        url,
        headers={
            "User-Agent": "Mozilla/5.0",
            "Accept": "application/json"
        },
        timeout=30
    )
    r.raise_for_status()
    return r.json()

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

def update_progress(value, message):
    progress_label.markdown(f"**{value}%｜{message}**")
    progress_bar.progress(value)

st.divider()

if st.button(
    "查詢當日新掛牌台灣50權證",
    type="primary",
    use_container_width=True
):
    results = []
    errors = []
    diagnostics_data = {}

    progress_label = st.empty()
    progress_bar = st.progress(0)
    status = st.empty()

    status.info("開始查詢官方資料...")

    # =================================
    # 第一階段：證交所上市市場
    # =================================

    update_progress(5, "開始讀取證交所上市權證資料")

    try:
        url = "https://openapi.twse.com.tw/v1/opendata/t187ap37_L"
        data = get_json(url)
        df = pd.DataFrame(data)

        diagnostics_data["上市原始資料筆數"] = len(df)
        diagnostics_data["上市官方欄位"] = list(df.columns)

        name_col = find_column(
            df, ["權證簡稱", "權證名稱"]
        )

        listed_col = find_column(
            df, ["上市日期", "正式上市日期"]
        )

        if not name_col:
            raise ValueError("找不到權證名稱欄位")

        if not listed_col:
            raise ValueError(
                "基本資料沒有正式上市日期欄位，"
                "不可使用出表日期或發行日期代替。"
            )

        df["_listed"] = df[listed_col].apply(normalize_date)

        selected = df[
            df[name_col].astype(str).str.startswith("台灣50")
            & (df["_listed"] == target_ymd)
        ]

        columns = {
            "權證代號": find_column(df, ["權證代號"]),
            "權證名稱": name_col,
            "認購／認售": find_column(df, ["權證類型"]),
            "標的代號": find_column(df, ["標的證券/指數"]),
            "履約價": find_column(df, ["最新履約價格(元)/履約指數"]),
            "執行比例": find_column(df, ["最新標的履約配發數量(每仟單位權證)"]),
            "到期日": find_column(df, ["履約截止日"]),
            "掛牌日期": listed_col
        }

        for _, row in selected.iterrows():
            results.append({
                "市場": "上市",
                **{
                    key: row.get(col, "") if col else ""
                    for key, col in columns.items()
                }
            })

        diagnostics_data["上市符合筆數"] = len(selected)
        st.success(f"上市：取得 {len(df):,} 筆，符合 {len(selected)} 筆")

    except Exception as e:
        errors.append(f"上市市場：{type(e).__name__}: {e}")
        diagnostics_data["上市錯誤"] = repr(e)
        st.error(f"上市市場查詢失敗：{e}")

    update_progress(40, "上市市場查詢階段完成")

    # =================================
    # 第二階段：櫃買中心上櫃市場
    # =================================

    update_progress(45, "正在讀取櫃買中心上櫃權證資料")

    try:
        url = "https://www.tpex.org.tw/openapi/v1/tpex_warrant_issue"
        data = get_json(url)
        df = pd.DataFrame(data)

        diagnostics_data["上櫃原始資料筆數"] = len(df)
        diagnostics_data["上櫃官方欄位"] = list(df.columns)

        name_col = find_column(df, ["Name"])
        listed_col = find_column(df, ["ListedDate"])

        if not name_col:
            raise ValueError("上櫃資料找不到 Name 欄位")

        if not listed_col:
            raise ValueError("上櫃資料找不到 ListedDate 欄位")

        df["_listed"] = df[listed_col].apply(normalize_date)

        selected = df[
            df[name_col].astype(str).str.startswith("台灣50")
            & (df["_listed"] == target_ymd)
        ]

        columns = {
            "權證代號": find_column(df, ["Code"]),
            "權證名稱": name_col,
            "認購／認售": find_column(df, ["Type"]),
            "標的代號": find_column(df, ["UnderlyingStockCode"]),
            "履約價": find_column(df, ["LatestExercisePrice"]),
            "執行比例": find_column(df, ["LatestExerciseRatio"]),
            "到期日": find_column(df, ["ExpiryDate"]),
            "掛牌日期": listed_col
        }

        for _, row in selected.iterrows():
            results.append({
                "市場": "上櫃",
                **{
                    key: row.get(col, "") if col else ""
                    for key, col in columns.items()
                }
            })

        diagnostics_data["上櫃符合筆數"] = len(selected)
        st.success(f"上櫃：取得 {len(df):,} 筆，符合 {len(selected)} 筆")

    except Exception as e:
        errors.append(f"上櫃市場：{type(e).__name__}: {e}")
        diagnostics_data["上櫃錯誤"] = repr(e)
        st.error(f"上櫃市場查詢失敗：{e}")

    update_progress(80, "兩個市場資料讀取完成，正在整理結果")

    # =================================
    # 第三階段：整理結果
    # =================================

    st.divider()
    st.header(f"查詢日期：{target_date}")

    if results:
        result_df = pd.DataFrame(results)

        result_df = result_df.sort_values(
            ["市場", "權證代號"],
            na_position="last"
        )

        st.success(f"找到 {len(result_df)} 檔符合條件的權證")

        st.dataframe(
            result_df,
            use_container_width=True,
            hide_index=True
        )

        csv_data = result_df.to_csv(
            index=False,
            encoding="utf-8-sig"
        )

        st.download_button(
            "下載 CSV",
            data=csv_data,
            file_name=f"0050新掛牌權證_{target_ymd}.csv",
            mime="text/csv",
            use_container_width=True
        )

    elif not errors:
        st.info("兩個市場均成功取得資料，但當日沒有符合條件的權證。")

    if errors:
        st.warning(
            "至少一個市場無法確認，結果不能視為完整的全市場查詢。"
        )

    # =================================
    # 第四階段：資料來源狀態與診斷
    # =================================

    st.header("資料來源狀態")

    if "上市錯誤" not in diagnostics_data:
        st.success(
            f"上市：符合 {diagnostics_data.get('上市符合筆數', 0)} 筆"
        )
    else:
        st.error("上市：無法確認當日正式掛牌清單")

    if "上櫃錯誤" not in diagnostics_data:
        st.success(
            f"上櫃：符合 {diagnostics_data.get('上櫃符合筆數', 0)} 筆"
        )
    else:
        st.error("上櫃：查詢失敗")

    with st.expander("展開原始欄位診斷（排錯用）"):
        for key, value in diagnostics_data.items():
            st.markdown(f"**{key}**")
            st.write(value)

        if errors:
            st.subheader("錯誤細節")
            for error in errors:
                st.code(error)
        else:
            st.success("沒有發現資料來源錯誤")

    update_progress(100, "查詢流程結束")
    status.success("查詢流程結束。")
