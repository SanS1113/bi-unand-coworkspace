import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import os
from dotenv import load_dotenv
from sqlalchemy import create_engine

load_dotenv()  

st.set_page_config(page_title="BI Dashboard - UNAND Co-Workspace", layout="wide")

DB_USER = os.getenv("DB_USER", "postgres")
DB_PASS = os.getenv("DB_PASS", "password_postgres")
DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_DM   = os.getenv("DB_DM", "db_unand_workspace")

DB_URI = f"postgresql+psycopg2://{DB_USER}:{DB_PASS}@{DB_HOST}:{DB_PORT}/{DB_DM}"

@st.cache_data
def load_data():
    engine = create_engine(DB_URI)
    q_tx = """
        SELECT ft.*, dd.tanggal, dd.bulan, dd.nama_bulan, dd.weekday, dd.jenis_hari,
               dt.jam, dt.periode_waktu, dp.metode_pembayaran, dv.tipe_pengantaran
        FROM fact_transaction ft
        JOIN dim_date dd ON ft.date_id = dd.date_id
        JOIN dim_time dt ON ft.time_id = dt.time_id
        JOIN dim_payment dp ON ft.payment_id = dp.payment_id
        JOIN dim_delivery dv ON ft.delivery_id = dv.delivery_id
    """
    q_detail = """
        SELECT fs.*, dd.tanggal, dd.bulan, dd.nama_bulan, dd.weekday, dt.jam, dt.periode_waktu,
               pr.kode_produk, pr.nama_produk, pr.tipe, pr.kategori
        FROM fact_sales_detail fs
        JOIN dim_date dd ON fs.date_id = dd.date_id
        JOIN dim_time dt ON fs.time_id = dt.time_id
        JOIN dim_product pr ON fs.product_id = pr.product_id
    """
    q_bep = """
        SELECT fb.*, dd.tanggal, dd.bulan, dd.nama_bulan, dd.jenis_hari
        FROM fact_daily_target_bep fb
        JOIN dim_date dd ON fb.date_id = dd.date_id
    """
    return pd.read_sql(q_tx, engine), pd.read_sql(q_detail, engine), pd.read_sql(q_bep, engine)

df_tx, df_detail, df_bep = load_data()

# ==================== SIDEBAR: 5 FILTER SLICER (MILESTONE 2 SUBBAB F) ====================
st.sidebar.title("🎛️ Filter Analisis BI")

# 1. Filter Tanggal / Bulan
min_date, max_date = df_tx['tanggal'].min(), df_tx['tanggal'].max()
date_range = st.sidebar.date_input("1. Rentang Tanggal:", value=(min_date, max_date), min_value=min_date, max_value=max_date)

# 2. Filter Kategori
kat_list = sorted(df_detail['kategori'].dropna().unique().tolist())
sel_kat = st.sidebar.multiselect("2. Kategori Produk:", kat_list, default=kat_list)

# 3. Filter Produk
prod_list = sorted(df_detail[df_detail['kategori'].isin(sel_kat)]['nama_produk'].unique().tolist())
sel_prod = st.sidebar.multiselect("3. Produk:", prod_list, default=prod_list)

# 4. Filter Metode Pembayaran
pay_list = sorted(df_tx['metode_pembayaran'].unique().tolist())
sel_pay = st.sidebar.multiselect("4. Metode Pembayaran:", pay_list, default=pay_list)

# 5. Filter Tipe Pengantaran
deliv_list = sorted(df_tx['tipe_pengantaran'].unique().tolist())
sel_deliv = st.sidebar.multiselect("5. Tipe Pengantaran:", deliv_list, default=deliv_list)

# Terapkan filter
start_d, end_d = date_range if len(date_range) == 2 else (min_date, max_date)
det_f = df_detail[
    (df_detail['tanggal'] >= start_d) & (df_detail['tanggal'] <= end_d) &
    (df_detail['kategori'].isin(sel_kat)) & (df_detail['nama_produk'].isin(sel_prod))
]
valid_tx_ids = det_f['id_transaksi'].unique()
tx_f = df_tx[
    (df_tx['tanggal'] >= start_d) & (df_tx['tanggal'] <= end_d) &
    (df_tx['metode_pembayaran'].isin(sel_pay)) & (df_tx['tipe_pengantaran'].isin(sel_deliv)) &
    (df_tx['id_transaksi'].isin(valid_tx_ids))
]
det_f = det_f[det_f['id_transaksi'].isin(tx_f['id_transaksi'].unique())]
bep_f = df_bep[(df_bep['tanggal'] >= start_d) & (df_bep['tanggal'] <= end_d)]

