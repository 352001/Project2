# ==========================================================
# NSE STOCK ANALYSIS DASHBOARD – FINAL CLEAN VERSION
# ==========================================================

import os
import pandas as pd
import streamlit as st
import plotly.express as px
import mysql.connector

# ==========================================================
# CONFIG
# ==========================================================
DATA_DIR = r"D:\project_02\datacsv"
SECTOR_FILE = r"D:\project_02\sector_data.csv"

st.set_page_config(page_title="NSE Market Overview", layout="wide")
st.title("📈 NSE Stock Market Overview")

# ==========================================================
# MYSQL CONNECTION
# ==========================================================
mydb = mysql.connector.connect(
    host="localhost",
    user="stock_analysis",
    password="Stock",
    database="stock_analysis",
    autocommit=True,
    auth_plugin="mysql_native_password"
)
cursor = mydb.cursor(buffered=True)

# ==========================================================
# SQL TABLE CREATION
# ==========================================================
TABLE_QUERIES = [
    """CREATE TABLE IF NOT EXISTS market_overview (
        symbol VARCHAR(20),
        yearly_return FLOAT,
        avg_price FLOAT,
        avg_volume BIGINT
    )""",

    """CREATE TABLE IF NOT EXISTS volatility_analysis (
        symbol VARCHAR(20),
        volatility FLOAT
    )""",

    """CREATE TABLE IF NOT EXISTS cumulative_return (
        symbol VARCHAR(20),
        date DATE,
        cumulative_return FLOAT
    )""",

    """CREATE TABLE IF NOT EXISTS sector_performance (
        sector VARCHAR(100),
        avg_yearly_return FLOAT
    )""",

    """CREATE TABLE IF NOT EXISTS correlation_matrix (
        symbol_x VARCHAR(20),
        symbol_y VARCHAR(20),
        correlation FLOAT
    )""",

    """CREATE TABLE IF NOT EXISTS monthly_gainers_losers (
        symbol VARCHAR(20),
        month VARCHAR(10),
        monthly_return FLOAT
    )"""
]

for q in TABLE_QUERIES:
    cursor.execute(q)

# ==========================================================
# LOAD CSV + CALCULATIONS (BACKEND)
# ==========================================================
@st.cache_data
def load_and_prepare():
    summary = []
    volatility = []
    monthly_rows = []
    cumulative_map = {}
    daily_returns = {}

    for file in os.listdir(DATA_DIR):
        if not file.endswith(".csv"):
            continue

        df = pd.read_csv(os.path.join(DATA_DIR, file))
        df.columns = df.columns.str.lower().str.strip()

        if not {"ticker", "open", "close", "date"}.issubset(df.columns):
            continue

        df["date"] = pd.to_datetime(df["date"], dayfirst=True, errors="coerce")
        df = df.dropna(subset=["date"]).sort_values("date")

        if df.empty:
            continue

        symbol = df["ticker"].iloc[0].upper().strip()

        yearly_return = (
            (df.iloc[-1]["close"] - df.iloc[0]["open"]) / df.iloc[0]["open"]
        ) * 100

        summary.append({
            "symbol": symbol,
            "yearly_return": round(yearly_return, 2),
            "avg_price": round(df["close"].mean(), 2),
            "avg_volume": int(df["volume"].mean()) if "volume" in df.columns else 0
        })

        df["daily_return"] = df["close"].pct_change()
        daily_returns[symbol] = df["daily_return"]

        volatility.append({
            "symbol": symbol,
            "volatility": float(df["daily_return"].std())
        })

        df["cumulative_return"] = (1 + df["daily_return"]).cumprod() - 1
        cumulative_map[symbol] = df[["date", "cumulative_return"]].dropna()

        df["month"] = df["date"].dt.strftime("%Y-%m")
        m = df.groupby("month").agg(
            first_close=("close", "first"),
            last_close=("close", "last")
        ).reset_index()

        m["monthly_return"] = (
            (m["last_close"] - m["first_close"]) / m["first_close"]
        ) * 100
        m["symbol"] = symbol

        monthly_rows.append(m[["symbol", "month", "monthly_return"]])

    return (
        pd.DataFrame(summary),
        pd.DataFrame(volatility),
        cumulative_map,
        pd.DataFrame(daily_returns),
        pd.concat(monthly_rows, ignore_index=True)
    )

stocks_df, volatility_df, cumulative_map, returns_df, monthly_df = load_and_prepare()

# ==========================================================
# SECTOR DATA + CORRELATION
# ==========================================================
sector_df = pd.read_csv(SECTOR_FILE)
sector_df.columns = sector_df.columns.str.lower().str.strip()
sector_df["symbol"] = sector_df["symbol"].str.split(":").str[-1].str.upper().str.strip()

merged = pd.merge(stocks_df, sector_df, on="symbol")
sector_perf = merged.groupby("sector")["yearly_return"].mean().reset_index()
corr = returns_df.corr()

