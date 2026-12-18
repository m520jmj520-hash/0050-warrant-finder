import time
from datetime import date, datetime
from typing import Any

import pandas as pd
import requests
import streamlit as st

st.set_page_config(
    page_title="0050 新掛牌權證查詢",
    page_icon="📈",
    layout="wide",
)

# 官方公開資料來源
TWSE_URL = "https://openapi.twse.com.tw/v1/opendata/t187ap37_L"
TPEX_URLS = [
    "https://www.tpex.org.tw/openapi/v1/tpex_warrant_issue",
    "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap37_O",
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; WarrantResearch/2.0)",
    "Accept": "application/json,text/plain,*/*",
}


def clean(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def key(value: Any) -> str:
    return (
        clean(value)
        .replace(" ", "")
        .replace("_", "")
        .replace("-", "")
        .replace("（", "(")
        .replace("）", ")")
        .lower()
    )


def unwrap_json(data: Any) -> list:
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for name in ("data", "result", "results", "aaData", "records"):
            value = data.get(name)
            if isinstance(value, list):
                return value
    raise ValueError("API 回傳格式不是資料清單")


def request_json(url: str, timeout: int = 60, retries: int = 2) -> list:
    last_error = None
    session = requests.Session()
    session.headers.update(HEADERS)

    for attempt in range(retries + 1):
        try:
            response = session.get(url, timeout=(12, timeout))
            response.raise_for_status()
            return unwrap_json(response.json())
        except Exception as exc:
            last_error = exc
            if attempt < retries:
                time.sleep(2 * (attempt + 1))

    raise RuntimeError(f"{type(last_error).__name__}: {last_error}")


def value_from(row: dict, aliases: list[str]) -> str:
    normalized = {key(k): v for k, v in row.items()}
    alias_keys = [key(a) for a in aliases]

    for alias in alias_keys:
        if alias in normalized:
            return clean(normalized[alias])

    for field, value in normalized.items():
        for alias in alias_keys:
            if alias and (alias in field or field in alias):
                if clean(value):
                    return clean(value)
    return ""


def parse_date(raw: Any):
    s = clean(raw)
    if not s:
        return None

    # 支援 2026/12/17、20261217、115年12月17日、民國115/12/17
    s = s.replace("民國", "").replace("年", "/").replace("月", "/").replace("日", "")
    s = s.replace("-", "/").replace(".", "/").strip()

    if "/" in s:
        parts = [p for p in s.split("/") if p]
        if len(parts) >= 3:
            try:
                year, month, day = map(int, parts[:3])
                if year < 1911:
                    year += 1911
                return date(year, month, day)
            except ValueError:
                return None

    digits = "".join(ch for ch in s if ch.isdigit())
    try:
        if len(digits) == 8:
            return date(int(digits[:4]), int(digits[4:6]), int(digits[6:8]))
        if len(digits) == 7:
            return date(int(digits[:3]) + 1911, int(digits[3:5]), int(digits[5:7]))
    except ValueError:
        return None
    return None


def classify_type(row: dict, warrant_name: str) -> str:
    raw = " ".join([
        value_from(row, ["權證類型", "權證型態", "認購售", "認購(售)", "類型", "權證種類"]),
        warrant_name,
    ]).upper()

    # 先判認售，避免「認購售」等欄位誤判
    if "認售" in raw or "PUT" in raw or "售" in raw:
        return "認售"
    if "認購" in raw or "CALL" in raw or "購" in raw:
        return "認購"
    return "未判定"


def parse_records(records: list, market: str, selected_date: date) -> list:
    found = []

    for row in records:
        if not isinstance(row, dict):
            continue

        # Official TPEx fields include「權證中文名稱」and「上櫃日期」.
        # TWSE may use「權證簡稱」or「權證名稱」.
        warrant_name = value_from(row, [
            "權證中文名稱", "權證簡稱", "權證名稱",
            "證券名稱", "有價證券名稱", "名稱",
        ])

        # User's intended rule: warrant name starts with「台灣50」.
        # Do NOT filter on the underlying security code 0050 here.
        normalized_name = (
            warrant_name.replace(" ", "")
            .replace("　", "")
            .replace("臺灣", "台灣")
            .replace("台灣５０", "台灣50")
        )
        if not normalized_name.startswith("台灣50"):
            continue

        listing_raw = value_from(row, [
            "上市日期", "上櫃日期", "掛牌日期", "上市(櫃)日期",
            "發行上市日期", "掛牌日",
        ])
        if parse_date(listing_raw) != selected_date:
            continue

        warrant_code = value_from(row, [
            "權證代號", "證券代號", "代號", "有價證券代號",
        ])

        underlying_code = value_from(row, [
            "標的證券代號", "標的代碼", "標的股票代號",
            "權證標的代碼", "標的代號",
        ]).replace(" ", "")

        underlying_name = value_from(row, [
            "標的證券名稱", "標的名稱", "標的股票名稱",
            "標的證券簡稱", "標的",
        ])

        found.append({
            "市場": market,
            "類型": classify_type(row, warrant_name),
            "權證代號": warrant_code,
            "權證名稱": warrant_name,
            "標的代號": underlying_code,
            "標的名稱": underlying_name,
            "發行商": value_from(row, [
                "發行人名稱", "發行商", "發行機構", "發行人", "券商名稱",
            ]),
            "履約價": value_from(row, [
                "最新履約價格", "最新履約價", "履約價格", "履約價", "行使價格",
            ]),
            "執行比例": value_from(row, [
                "最新行使比例", "最新行使比率", "行使比例",
                "執行比例", "行使比率",
            ]),
            "到期日": value_from(row, [
                "到期(履約截止)日期", "到期日", "最後交易日", "最後交易日期",
            ]),
            "掛牌日期": listing_raw,
        })

    return found


def fetch_tpex() -> tuple[list, str]:
    errors = []
    for url in TPEX_URLS:
        try:
            rows = request_json(url, timeout=60, retries=1)
            if rows:
                return rows, url
        except Exception as exc:
            errors.append(f"{url} → {exc}")
    raise RuntimeError("；".join(errors))


st.title("📈 台灣50 新掛牌權證查詢")
st.caption("依指定日期篩選權證簡稱以「台灣50」開頭的新掛牌認購／認售權證，分別查詢上市與上櫃資料。")

selected_date = st.date_input("掛牌日期", value=date.today(), format="YYYY/MM/DD")

st.info(
    "篩選規則：權證簡稱必須以「台灣50」開頭；不是用標的代號 0050 篩選。資料來源是交易所／櫃買中心公開資料。若官方來源當下逾時，"
    "該市場會標示查詢失敗，不會把不完整結果當成完整結果。"
)

if st.button("查詢 0050 新掛牌權證", type="primary", use_container_width=True):
    progress = st.progress(0, text="0%｜準備查詢")
    status = st.empty()
    all_rows = []
    market_status = []

    # 上市
    status.info("正在連線證交所上市權證資料…")
    progress.progress(10, text="10%｜連線證交所")
    try:
        twse_rows = request_json(TWSE_URL, timeout=45, retries=2)
        progress.progress(40, text="40%｜上市資料取得完成，正在篩選")
        matched = parse_records(twse_rows, "上市", selected_date)
        all_rows.extend(matched)
        market_status.append(("上市", True, len(twse_rows), len(matched), ""))
    except Exception as exc:
        market_status.append(("上市", False, 0, 0, str(exc)))

    # 上櫃
    status.info("正在連線櫃買中心上櫃權證資料…")
    progress.progress(55, text="55%｜連線櫃買中心")
    try:
        tpex_rows, used_url = fetch_tpex()
        progress.progress(80, text="80%｜上櫃資料取得完成，正在篩選")
        matched = parse_records(tpex_rows, "上櫃", selected_date)
        all_rows.extend(matched)
        market_status.append(("上櫃", True, len(tpex_rows), len(matched), f"來源：{used_url}"))
    except Exception as exc:
        market_status.append(("上櫃", False, 0, 0, str(exc)))

    progress.progress(95, text="95%｜整理查詢結果")

    st.subheader("資料來源狀態")
    for market, ok, total, matched, detail in market_status:
        if ok:
            st.success(f"{market}：成功取得 {total:,} 筆原始資料，符合日期與 0050 條件 {matched} 筆。 {detail}")
        else:
            st.error(f"{market}：讀取失敗。{detail}")

    successful_markets = sum(1 for item in market_status if item[1])
    progress.progress(100, text="100%｜查詢流程結束")

    if all_rows:
        df = pd.DataFrame(all_rows)
        df = df.drop_duplicates(subset=["市場", "權證代號"], keep="first")
        type_order = {"認購": 0, "認售": 1, "未判定": 2}
        df["_排序"] = df["類型"].map(type_order).fillna(3)
        df = df.sort_values(["市場", "_排序", "權證代號"]).drop(columns=["_排序"])

        a, b, c = st.columns(3)
        a.metric("找到權證", len(df))
        b.metric("認購", int((df["類型"] == "認購").sum()))
        c.metric("認售", int((df["類型"] == "認售").sum()))

        def type_style(series):
            return [
                "color:#22c55e;font-weight:700" if x == "認購"
                else "color:#ef4444;font-weight:700" if x == "認售"
                else ""
                for x in series
            ]

        st.dataframe(
            df.style.apply(type_style, subset=["類型"]),
            use_container_width=True,
            hide_index=True,
        )
        st.download_button(
            "下載查詢結果 CSV",
            data=df.to_csv(index=False).encode("utf-8-sig"),
            file_name=f"taiwan50_warrants_{selected_date:%Y%m%d}.csv",
            mime="text/csv",
            use_container_width=True,
        )
    elif successful_markets == 2:
        st.warning("兩個市場都成功取得資料，但沒有找到該日期權證簡稱以「台灣50」開頭的新品。請確認日期或官方資料欄位。")
    else:
        st.warning("至少一個市場資料來源失敗；目前沒有找到結果，不能據此判定當天沒有新掛牌的「台灣50」權證。")

with st.expander("資料來源與使用限制"):
    st.markdown(
        """
        - 上市：證交所公開權證資料。
        - 上櫃：櫃買中心 OpenAPI 權證發行基本資料；若第一來源連線失敗，會嘗試備援端點。
        - 篩選依據是權證中文名稱以「台灣50」開頭，不再要求標的代號等於 0050。
        - 日期比對使用官方資料的上市／上櫃日期。
        - 進度百分比代表處理階段，不代表下載資料量的精確百分比。
        - 官方資料欄位或 API 若調整，程式仍可能需要更新。
        - 若官方 API 暫時無法連線，請稍後重試；失敗市場不會被當成「查無資料」。
        """
    )
    st.markdown(
        "[證交所上市權證每日收盤行情](https://www.twse.com.tw/zh/products/securities/warrant/infomation/stock.html)"
        " ｜ "
        "[櫃買中心 OpenAPI](https://www.tpex.org.tw/openapi/)"
    )