st.title("📊 Business Intelligence Dashboard — UNAND Co-Workspace")

# ==================== 1. SALES OVERVIEW (KPI CARDS) ====================
c1, c2, c3, c4 = st.columns(4)
total_sales = tx_f['total'].sum()
total_tx = len(tx_f)
total_items = det_f['jumlah'].sum()
atv = total_sales / total_tx if total_tx > 0 else 0

c1.metric("1. Total Net Sales", f"Rp {total_sales:,.0f}")
c2.metric("2. Total Transactions", f"{total_tx:,}")
c3.metric("3. Total Items Sold", f"{total_items:,} pcs")
c4.metric("4. Average Transaction Value", f"Rp {atv:,.0f}")

tab1, tab2, tab3, tab4 = st.tabs([
    "📈 Tren & Waktu",
    "🍹 Produk & Kategori",
    "💳 Pembayaran & Pengantaran",
    "🎯 Target/BEP & Audit Transaksi"
])

# ==================== TAB 1: TREN, JAM SIBUK & HARI ====================
with tab1:
    # 2. Sales Trend (Line Chart)
    daily_trend = tx_f.groupby('tanggal')['total'].sum().reset_index()
    fig_trend = px.line(daily_trend, x='tanggal', y='total', markers=True, title="Sales Trend Harian")
    st.plotly_chart(fig_trend, use_container_width=True)

    col_h, col_w = st.columns(2)
    with col_h:
        # 5. Sales by Hour (Column Chart)
        hourly = tx_f.groupby(['jam', 'periode_waktu'])['id_transaksi'].count().reset_index(name='jumlah_transaksi')
        fig_hour = px.bar(hourly, x='jam', y='jumlah_transaksi', color='periode_waktu', title="Sales by Hour / Rush Hour")
        st.plotly_chart(fig_hour, use_container_width=True)

    with col_w:
        # 6. Sales by Weekday (Column Chart)
        order_days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
        weekday_df = tx_f.groupby('weekday')['total'].sum().reindex(order_days).dropna().reset_index()
        fig_day = px.bar(weekday_df, x='weekday', y='total', title="Sales by Weekday", color='total')
        st.plotly_chart(fig_day, use_container_width=True)

# ==================== TAB 2: PRODUK & KATEGORI ====================
with tab2:
    prod_only = det_f[det_f['tipe'] == 'PRODUCT']
    col_p1, col_p2 = st.columns(2)
    with col_p1:
        # 3a. Product Performance - Kuantitas Tertinggi (Bar Chart)
        top_qty = prod_only.groupby('nama_produk')['jumlah'].sum().nlargest(10).reset_index()
        fig_qty = px.bar(top_qty, x='jumlah', y='nama_produk', orientation='h', title="Top 10 Produk Terlaris - Kuantitas")
        fig_qty.update_layout(yaxis={'categoryorder': 'total ascending'})
        st.plotly_chart(fig_qty, use_container_width=True)

    with col_p2:
        # 3b. Product Performance - Kontribusi Pendapatan Terbesar (Bar Chart)
        top_rev = prod_only.groupby('nama_produk')['line_total'].sum().nlargest(10).reset_index()
        fig_rev = px.bar(top_rev, x='line_total', y='nama_produk', orientation='h', title="Top 10 Kontribusi Pendapatan Produk")
        fig_rev.update_layout(yaxis={'categoryorder': 'total ascending'})
        st.plotly_chart(fig_rev, use_container_width=True)

    col_c1, col_c2 = st.columns(2)
    with col_c1:
        # 4. Category Performance (Donut Chart)
        cat_perf = det_f.groupby('kategori')['line_total'].sum().reset_index()
        fig_cat = px.pie(cat_perf, names='kategori', values='line_total', hole=0.45, title="Kontribusi Penjualan per Kategori")
        st.plotly_chart(fig_cat, use_container_width=True)
    with col_c2:
        # Lowest Selling Products (KPI #6)
        low_qty = prod_only.groupby('nama_produk')['jumlah'].sum().nsmallest(10).reset_index()
        fig_low = px.bar(low_qty, x='jumlah', y='nama_produk', orientation='h', title="10 Produk Penjualan Terendah (Evaluasi Menu)")
        fig_low.update_layout(yaxis={'categoryorder': 'total descending'})
        st.plotly_chart(fig_low, use_container_width=True)

