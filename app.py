import streamlit as st
import pandas as pd
import requests
from datetime import date

st.set_page_config(page_title="0050 新掛牌權證", page_icon="📈", layout="wide")

SOURCES = [
    ("上市", "https://openapi.twse.com.tw/v1/opendata/t187ap37_L"),
    ("上櫃", "https://www.tpex.org.tw/openapi/v1/tpex_warrant_issue"),
]
HEADERS = {"User-Agent": "Mozilla/5.0"}


def fetch(url):
    response = requests.get(url, headers=HEADERS, timeout=30)
    response.raise_for_status()
    data = response.json()
    if isinstance(data, dict):
        for key in ("data", "result", "results", "aaData"):
            if isinstance(data.get(key), list):
                return data[key]
    if not isinstance(data, list):
        raise ValueError("官方回傳格式不是預期的資料清單")
    return data


def norm(value):
    return str(value).strip().replace(" ", "").replace("_", "").replace("-", "").lower()


def get_value(row, aliases):
    fields = {norm(k): v for k, v in row.items()}
    for alias in aliases:
        if norm(alias) in fields:
            return fields[norm(alias)]
    for field, value in fields.items():
        if any(norm(alias) in field for alias in aliases):
            return value
    return ""


def parse_date(value):
    s = str(value).strip().replace("/", "").replace("-", "").replace(".", "")
    if len(s) == 7 and s[:3].isdigit():
        s = str(int(s[:3]) + 1911) + s[3:]
    try:
        if len(s) >= 8 and s[:8].isdigit():
            return date(int(s[:4]), int(s[4:6]), int(s[6:8]))
    except ValueError:
        pass
    return None


def parse_records(records, market, chosen_date):
    output = []
    for row in records:
        underlying_code = str(get_value(row, [
            "標的代碼", "標的證券代號", "標的股票代號", "權證標的代碼"
        ])).strip()
        underlying_name = str(get_value(row, [
            "標的名稱", "標的證券名稱", "標的股票名稱"
        ])).strip()

        if (
            underlying_code != "0050"
            and "元大台灣50" not in underlying_name
            and "元大台灣 50" not in underlying_name
        ):
            continue

        listing_raw = get_value(row, ["上市日期", "上櫃日期", "掛牌日期"])
        if parse_date(listing_raw) != chosen_date:
            continue

        warrant_name = str(get_value(row, [
            "權證名稱", "名稱", "權證簡稱", "證券名稱"
        ]))
        type_text = str(get_value(row, [
            "權證類型", "權證型態", "認購售", "認購(售)", "類型"
        ])) + warrant_name

        if any(word in type_text for word in ["認售", "售", "Put", "PUT"]):
            warrant_type = "認售"
        elif any(word in type_text for word in ["認購", "購", "Call", "CALL"]):
            warrant_type = "認購"
        else:
            warrant_type = "未判定"

        output.append({
            "市場": market,
            "類型": warrant_type,
            "權證代號": get_value(row, ["權證代號", "證券代號", "代號"]),
            "權證名稱": warrant_name,
            "發行商": get_value(row, ["發行人名稱", "發行商", "發行機構", "發行人"]),
            "履約價": get_value(row, ["履約價", "行使價格"]),
            "執行比例": get_value(row, ["行使比例", "執行比例", "行使比率"]),
            "到期日": get_value(row, ["到期日", "最後交易日"]),
            "掛牌日期": listing_raw
        })
    return output


st.title("📈 0050 新掛牌權證查詢")
st.caption("選擇日期，只列出當天新掛牌的0050認購／認售權證。")
chosen_date = st.date_input("掛牌日期", value=date.today())

if st.button("查詢", type="primary", use_container_width=True):
    progress = st.progress(0, text="準備查詢…")
    status = st.empty()
    results = []
    errors = []

    status.info("正在準備連線…")
    progress.progress(5, text="5%｜準備連線")

    status.info("正在讀取證交所上市權證資料…")
    try:
        twse_records = fetch(SOURCES[0][1])
        progress.progress(25, text="25%｜已取得證交所資料")
        status.info(f"證交所取得 {len(twse_records):,} 筆，正在篩選…")
        results.extend(parse_records(twse_records, "上市", chosen_date))
        progress.progress(45, text="45%｜上市權證篩選完成")
    except Exception as error:
        errors.append(f"證交所資料讀取失敗：{error}")
        progress.progress(45, text="45%｜證交所階段結束（有錯誤）")

    status.info("正在讀取櫃買中心上櫃權證資料…")
    try:
        tpex_records = fetch(SOURCES[1][1])
        progress.progress(70, text="70%｜已取得櫃買中心資料")
        status.info(f"櫃買中心取得 {len(tpex_records):,} 筆，正在篩選…")
        results.extend(parse_records(tpex_records, "上櫃", chosen_date))
        progress.progress(90, text="90%｜上櫃權證篩選完成")
    except Exception as error:
        errors.append(f"櫃買中心資料讀取失敗：{error}")
        progress.progress(90, text="90%｜櫃買中心階段結束（有錯誤）")

    for message in errors:
        st.warning(message)

    progress.progress(100, text="100%｜查詢流程完成")
    status.success("資料整理完成。")

    if results:
        df = pd.DataFrame(results).sort_values(["市場", "類型", "權證代號"])

        col1, col2, col3 = st.columns(3)
        col1.metric("新掛牌總數", len(df))
        col2.metric("認購權證", int((df["類型"] == "認購").sum()))
        col3.metric("認售權證", int((df["類型"] == "認售").sum()))

        def color_type(series):
            return [
                "color:#16a34a;font-weight:bold" if value == "認購"
                else "color:#dc2626;font-weight:bold" if value == "認售"
                else ""
                for value in series
            ]

        st.dataframe(
            df.style.apply(color_type, subset=["類型"]),
            use_container_width=True,
            hide_index=True
        )
        st.download_button(
            "下載 CSV",
            df.to_csv(index=False).encode("utf-8-sig"),
            file_name=f"0050_warrants_{chosen_date}.csv",
            mime="text/csv",
            use_container_width=True
        )
    elif not errors:
        st.info("這個日期沒有找到符合條件的新掛牌0050權證。")
    else:
        st.error("資料來源發生錯誤，因此結果可能不完整。請查看上方錯誤訊息。")

with st.expander("資料來源與限制"):
    st.write("""
    - 上市：證交所權證基本資料 OpenAPI。
    - 上櫃：櫃買中心權證發行基本資料 OpenAPI。
    - 以官方資料中的上市／上櫃日期篩選。
    - 進度百分比代表查詢階段，不是精確下載百分比。
    - 官方基本資料若只保留現行有效商品，過去已到期或終止掛牌的權證可能無法回溯查到。
    - 官方 API 欄位若變動，程式可能需要更新。
    """)
