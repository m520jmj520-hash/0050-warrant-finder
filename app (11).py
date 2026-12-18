import re
import time
from datetime import date
from typing import Any

import pandas as pd
import requests
import streamlit as st

st.set_page_config(page_title="台灣50新掛牌權證查詢", page_icon="📈", layout="wide")

TWSE_URL = "https://openapi.twse.com.tw/v1/opendata/t187ap37_L"
TPEX_URL = "https://www.tpex.org.tw/openapi/v1/tpex_warrant_issue"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
    "Accept": "application/json,text/plain,*/*",
}

# 僅接受明確的「正式掛牌日期」欄位；絕不以發行日、到期日代替。
LISTING_KEYS = [
    "上市日期", "上櫃日期", "掛牌日期", "上市(櫃)日期", "上市櫃日期",
    "上市日", "上櫃日", "掛牌日", "上市日期(年月日)", "上櫃日期(年月日)",
    "上市日期(民國)", "上櫃日期(民國)", "掛牌日期(民國)",
]
NAME_KEYS = ["權證中文名稱", "權證簡稱", "權證名稱", "證券名稱", "有價證券名稱", "名稱"]
CODE_KEYS = ["權證代號", "證券代號", "有價證券代號", "代號"]
ISSUER_KEYS = ["發行人名稱", "發行商", "發行機構", "發行人", "券商名稱"]
STRIKE_KEYS = ["最新履約價格", "最新履約價", "履約價格", "履約價", "行使價格"]
RATIO_KEYS = ["最新行使比例", "最新行使比率", "行使比例", "執行比例", "行使比率"]
EXPIRY_KEYS = ["到期日", "到期(履約截止)日期", "最後交易日", "最後交易日期"]


def clean(v: Any) -> str:
    if v is None:
        return ""
    return str(v).strip()


def norm(v: Any) -> str:
    return (clean(v).replace("臺", "台").replace("　", "").replace(" ", "")
            .replace("（", "(").replace("）", ")").replace("_", "").lower())


def unwrap(data: Any) -> list:
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("data", "result", "results", "aaData"):
            if isinstance(data.get(key), list):
                return data[key]
        for value in data.values():
            if isinstance(value, list):
                return value
    raise ValueError("官方 API 回傳格式不是資料清單")


def fetch(url: str, timeout: int = 40, retries: int = 2) -> list:
    last_error = None
    for attempt in range(retries + 1):
        try:
            response = requests.get(url, headers=HEADERS, timeout=(10, timeout))
            response.raise_for_status()
            return unwrap(response.json())
        except Exception as exc:
            last_error = exc
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"{type(last_error).__name__}: {last_error}")


def get_exact(row: dict, keys: list[str]) -> str:
    normalized = {norm(k): v for k, v in row.items()}
    for key in keys:
        value = normalized.get(norm(key))
        if clean(value):
            return clean(value)
    return ""


def get_name(row: dict) -> str:
    value = get_exact(row, NAME_KEYS)
    if value:
        return value
    # 名稱欄位可能有「證券中文名稱」等版本，但排除標的名稱及發行人名稱。
    for key, value in row.items():
        k = norm(key)
        if clean(value) and ("名稱" in k or "簡稱" in k):
            if not any(x in k for x in ("標的", "發行人", "公司")):
                return clean(value)
    return ""


def get_listing_raw(row: dict) -> tuple[str, str]:
    # 先精確比對官方常見欄名。
    raw = get_exact(row, LISTING_KEYS)
    if raw:
        return raw, "精確欄位"
    # 再容許欄名帶註記，但必須明確含上市/上櫃/掛牌，且不能含發行、到期等字。
    blocked = ("發行", "到期", "最後", "停止", "履約", "生效", "終止", "天數")
    candidates = []
    for key, value in row.items():
        k = norm(key)
        if not clean(value) or any(x in k for x in blocked):
            continue
        if any(x in k for x in ("上市", "上櫃", "掛牌")) and any(x in k for x in ("日期", "日")):
            candidates.append((key, value))
    if candidates:
        key, value = candidates[0]
        return clean(value), f"欄名：{key}"
    return "", "找不到正式掛牌日期欄位"


def parse_date(raw: Any):
    s = norm(raw).replace("民國", "").replace("年", "/").replace("月", "/").replace("日", "")
    s = s.replace("-", "/").replace(".", "/")
    m = re.search(r"(?<!\d)(\d{2,4})/(\d{1,2})/(\d{1,2})", s)
    if m:
        y, month, day = map(int, m.groups())
        if y < 1911:
            y += 1911
        try:
            return date(y, month, day)
        except ValueError:
            return None
    digits = "".join(ch for ch in s if ch.isdigit())
    try:
        if len(digits) == 8:
            return date(int(digits[:4]), int(digits[4:6]), int(digits[6:8]))
        if len(digits) == 7:  # 民國年 YYYMMDD
            return date(int(digits[:3]) + 1911, int(digits[3:5]), int(digits[5:7]))
    except ValueError:
        return None
    return None


def classify(row: dict, name: str) -> str:
    text = norm(name + " " + get_exact(row, ["權證類型", "權證型態", "認購售", "類型"])).upper()
    if any(x in text for x in ("認售", "PUT", "售")):
        return "認售"
    if any(x in text for x in ("認購", "CALL", "購")):
        return "認購"
    return "未判定"


