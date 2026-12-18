import re
from datetime import date

import pandas as pd
import requests
import streamlit as st

from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


# ==========================================
# 官方 API
# ==========================================

TWSE_API = (
    "https://openapi.twse.com.tw/"
    "v1/opendata/t187ap37_L"
)

TPEX_API = (
    "https://www.tpex.org.tw/"
    "openapi/v1/tpex_warrant_issue"
)


# ==========================================
# 頁面設定
# ==========================================

st.set_page_config(
    page_title="0050 新掛牌權證查詢器",
    page_icon="🔎",
    layout="wide"
)


# ==========================================
# 深色介面
# ==========================================

st.markdown(
    """
    <style>

    .stApp {
        background-color: #0b1220;
        color: #e2e8f0;
    }

    .block-container {
        max-width: 1150px;
        padding-top: 1.5rem;
    }

    [data-testid="stMetric"] {
        background-color: #172338;
        border: 1px solid #34445d;
        border-radius: 12px;
        padding: 12px;
    }

    @media (max-width: 600px) {

        .block-container {
            padding: 1rem 0.7rem;
        }

        .stDataFrame {
            font-size: 12px;
        }

    }

    </style>
    """,
    unsafe_allow_html=True
)


# ==========================================
# 結果欄位
# ==========================================

RESULT_COLUMNS = [
    "市場",
    "權證類型",
    "權證代號",
    "權證名稱",
    "發行商",
    "履約價",
    "執行比例",
    "到期日",
    "正式掛牌日",
    "標的代號",
    "標的名稱"
]


# ==========================================
# HTTP Session
# ==========================================

def create_session():

    session = requests.Session()

    retry = Retry(
        total=3,
        connect=3,
        read=3,
        backoff_factor=0.7,
        status_forcelist=[
            429,
            500,
            502,
            503,
            504
        ],
        allowed_methods=["GET"]
    )

    adapter = HTTPAdapter(
        max_retries=retry
    )

    session.mount(
        "https://",
        adapter
    )

    session.headers.update({
        "User-Agent": "Mozilla/5.0",
        "Accept": "application/json"
    })

    return session


# ==========================================
# 讀取 API
# ==========================================

def fetch_api(url):

    session = create_session()

    response = session.get(
        url,
        timeout=(8, 35)
    )

    response.raise_for_status()

    if not response.content.strip():

        raise ValueError(
            "API 回傳空內容"
        )

    try:

        data = response.json()

    except ValueError:

        raise ValueError(
            "API 未回傳有效 JSON"
        )

    if isinstance(data, list):

        rows = data

    elif isinstance(data, dict):

        rows = None

        for key in [
            "data",
            "Data",
            "result",
            "results"
        ]:

            if isinstance(
                data.get(key),
                list
            ):

                rows = data[key]

                break

    else:

        rows = None

    if rows is None:

        raise ValueError(
            "無法辨識 API 資料格式"
        )

    if not all(
        isinstance(row, dict)
        for row in rows
    ):

        raise ValueError(
            "API 資料列格式不正確"
        )

    return rows


# ==========================================
# 欄位名稱標準化
# ==========================================

def normalize_key(value):

    text = str(value).casefold()

    return "".join(
        char
        for char in text
        if char not in " _-/()."
    )


# ==========================================
# 安全取得欄位
# ==========================================

def get_field(row, possible_names):

    lookup = {
        normalize_key(key): value
        for key, value in row.items()
    }

    for name in possible_names:

        value = lookup.get(
            normalize_key(name)
        )

        if value is None:
            continue

        text = str(value).strip()

        if text not in [
            "",
            "nan",
            "None",
            "null",
            "--"
        ]:

            return text

    return None


# ==========================================
# 日期轉換
# ==========================================