# ==================== TAB 3: PAYMENT & DELIVERY ====================
with tab3:
    col_pay, col_del = st.columns(2)
    with col_pay:
        # 7. Payment Analysis (Donut Chart)
        pay_df = tx_f.groupby('metode_pembayaran')['id_transaksi'].count().reset_index(name='jumlah_transaksi')
        fig_pay = px.pie(pay_df, names='metode_pembayaran', values='jumlah_transaksi', hole=0.45, title="Distribusi Metode Pembayaran")
        st.plotly_chart(fig_pay, use_container_width=True)

    with col_del:
        # 8. Delivery Analysis (Donut Chart)
        del_df = tx_f.groupby('tipe_pengantaran')['id_transaksi'].count().reset_index(name='jumlah_transaksi')
        fig_del = px.pie(del_df, names='tipe_pengantaran', values='jumlah_transaksi', hole=0.45, title="Distribusi Tipe Pengantaran")
        st.plotly_chart(fig_del, use_container_width=True)

# ==================== TAB 4: TARGET/BEP & AUDIT TRANSAKSI ====================
with tab4:
    # 10. Target & BEP Monitoring (Gauge Chart + Daily Comparison)
    daily_eval = tx_f.groupby('tanggal')['total'].sum().reset_index().merge(bep_f, on='tanggal', how='inner')
    bep_achieved = (daily_eval['total'] >= daily_eval['bep_harian']).sum()
    target_achieved = (daily_eval['total'] >= daily_eval['target_penjualan_harian']).sum()
    total_target_period = daily_eval['target_penjualan_harian'].sum()
    pct_target = (total_sales / total_target_period * 100) if total_target_period > 0 else 0

    g1, g2 = st.columns([1, 2])
    with g1:
        fig_gauge = go.Figure(go.Indicator(
            mode="gauge+number+delta",
            value=pct_target,
            number={'suffix': "%"},
            delta={'reference': 100},
            title={'text': "Pencapaian Target Penjualan (%)"},
            gauge={'axis': {'range': [0, 150]}, 'bar': {'color': "#2E86C1"},
                   'threshold': {'line': {'color': "red", 'width': 4}, 'thickness': 0.75, 'value': 100}}
        ))
        st.plotly_chart(fig_gauge, use_container_width=True)
        st.info(f"**Hari Capai BEP (≥ Rp2 Jt):** {bep_achieved} / {len(daily_eval)} hari operasional\n\n"
                f"**Hari Capai Target Harian:** {target_achieved} / {len(daily_eval)} hari operasional")

    with g2:
        fig_bep = go.Figure()
        fig_bep.add_trace(go.Scatter(x=daily_eval['tanggal'], y=daily_eval['total'], mode='lines', name='Realisasi Penjualan'))
        fig_bep.add_trace(go.Scatter(x=daily_eval['tanggal'], y=daily_eval['target_penjualan_harian'], mode='lines', name='Target Harian', line=dict(dash='dot', color='green')))
        fig_bep.add_hline(y=2000000, line_dash="dash", line_color="red", annotation_text="BEP (Rp 2.000.000)")
        fig_bep.update_layout(title="Evaluasi Realisasi vs Target & BEP Harian")
        st.plotly_chart(fig_bep, use_container_width=True)

    # 9. Transaction Details (Table / Matrix - Pertanyaan #11)
    st.subheader("Rincian Transaksi & Item Produk")
    search_id = st.text_input("Cari ID Transaksi atau No Invoice:")
    audit_df = det_f[['tanggal', 'jam', 'no_invoice', 'id_transaksi', 'nama_produk', 'kategori', 'jumlah', 'harga', 'line_total']]
    if search_id:
        audit_df = audit_df[
            audit_df['id_transaksi'].str.contains(search_id, case=False) |
            audit_df['no_invoice'].astype(str).str.contains(search_id, case=False)
        ]
    st.dataframe(audit_df.sort_values(['tanggal', 'no_invoice'], ascending=[False, True]), use_container_width=True)