def parse_market(rows: list, market: str, selected: date):
    results, name_rows, diagnostics = [], [], {
        "total": len(rows), "prefix_count": 0, "date_count": 0,
        "columns": list(rows[0].keys()) if rows and isinstance(rows[0], dict) else [],
        "target_sample": None, "samples": []
    }
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = get_name(row)
        normalized_name = norm(name).replace("台灣５０", "台灣50")
        if not normalized_name.startswith("台灣50"):
            continue

        diagnostics["prefix_count"] += 1
        raw_date, date_source = get_listing_raw(row)
        parsed = parse_date(raw_date)
        sample = {
            "權證名稱": name,
            "權證代號": get_exact(row, CODE_KEYS),
            "掛牌日期原始值": raw_date or "未提供",
            "日期欄位來源": date_source,
            "解析後日期": parsed.isoformat() if parsed else "無法解析",
        }
        if name == "台灣50台新6C購03":
            diagnostics["target_sample"] = {
                "sample": sample,
                "raw_row": {str(k): clean(v) for k, v in row.items()}
            }
        if len(diagnostics["samples"]) < 30:
            diagnostics["samples"].append(sample)

        if parsed == selected:
            diagnostics["date_count"] += 1
            results.append({
                "市場": market,
                "類型": classify(row, name),
                "權證代號": get_exact(row, CODE_KEYS),
                "權證名稱": name,
                "發行商": get_exact(row, ISSUER_KEYS),
                "履約價": get_exact(row, STRIKE_KEYS),
                "執行比例": get_exact(row, RATIO_KEYS),
                "到期日": get_exact(row, EXPIRY_KEYS),
                "掛牌日期": parsed.isoformat(),
            })
    return results, diagnostics


st.title("📈 台灣50新掛牌權證查詢")
st.caption("只列出指定日期當天正式上市／上櫃，且權證名稱以「台灣50」開頭的認購／認售權證。")
selected_date = st.date_input("掛牌日期", value=date.today(), format="YYYY/MM/DD")
st.info("判斷基準：台灣50台新6C購03，發行日 2026/12/16、上市日 2026/12/18。查詢 2026/12/18 時，程式會檢查這一檔在官方原始資料中的上市日期；不會把發行日當成掛牌日。")

if st.button("查詢當日新掛牌台灣50權證", type="primary", use_container_width=True):
    progress = st.progress(0, text="0%｜準備查詢")
    statuses, all_results = [], []

    for market, url, pct in [
        ("上市", TWSE_URL, 10),
        ("上櫃", TPEX_URL, 55),
    ]:
        progress.progress(pct, text=f"{pct}%｜取得{market}官方資料")
        try:
            rows = fetch(url)
            matched, diag = parse_market(rows, market, selected_date)
            all_results.extend(matched)
            statuses.append({"market": market, "ok": True, "rows": len(rows), "diag": diag, "url": url})
        except Exception as exc:
            statuses.append({"market": market, "ok": False, "error": str(exc), "url": url})

    progress.progress(95, text="95%｜整理查詢結果")
    st.subheader("資料來源狀態")
    for item in statuses:
        if item["ok"]:
            d = item["diag"]
            st.success(
                f'{item["market"]}：取得 {item["rows"]:,} 筆；名稱以「台灣50」開頭 {d["prefix_count"]} 筆；'
                f'正式掛牌日符合 {d["date_count"]} 筆。'
            )
            st.caption(f'來源：{item["url"]}')
        else:
            st.error(f'{item["market"]}資料讀取失敗：{item["error"]}')

    progress.progress(100, text="100%｜查詢完成")
    failed = any(not x["ok"] for x in statuses)
    if all_results:
        df = pd.DataFrame(all_results).drop_duplicates(subset=["市場", "權證代號", "權證名稱"])
        st.success(f"找到 {len(df)} 檔當日新掛牌台灣50權證")
        st.dataframe(df, use_container_width=True, hide_index=True)
        st.download_button(
            "下載 CSV", df.to_csv(index=False).encode("utf-8-sig"),
            f"taiwan50_new_listings_{selected_date:%Y%m%d}.csv",
            "text/csv", use_container_width=True
        )
    elif failed:
        st.error("至少一個官方資料來源讀取失敗，因此不能宣稱當日沒有新掛牌權證。")
    else:
        st.warning("官方資料成功取得，但目前沒有符合指定日期的權證。請展開診斷，確認官方資料中的名稱與正式掛牌日期欄位。")

    with st.expander("原始資料診斷（重要）", expanded=not bool(all_results)):
        for item in statuses:
            st.markdown(f'### {item["market"]}')
            if not item["ok"]:
                st.error(item["error"])
                continue
            d = item["diag"]
            st.write(f'原始資料：{d["total"]:,} 筆；台灣50名稱：{d["prefix_count"]} 筆；日期符合：{d["date_count"]} 筆')
            st.write("官方資料欄位名稱")
            st.code("、".join(map(str, d["columns"])))
            if d["target_sample"]:
                st.markdown("**指定測試權證：台灣50台新6C購03**")
                st.json(d["target_sample"])
            if d["samples"]:
                st.markdown("**台灣50權證的原始掛牌日期抽樣**")
                st.dataframe(pd.DataFrame(d["samples"]), use_container_width=True, hide_index=True)

with st.expander("資料來源與篩選規則"):
    st.markdown("""
    - 上市：證交所 OpenAPI `t187ap37_L`。
    - 上櫃：櫃買中心 OpenAPI `tpex_warrant_issue`。
    - 名稱條件：權證名稱以「台灣50」開頭。
    - 日期條件：正式上市日／上櫃日／掛牌日等明確欄位。
    - 不使用標的代號 0050 篩選；不使用發行日或到期日代替掛牌日。
    - 若官方資料沒有提供正式掛牌日欄位，診斷會顯示，不會猜日期。
    """)
    st.markdown("[證交所 OpenAPI](https://openapi.twse.com.tw/) ｜ [櫃買中心 OpenAPI](https://www.tpex.org.tw/openapi/)")
