import re
import time
from datetime import date, datetime
from typing import Any

import pandas as pd
import requests
import streamlit as st

st.set_page_config(page_title="台灣50新掛牌權證查詢", page_icon="📈", layout="wide")

TWSE_URLS = [
    "https://openapi.twse.com.tw/v1/opendata/t187ap37_L",
]
TPEX_URLS = [
    "https://www.tpex.org.tw/openapi/v1/tpex_warrant_issue",
    "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap37_O",
]
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
    "Accept": "application/json,text/plain,*/*",
}


def norm(v: Any) -> str:
    s = "" if v is None else str(v).strip()
    return (s.replace("臺", "台").replace("　", "").replace(" ", "")
             .replace("（", "(").replace("）", ")").replace("：", ":"))


def unwrap(data: Any) -> list:
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for k, v in data.items():
            if isinstance(v, list):
                return v
    raise ValueError("API 回傳不是可辨識的資料清單")


def fetch_one(url: str, timeout: int = 25, retries: int = 1) -> list:
    last = None
    for attempt in range(retries + 1):
        try:
            r = requests.get(url, headers=HEADERS, timeout=(8, timeout))
            r.raise_for_status()
            return unwrap(r.json())
        except Exception as e:
            last = e
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"{type(last).__name__}: {last}")


def fetch_market(urls: list[str]) -> tuple[list, str, list[str]]:
    errors = []
    for url in urls:
        try:
            rows = fetch_one(url)
            if rows:
                return rows, url, errors
            errors.append(f"{url}：回傳 0 筆")
        except Exception as e:
            errors.append(f"{url}：{e}")
    raise RuntimeError("；".join(errors))


def find_value(row: dict, exact: list[str] = None, contains: list[str] = None,
               excludes: list[str] = None) -> str:
    exact = exact or []
    contains = contains or []
    excludes = excludes or []
    pairs = [(norm(k), v) for k, v in row.items()]
    for alias in exact:
        a = norm(alias)
        for k, v in pairs:
            if k == a and norm(v):
                return str(v).strip()
    for k, v in pairs:
        if not norm(v):
            continue
        if all(norm(x) in k for x in contains) and not any(norm(x) in k for x in excludes):
            return str(v).strip()
    return ""


def parse_date(raw: Any):
    s = norm(raw)
    if not s:
        return None
    s = s.replace("民國", "").replace("年", "/").replace("月", "/").replace("日", "")
    s = s.replace("-", "/").replace(".", "/")
    m = re.search(r"(?<!\d)(\d{2,4})/(\d{1,2})/(\d{1,2})", s)
    if m:
        y, mo, d = map(int, m.groups())
        if y < 1911:
            y += 1911
        try:
            return date(y, mo, d)
        except ValueError:
            return None
    digits = "".join(c for c in s if c.isdigit())
    try:
        if len(digits) == 8:
            return date(int(digits[:4]), int(digits[4:6]), int(digits[6:8]))
        if len(digits) == 7:
            return date(int(digits[:3]) + 1911, int(digits[3:5]), int(digits[5:7]))
    except ValueError:
        pass
    return None


def warrant_name(row: dict) -> str:
    # 欄位名稱會因上市/上櫃 API 不同而不同，先精確比對，再用關鍵字找。
    return find_value(
        row,
        exact=["權證中文名稱", "權證簡稱", "權證名稱", "證券名稱", "有價證券名稱", "名稱"],
        contains=["名稱"],
        excludes=["發行人", "公司", "標的"],
    )


def listing_date(row: dict):
    # 嚴格排除「發行日期」；我們要的是正式上市/上櫃/掛牌日期。
    raw = find_value(
        row,
        exact=["上市日期", "上櫃日期", "掛牌日期", "上市(櫃)日期", "上市櫃日期",
               "上市日", "上櫃日", "掛牌日", "上市日期(年月日)", "上櫃日期(年月日)"],
        contains=["日期"],
        excludes=["發行", "到期", "最後", "停止", "履約", "生效", "終止"],
    )
    if not raw:
        raw = find_value(row, contains=["掛牌"], excludes=["天數"])
    if not raw:
        raw = find_value(row, contains=["上市"], excludes=["天數", "狀態"])
    if not raw:
        raw = find_value(row, contains=["上櫃"], excludes=["天數", "狀態"])
    return raw, parse_date(raw)


def classify(row: dict, name: str) -> str:
    raw = norm(" ".join([name, find_value(row, exact=["權證類型", "權證型態", "認購售", "類型"])] )).upper()
    if "認售" in raw or "PUT" in raw or "售" in raw:
        return "認售"
    if "認購" in raw or "CALL" in raw or "購" in raw:
        return "認購"
    return "未判定"