def normalize_date(value):

    if value is None:
        return None

    text = str(value).strip()

    match = re.fullmatch(
        r"(\\d{2,4})[-/.](\\d{1,2})[-/.](\\d{1,2})",
        text
    )

    if match:

        year, month, day = map(
            int,
            match.groups()
        )

        if year < 1911:
            year += 1911

    elif re.fullmatch(
        r"\\d{8}",
        text
    ):

        year = int(text[:4])
        month = int(text[4:6])
        day = int(text[6:8])

    elif re.fullmatch(
        r"\\d{7}",
        text
    ):

        year = int(text[:3]) + 1911
        month = int(text[3:5])
        day = int(text[5:7])

    else:

        return None

    try:

        result = date(
            year,
            month,
            day
        )

        return result.isoformat()

    except ValueError:

        return None


# ==========================================
# 權證類型
# ==========================================

def get_warrant_type(value):

    if value is None:
        return None

    text = str(value).strip().lower()

    call_values = [
        "認購",
        "購",
        "call",
        "c",
        "1"
    ]

    put_values = [
        "認售",
        "售",
        "put",
        "p",
        "2"
    ]

    if text in call_values:
        return "認購"

    if text in put_values:
        return "認售"

    if "認購" in text:
        return "認購"

    if "認售" in text:
        return "認售"

    if "call" in text:
        return "認購"

    if "put" in text:
        return "認售"

    return None


# ==========================================
# 上櫃權證解析
# ==========================================

def parse_tpex(rows, selected_date):

    if not rows:

        return {
            "success": False,
            "confirmed": False,
            "date_count": None,
            "results": [],
            "message": "API 回傳空陣列"
        }

    all_keys = set()

    for row in rows:

        for key in row.keys():

            all_keys.add(
                normalize_key(key)
            )

    # 必須存在正式掛牌日期欄位
    if normalize_key("ListedDate") not in all_keys:

        return {
            "success": False,
            "confirmed": False,
            "date_count": None,
            "results": [],
            "message": (
                "找不到 ListedDate，"
                "不可使用 Date 代替"
            )
        }

    parsed_dates = []

    for row in rows:

        raw_date = get_field(
            row,
            ["ListedDate"]
        )

        parsed_dates.append(
            normalize_date(raw_date)
        )

    # 日期格式必須有效
    if any(
        value is None
        for value in parsed_dates
    ):

        return {
            "success": False,
            "confirmed": False,
            "date_count": None,
            "results": [],
            "message": (
                "部分 ListedDate 無法解析，"
                "無法確認資料完整性"
            )
        }

    # 正式掛牌日期符合指定日期
    matched_rows = []

    for row, listed_date in zip(
        rows,
        parsed_dates
    ):

        if listed_date == selected_date:

            matched_rows.append(
                (row, listed_date)
            )

    date_count = len(matched_rows)

    results = []

    for row, listed_date in matched_rows:

        name = get_field(
            row,
            [
                "Name",
                "WarrantName",
                "權證名稱",
                "權證簡稱"
            ]
        )

        if not name:
            continue

        # 權證名稱必須以台灣50開頭
        if not name.startswith("台灣50"):
            continue

        underlying_code = get_field(
            row,
            [
                "UnderlyingStockCode",
                "UnderlyingCode",
                "標的代號"
            ]
        )

        # 標的必須為0050
        if underlying_code != "0050":
            continue

        warrant_type = get_warrant_type(
            get_field(
                row,
                [
                    "Type",
                    "WarrantType",
                    "權證類型"
                ]
            )
        )

        # 必須能確認認購或認售
        if warrant_type is None:
            continue

        code = get_field(
            row,
            [
                "Code",
                "WarrantCode",
                "權證代號"
            ]
        )

        issuer = get_field(
            row,
            [
                "Issuer",
                "IssuerName",
                "發行人",
                "發行商",
                "發行券商"
            ]
        )

        exercise_price = get_field(
            row,
            [
                "LatestExercisePrice",
                "最新履約價"
            ]
        )

        exercise_ratio = get_field(
            row,
            [
                "LatestExerciseRatio",
                "最新行使比例"
            ]
        )

        expiry_date = normalize_date(
            get_field(
                row,
                [
                    "ExpiryDate",
                    "到期日"
                ]
            )
        )

        underlying_name = get_field(
            row,
            [
                "UnderlyingStock",
                "UnderlyingStockName",
                "標的名稱"
            ]
        )

        result = {
            "市場": "上櫃",
            "權證類型": warrant_type,
            "權證代號": code or "未提供",
            "權證名稱": name,
            "發行商": issuer or "未提供",
            "履約價": exercise_price or "未提供",
            "執行比例": exercise_ratio or "未提供",
            "到期日": expiry_date or "未提供",
            "正式掛牌日": listed_date,
            "標的代號": "0050",
            "標的名稱": underlying_name or "未提供"
        }

        results.append(result)

    return {
        "success": True,
        "confirmed": True,
        "date_count": date_count,
        "results": results,
        "message": ""
    }


