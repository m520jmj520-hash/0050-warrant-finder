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
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    data = r.json()
    if isinstance(data, dict):
        for k in ("data", "result", "results", "aaData"):
            if isinstance(data.get(k), list):
                return data[k]
    if not isinstance(data, list):
        raise ValueError("回傳格式不是資料清單")
    return data

def key(s):
    return str(s).strip().replace(" ", "").replace("_", "").replace("-", "").lower()

def val(row, names):
    d = {key(k): v for k, v in row.items()}
    for n in names:
        if key(n) in d:
            return d[key(n)]
    for k, v in d.items():
        if any(key(n) in k for n in names):
            return v
    return ""

def date_value(v):
    s = str(v).strip().replace("/", "").replace("-", "").replace(".", "")
    if len(s) == 7 and s[:3].isdigit():
        s = str(int(s[:3]) + 1911) + s[3:]
    try:
        return date(int(s[:4]), int(s[4:6]), int(s[6:8])) if len(s) >= 8 else None
    except Exception:
        return None

def parse(records, market, chosen):
    out = []
    for r in records:
        code = str(val(r, ["標的代碼", "標的證券代號", "標的股票代號", "權證標的代碼"])).strip()
        underlying = str(val(r, ["標的名稱", "標的證券名稱", "標的股票名稱"])).strip()
        if code != "0050" and "元大台灣50" not in underlying and "元大台灣 50" not in underlying:
            continue
        listed_raw = val(r, ["上市日期", "上櫃日期", "掛牌日期"])
        if date_value(listed_raw) != chosen:
            continue
        name = str(val(r, ["權證名稱", "名稱", "權證簡稱", "證券名稱"]))
        kind_raw = str(val(r, ["權證類型", "權證型態", "認購售", "認購(售)", "類型"])) + name
        if any(x in kind_raw for x in ["認購", "購", "Call", "CALL"]):
            kind = "認購"
        elif any(x in kind_raw for x in ["認售", "售", "Put", "PUT"]):
            kind = "認售"
        else:
            kind = "未判定"
        out.append({
            "市場": market,
            "類型": kind,
            "權證代號": val(r, ["權證代號", "證券代號", "代號"]),
            "權證名稱": name,
            "發行商": val(r, ["發行人名稱", "發行商", "發行機構", "發行人"]),
            "履約價": val(r, ["履約價", "行使價格"]),
            "執行比例": val(r, ["行使比例", "執行比例", "行使比率"]),
            "到期日": val(r, ["到期日", "最後交易日"]),
            "掛牌日期": listed_raw
        })
    return out

st.title("📈 0050 新掛牌權證查詢")
st.caption("選擇日期，只列出當天新掛牌的0050認購／認售權證。")
chosen = st.date_input("掛牌日期", value=date.today())

if st.button("查詢", type="primary", use_container_width=True):
    rows, errors = [], []
    with st.spinner("正在讀取官方資料…"):
        for market, url in SOURCES:
            try:
                rows.extend(parse(fetch(url), market, chosen))
            except Exception as e:
                errors.append(f"{market}資料讀取失敗：{e}")
    for e in errors:
        st.warning(e)
    if rows:
        df = pd.DataFrame(rows).sort_values(["市場", "類型", "權證代號"])
        a, b, c = st.columns(3)
        a.metric("新掛牌總數", len(df))
        b.metric("認購", int((df["類型"] == "認購").sum()))
        c.metric("認售", int((df["類型"] == "認售").sum()))
        def paint(s):
            return ["color:#16a34a;font-weight:bold" if x == "認購" else
                    "color:#dc2626;font-weight:bold" if x == "認售" else "" for x in s]
        st.dataframe(df.style.apply(paint, subset=["類型"]), use_container_width=True, hide_index=True)
        st.download_button("下載 CSV", df.to_csv(index=False).encode("utf-8-sig"),
                           f"0050_warrants_{chosen}.csv", "text/csv", use_container_width=True)
    elif not errors:
        st.info("這個日期沒有找到符合條件的新掛牌0050權證。")
    else:
        st.error("資料來源連線失敗，請稍後再試。")

with st.expander("資料來源與限制"):
    st.write("""
    - 上市：證交所權證基本資料 OpenAPI。
    - 上櫃：櫃買中心權證發行基本資料 OpenAPI。
    - 以「上市日期／上櫃日期」等於所選日期判斷新掛牌。
    - 若官方基本資料端點只保留現行有效商品，過去已到期或下市的權證可能無法回溯查到。
    - 欄位名稱或官方 API 格式若有變動，需更新程式。
    """)