def parse_market(rows: list, market: str, chosen: date):
    matched, diagnostics = [], {
        "total": len(rows), "name_prefix": 0, "date_match": 0,
        "sample_names": [], "sample_columns": list(rows[0].keys())[:50] if rows and isinstance(rows[0], dict) else []
    }
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = warrant_name(row)
        compact = norm(name).replace("臺灣", "台灣").replace("台灣５０", "台灣50")
        if compact.startswith("台灣50"):
            diagnostics["name_prefix"] += 1
            if len(diagnostics["sample_names"]) < 12:
                raw, parsed = listing_date(row)
                diagnostics["sample_names"].append({
                    "權證名稱": name, "讀到的掛牌日期欄位": raw,
                    "解析日期": str(parsed) if parsed else "無法解析",
                    "欄位名稱": list(row.keys())[:30],
                })
            raw_date, parsed_date = listing_date(row)
            if parsed_date == chosen:
                diagnostics["date_match"] += 1
                diagnostics["sample_names"][-1:] = diagnostics["sample_names"][-1:]
                matched.append({
                    "市場": market,
                    "類型": classify(row, name),
                    "權證代號": find_value(row, exact=["權證代號", "證券代號", "代號", "有價證券代號"]),
                    "權證名稱": name,
                    "發行商": find_value(row, exact=["發行人名稱", "發行商", "發行機構", "發行人", "券商名稱"]),
                    "履約價": find_value(row, exact=["最新履約價格", "最新履約價", "履約價格", "履約價", "行使價格"]),
                    "執行比例": find_value(row, exact=["最新行使比例", "最新行使比率", "行使比例", "執行比例", "行使比率"]),
                    "到期日": find_value(row, exact=["到期日", "到期(履約截止)日期", "最後交易日", "最後交易日期"]),
                    "掛牌日期": raw_date,
                })
    return matched, diagnostics


st.title("📈 台灣50新掛牌權證查詢")
st.caption("搜尋權證名稱以「台灣50」開頭的認購／認售權證；日期以正式上市日／上櫃日為準。")
chosen = st.date_input("掛牌日期", value=date.today(), format="YYYY/MM/DD")
st.info("測試基準：台灣50台新6C購03，發行日 2026/12/16、上市日 2026/12/18。選擇 2026/12/18 時，應能在原始資料中辨識此名稱；若來源沒有該筆，會明確列出欄位診斷，不會假裝查無資料。")

if st.button("查詢台灣50新掛牌權證", type="primary", use_container_width=True):
    progress = st.progress(0, text="0%｜準備查詢")
    status = st.empty()
    outputs, states = [], []

    for pct, label, urls in [
        (10, "上市", TWSE_URLS),
        (50, "上櫃", TPEX_URLS),
    ]:
        status.info(f"正在取得{label}權證原始資料…")
        progress.progress(pct, text=f"{pct}%｜取得{label}資料")
        try:
            rows, used_url, fallback_errors = fetch_market(urls)
            progress.progress(pct + 30, text=f"{pct+30}%｜解析{label}資料")
            matched, diag = parse_market(rows, label, chosen)
            outputs.extend(matched)
            states.append({"市場": label, "成功": True, "筆數": len(rows), "符合名稱": diag["name_prefix"],
                           "符合日期": diag["date_match"], "來源": used_url, "錯誤": fallback_errors, "診斷": diag})
        except Exception as e:
            states.append({"市場": label, "成功": False, "筆數": 0, "符合名稱": 0,
                           "符合日期": 0, "來源": "", "錯誤": [str(e)], "診斷": {}})

    progress.progress(95, text="95%｜整理結果")
    st.subheader("資料來源狀態")
    for s in states:
        if s["成功"]:
            st.success(f'{s["市場"]}：取得 {s["筆數"]:,} 筆；名稱以「台灣50」開頭 {s["符合名稱"]} 筆；掛牌日符合 {s["符合日期"]} 筆。')
            st.caption(f'來源：{s["來源"]}')
            if s["錯誤"]:
                st.caption("備援來源狀況：" + "；".join(s["錯誤"]))
        else:
            st.error(f'{s["市場"]}資料讀取失敗：' + "；".join(s["錯誤"]))

    progress.progress(100, text="100%｜查詢流程結束")
    if outputs:
        df = pd.DataFrame(outputs).drop_duplicates(subset=["市場", "權證代號", "權證名稱"])
        st.success(f"找到 {len(df)} 檔台灣50權證")
        st.dataframe(df, use_container_width=True, hide_index=True)
        st.download_button("下載 CSV", df.to_csv(index=False).encode("utf-8-sig"),
                           f"taiwan50_{chosen:%Y%m%d}.csv", "text/csv", use_container_width=True)
    else:
        st.warning("目前沒有可顯示的結果。請看下方診斷：這次會區分「原始資料沒有台灣50名稱」、「名稱有找到但日期欄位不符」及「資料來源失敗」。")
    with st.expander("展開原始欄位診斷（排錯用）", expanded=not bool(outputs)):
        for s in states:
            st.markdown(f'### {s["市場"]}')
            if s["成功"]:
                d = s["診斷"]
                st.write(f'原始資料筆數：{d["total"]}；台灣50名稱筆數：{d["name_prefix"]}；日期符合筆數：{d["date_match"]}')
                st.write("API 欄位名稱（第一筆）")
                st.code(", ".join(d["sample_columns"]) or "沒有欄位")
                if d["sample_names"]:
                    st.dataframe(pd.DataFrame(d["sample_names"]), use_container_width=True, hide_index=True)
            else:
                st.error("沒有診斷資料，因為來源連線失敗。")

with st.expander("資料來源與使用限制"):
    st.markdown("""
    - 上市資料：證交所 OpenAPI。
    - 上櫃資料：櫃買中心 OpenAPI，第一來源失敗會嘗試備援。
    - 篩選權證名稱開頭「台灣50」，不使用標的代號 0050 篩選。
    - 日期優先讀取上市日期／上櫃日期／掛牌日期，排除發行日及到期日。
    - 進度百分比代表處理階段，不是下載量百分比。
    - 官方 API 可能調整欄位或暫時逾時；診斷區會列出實際欄位供修正。
    """)
    st.markdown("[證交所 OpenAPI](https://openapi.twse.com.tw/) ｜ [櫃買中心 OpenAPI](https://www.tpex.org.tw/openapi/)")