# ==========================================
# 查詢上櫃市場
# ==========================================

def query_tpex(selected_date):

    try:

        rows = fetch_api(
            TPEX_API
        )

        parsed = parse_tpex(
            rows,
            selected_date
        )

        return {
            "market": "上櫃",
            "count": len(rows),
            "date_count": parsed["date_count"],
            "confirmed": parsed["confirmed"],
            "error": (
                None
                if parsed["success"]
                else parsed["message"]
            ),
            "results": parsed["results"]
        }

    except (
        requests.RequestException,
        ValueError
    ) as error:

        return {
            "market": "上櫃",
            "count": None,
            "date_count": None,
            "confirmed": False,
            "error": str(error),
            "results": []
        }


# ==========================================
# 查詢上市市場
# ==========================================

def query_twse():

    # 注意：
    # t187ap37_L 尚未確認包含正式上市日期。
    #
    # 因此這裡只檢查 API 是否可取得資料。
    # 絕不將存量權證當成新掛牌權證。

    try:

        rows = fetch_api(
            TWSE_API
        )

        return {
            "market": "上市",
            "count": len(rows),
            "date_count": None,
            "confirmed": False,
            "error": None,
            "results": [],
            "message": (
                "目前使用的證交所基本資料 API "
                "未提供已驗證的正式上市日期。"
                "上市市場無法確認。"
            )
        }

    except (
        requests.RequestException,
        ValueError
    ) as error:

        return {
            "market": "上市",
            "count": None,
            "date_count": None,
            "confirmed": False,
            "error": str(error),
            "results": [],
            "message": (
                "證交所 API 查詢失敗"
            )
        }


# ==========================================
# 頁面標題
# ==========================================

st.title(
    "0050 新掛牌權證查詢器"
)

st.caption(
    "依正式掛牌日期查詢台灣50認購／認售權證"
)


# ==========================================
# 日期選擇
# ==========================================

selected_date = st.date_input(
    "查詢日期",
    value=date.today(),
    format="YYYY-MM-DD"
)


# ==========================================
# 查詢按鈕
# ==========================================