# ==========================================================
# SAVE ALL DATA TO SQL
# ==========================================================
def save_to_sql():
    tables = [
        "market_overview",
        "volatility_analysis",
        "cumulative_return",
        "sector_performance",
        "correlation_matrix",
        "monthly_gainers_losers"
    ]

    for t in tables:
        cursor.execute(f"TRUNCATE {t}")

    for _, r in stocks_df.iterrows():
        cursor.execute(
            "INSERT INTO market_overview VALUES (%s,%s,%s,%s)",
            (r.symbol, r.yearly_return, r.avg_price, r.avg_volume)
        )

    for _, r in volatility_df.iterrows():
        cursor.execute(
            "INSERT INTO volatility_analysis VALUES (%s,%s)",
            (r.symbol, r.volatility)
        )

    for sym, df in cumulative_map.items():
        for _, r in df.iterrows():
            cursor.execute(
                "INSERT INTO cumulative_return VALUES (%s,%s,%s)",
                (sym, r.date, r.cumulative_return)
            )

    for _, r in sector_perf.iterrows():
        cursor.execute(
            "INSERT INTO sector_performance VALUES (%s,%s)",
            (r.sector, r.yearly_return)
        )

    for i in corr.index:
        for j in corr.columns:
            cursor.execute(
                "INSERT INTO correlation_matrix VALUES (%s,%s,%s)",
                (i, j, float(corr.loc[i, j]))
            )

    for _, r in monthly_df.iterrows():
        cursor.execute(
            "INSERT INTO monthly_gainers_losers VALUES (%s,%s,%s)",
            (r.symbol, r.month, r.monthly_return)
        )

save_to_sql()

# ==========================================================
# STREAMLIT TABS
# ==========================================================
tab0, tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "📊 Market Overview",
    "⚡ Volatility",
    "📈 Cumulative Return (Top 5)",
    "🏭 Sector Performance",
    "🔗 Correlation",
    "📅 Monthly Gainers & Losers"
])

# ==========================================================
# TAB 0 – MARKET OVERVIEW
# ==========================================================
with tab0:
    df = pd.read_sql("SELECT * FROM market_overview", mydb)

    st.subheader("📊 Market Overview – Key Metrics")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("🟢 Green Stocks", (df.yearly_return > 0).sum())
    c2.metric("🔴 Red Stocks", (df.yearly_return <= 0).sum())
    c3.metric("💰 Avg Price", f"{df.avg_price.mean():.2f}")
    c4.metric("📦 Avg Volume", f"{int(df.avg_volume.mean()):,}")

    st.divider()

    col1, col2 = st.columns(2)
    col1.dataframe(df.sort_values("yearly_return", ascending=False).head(10), use_container_width=True)
    col2.dataframe(df.sort_values("yearly_return").head(10), use_container_width=True)

    st.divider()
    st.dataframe(df.sort_values("yearly_return", ascending=False), use_container_width=True)

# ==========================================================
# TAB 1 – VOLATILITY
# ==========================================================
with tab1:
    df = pd.read_sql(
        "SELECT * FROM volatility_analysis ORDER BY volatility DESC LIMIT 10",
        mydb
    )
    st.plotly_chart(px.bar(df, x="symbol", y="volatility"), use_container_width=True)

# ==========================================================
# TAB 2 – CUMULATIVE RETURN (TOP 5)
# ==========================================================
with tab2:
    top5 = pd.read_sql(
        "SELECT symbol FROM market_overview ORDER BY yearly_return DESC LIMIT 5",
        mydb
    )
    symbols = tuple(top5.symbol.tolist())

    df = pd.read_sql(f"""
        SELECT *
        FROM cumulative_return
        WHERE symbol IN {symbols}
        AND date BETWEEN '2023-10-01' AND '2024-11-30'
    """, mydb)

    st.plotly_chart(px.line(df, x="date", y="cumulative_return", color="symbol"),
                     use_container_width=True)

# ==========================================================
# TAB 3 – SECTOR PERFORMANCE
# ==========================================================
with tab3:
    df = pd.read_sql("SELECT * FROM sector_performance", mydb)
    st.plotly_chart(px.bar(df, x="sector", y="avg_yearly_return"), use_container_width=True)

# ==========================================================
# TAB 4 – CORRELATION
# ==========================================================
with tab4:
    df = pd.read_sql("SELECT * FROM correlation_matrix", mydb)
    mat = df.pivot(index="symbol_x", columns="symbol_y", values="correlation")
    st.plotly_chart(px.imshow(mat, text_auto=".2f", aspect="auto"),
                     use_container_width=True)

# ==========================================================
# TAB 5 – MONTHLY GAINERS & LOSERS
# ==========================================================
with tab5:
    months = pd.read_sql("""
        SELECT DISTINCT month
        FROM monthly_gainers_losers
        WHERE month BETWEEN '2023-10' AND '2024-11'
        ORDER BY month
    """, mydb)

    selected_month = st.selectbox("Select Month", months.month)

    df = pd.read_sql(
        "SELECT * FROM monthly_gainers_losers WHERE month = %s",
        mydb,
        params=[selected_month]
    )

    c1, c2 = st.columns(2)
    c1.plotly_chart(px.bar(df.sort_values("monthly_return", ascending=False).head(5),
                            x="symbol", y="monthly_return",
                            title="🟢 Top 5 Gainers"), use_container_width=True)
    c2.plotly_chart(px.bar(df.sort_values("monthly_return").head(5),
                            x="symbol", y="monthly_return",
                            title="🔴 Top 5 Losers"), use_container_width=True)