if st.button(
    "查詢當日新掛牌台灣50權證",
    type="primary",
    use_container_width=True
):

    # 單一進度顯示區
    progress_text = st.empty()

    progress_bar = st.progress(0)

    def update_progress(
        percent,
        message
    ):

        progress_text.markdown(
            f"**{percent}%｜{message}**"
        )

        progress_bar.progress(
            percent
        )

    # ======================================
    # 開始查詢
    # ======================================

    update_progress(
        5,
        "開始查詢"
    )

    # ======================================
    # 上市市場
    # ======================================

    update_progress(
        15,
        "正在讀取證交所上市權證資料"
    )

    twse_status = query_twse()

    update_progress(
        45,
        "正在解析上市權證"
    )

    # ======================================
    # 上櫃市場
    # ======================================

    update_progress(
        60,
        "正在讀取櫃買中心上櫃權證資料"
    )

    tpex_status = query_tpex(
        selected_date.isoformat()
    )

    update_progress(
        80,
        "正在解析上櫃權證"
    )

    # ======================================
    # 合併結果
    # ======================================

    update_progress(
        95,
        "正在合併與篩選結果"
    )

    statuses = [
        twse_status,
        tpex_status
    ]

    all_results = (
        twse_status["results"]
        +
        tpex_status["results"]
    )

    df = pd.DataFrame(
        all_results,
        columns=RESULT_COLUMNS
    )

    df = df.drop_duplicates(
        subset=[
            "市場",
            "權證代號"
        ]
    )

    # 必須兩個市場都確認成功
    complete = all(
        status["confirmed"]
        and status["error"] is None
        for status in statuses
    )

    update_progress(
        100,
        (
            "查詢完成"
            if complete
            else "查詢結束（資料不完整）"
        )
    )

    # ======================================
    # 資料來源狀態
    # ======================================

    st.subheader(
        "資料來源狀態"
    )

    for status in statuses:

        with st.container(
            border=True
        ):

            st.markdown(
                f"### {status['market']}"
            )

            count = status["count"]

            date_count = status["date_count"]

            st.write(
                "取得資料筆數：",
                (
                    count
                    if count is not None
                    else "取得失敗"
                )
            )

            st.write(
                "符合指定日期筆數：",
                (
                    date_count
                    if date_count is not None
                    else "無法確認"
                )
            )

            st.write(
                "正式掛牌日期：",
                (
                    "已確認"
                    if status["confirmed"]
                    else "無法確認"
                )
            )

            st.write(
                "API 錯誤：",
                status["error"] or "無"
            )

            if status.get("message"):

                st.warning(
                    status["message"]
                )

    # ======================================
    # 完整性檢查
    # ======================================

    if not complete:

        st.error(
            "查詢不完整：至少一個市場無法確認"
            "正式掛牌日期，不能宣稱全市場查詢完成。"
        )

    else:

        st.success(
            "上市與上櫃市場均已成功確認。"
        )

    # ======================================
    # 查詢結果
    # ======================================

    st.subheader(
        "查詢結果"
    )

    total_count = len(df)

    listed_count = int(
        (df["市場"] == "上市").sum()
    )

    otc_count = int(
        (df["市場"] == "上櫃").sum()
    )

    col1, col2, col3 = st.columns(3)

    with col1:

        st.metric(
            "已確認總數",
            total_count
        )

    with col2:

        st.metric(
            "上市已確認",
            listed_count
        )

    with col3:

        st.metric(
            "上櫃已確認",
            otc_count
        )

    # ======================================
    # 無資料處理
    # ======================================

    if df.empty:

        if complete:

            st.info(
                "當日沒有符合條件的權證"
            )

        else:

            st.warning(
                "目前沒有可確認的符合資料。"
                "這不代表當日全市場為0筆。"
            )

    # ======================================
    # 顯示資料表
    # ======================================

    st.dataframe(
        df,
        use_container_width=True,
        hide_index=True
    )

    # ======================================
    # CSV下載
    # ======================================

    csv_data = df.to_csv(
        index=False
    ).encode(
        "utf-8-sig"
    )

    st.download_button(
        label="下載已確認結果 CSV",
        data=csv_data,
        file_name=(
            "0050_new_warrants_"
            f"{selected_date.isoformat()}.csv"
        ),
        mime="text/csv",
        use_container_width=True
    )

    if not complete:

        st.caption(
            "CSV僅包含已確認資料，"
            "不代表完整市場清單。"
        )


# ==========================================
# 官方資料來源說明
# ==========================================

with st.expander(
    "官方資料來源與限制"
):

    st.markdown(
        """
        ### 上市市場

        臺灣證券交易所

        https://openapi.twse.com.tw/v1/opendata/t187ap37_L

        此API尚未確認具有正式上市日期。

        因此不能直接用來判斷當日新掛牌。

        ### 上櫃市場

        證券櫃檯買賣中心

        https://www.tpex.org.tw/openapi/v1/tpex_warrant_issue

        使用 ListedDate 欄位進行日期篩選。

        不使用 Date 欄位代替正式掛牌日期。

        ListedDate 的官方定義仍需進一步核實。

        ### 重要限制

        本版本尚未完成上市市場正式掛牌公告的
        自動化查詢。

        API也未必保留所有歷史已到期權證。

        因此不能保證任意歷史日期的全市場完整性。
        """
    )
