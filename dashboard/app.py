import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import os
from pathlib import Path
from dotenv import load_dotenv
from sqlalchemy import URL, create_engine

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

st.set_page_config(page_title="BI Dashboard - UNAND Co-Workspace", layout="wide")

DB_USER = os.getenv("DB_USER", "postgres")
DB_PASS = os.getenv("DB_PASS")
DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_DM   = os.getenv("DB_DM", "db_unand_workspace_rev")

DB_URI = URL.create("postgresql+psycopg2", username=DB_USER, password=DB_PASS,
                    host=DB_HOST, port=int(DB_PORT), database=DB_DM)

@st.cache_data
def load_data():
    engine = create_engine(DB_URI)
    q_tx = """
        SELECT ft.*, dd.tanggal, dd.bulan, dd.nama_bulan, dd.weekday, dd.jenis_hari,
               dt.jam, dt.periode_waktu, dp.metode_pembayaran, dv.tipe_pengantaran
        FROM public.vw_transaction ft
        JOIN public.dim_date dd ON ft.date_id = dd.date_id
        JOIN public.dim_time dt ON ft.time_id = dt.time_id
        JOIN public.dim_payment dp ON ft.payment_id = dp.payment_id
        JOIN public.dim_delivery dv ON ft.delivery_id = dv.delivery_id
    """
    q_detail = """
        SELECT fs.sales_id, fs.date_id, fs.time_id, fs.product_id, fs.id_transaksi, fs.no_invoice,
               fs.jumlah, fs.harga, fs.line_total, dd.tanggal, dd.bulan, dd.nama_bulan, dd.weekday, dt.jam, dt.periode_waktu,
               pr.kode_produk, pr.nama_produk, pr.tipe, pr.kategori
        FROM public.fact_sales fs
        JOIN public.dim_date dd ON fs.date_id = dd.date_id
        JOIN public.dim_time dt ON fs.time_id = dt.time_id
        JOIN public.dim_product pr ON fs.product_id = pr.product_id
    """
    q_bep = """
        SELECT fb.*, dd.tanggal, dd.bulan, dd.nama_bulan, dd.jenis_hari
        FROM public.fact_daily_target_bep fb
        JOIN public.dim_date dd ON fb.date_id = dd.date_id
    """
    q_product = "SELECT product_id, kode_produk, nama_produk, tipe, kategori FROM public.dim_product"
    try:
        with engine.connect().execution_options(isolation_level="REPEATABLE READ") as conn:
            tx, detail, bep, product = (pd.read_sql(query, conn) for query in (q_tx, q_detail, q_bep, q_product))
            if not tx['id_transaksi'].is_unique:
                raise ValueError("Beberapa header ditemukan untuk ID transaksi yang sama.")
            if not detail['sales_id'].is_unique or set(detail['id_transaksi']) != set(tx['id_transaksi']):
                raise ValueError("Detail penjualan dan header transaksi tidak konsisten.")
            return tx, detail, bep, product
    finally:
        engine.dispose()

def integer(value):
    return f"{value:,.0f}".replace(",", ".")


def rupiah(value):
    sign = "-" if value < 0 else ""
    return f"{sign}Rp{integer(abs(value))}"


def percent(value):
    return f"{value:.2f}%".replace(".", ",") if pd.notna(value) else "—"


def share(values, denominator):
    if denominator == 0:
        return pd.Series(float('nan'), index=values.index)
    return 100 * values / denominator


PERIODS = {"Harian": "D", "Mingguan": "W-SUN", "Bulanan": "M"}


def summarize_periods(daily, granularity, measures):
    dates = pd.to_datetime(daily['tanggal'])
    groups = daily.assign(tanggal=dates).groupby(dates.dt.to_period(PERIODS[granularity]), sort=True)
    result = groups[measures].sum().reset_index(drop=True)
    first = groups['tanggal'].min().reset_index(drop=True)
    last = groups['tanggal'].max().reset_index(drop=True)
    result['mulai'] = first
    start_label = first.dt.strftime('%d/%m/%Y')
    result['Periode'] = start_label.where(first.eq(last), start_label + ' – ' + last.dt.strftime('%d/%m/%Y'))
    return result


def show_chart(fig):
    fig.update_layout(separators=',.')
    st.plotly_chart(fig, use_container_width=True)


def ranking_chart(rows, label, measure, title, unit, contribution=False):
    fig = px.bar(rows, y=label, x=measure, orientation='h', title=title,
                 custom_data=['kontribusi'] if contribution else None)
    amount = 'Rp%{x:,.0f}' if unit == 'Rp' else '%{x:,.0f} pcs'
    hover = '%{y}<br>' + amount
    if contribution:
        hover += '<br>Kontribusi: %{customdata[0]}'
    label_text = amount + ' · %{customdata[0]}' if contribution else amount
    fig.update_traces(texttemplate=label_text, textposition='auto', hovertemplate=hover + '<extra></extra>')
    fig.update_yaxes(categoryorder='array', categoryarray=rows[label].tolist(), autorange='reversed', title=None)
    fig.update_xaxes(title='Penjualan bruto (Rp)' if unit == 'Rp' else 'Kuantitas (pcs)')
    fig.update_layout(height=max(350, 32 * len(rows) + 140))
    show_chart(fig)


def show_table(frame, formats):
    st.dataframe(frame.style.format(formats, na_rep='—'), hide_index=True, use_container_width=True)


df_tx, df_detail, df_bep, df_product = load_data()
# PostgreSQL dapat mengembalikan kolom bertipe object untuk hasil kosong.
df_tx['total'] = pd.to_numeric(df_tx['total'])
for column in ('jumlah', 'line_total'):
    df_detail[column] = pd.to_numeric(df_detail[column])

# ==================== SIDEBAR: 5 FILTER SLICER (MILESTONE 2 SUBBAB F) ====================
st.sidebar.title("🎛️ Filter Analisis BI")

# 1. Filter Tanggal / Bulan
dates = pd.concat([df_bep['tanggal'], df_tx['tanggal']]).dropna()
if dates.empty:
    st.info("Belum ada tanggal transaksi atau target di Data Mart.")
    st.stop()
min_date, max_date = dates.min(), dates.max()
date_range = st.sidebar.date_input("1. Rentang Tanggal:", value=(min_date, max_date), min_value=min_date, max_value=max_date)

# 2. Filter Kategori
kat_list = sorted(df_product['kategori'].dropna().unique().tolist())
sel_kat = st.sidebar.multiselect("2. Kategori Produk:", kat_list, default=kat_list)

# 3. Filter Produk
catalog = df_product[df_product['kategori'].isin(sel_kat)].sort_values(['nama_produk', 'kode_produk'])
product_labels = (catalog['nama_produk'] + ' · ' + catalog['kode_produk']).set_axis(catalog['kode_produk'])
prod_list = catalog['kode_produk'].tolist()
sel_prod = st.sidebar.multiselect("3. Produk:", prod_list, default=prod_list, format_func=product_labels.get)
catalog = catalog[catalog['kode_produk'].isin(sel_prod)]

# 4. Filter Metode Pembayaran
pay_list = sorted(df_tx['metode_pembayaran'].unique().tolist())
sel_pay = st.sidebar.multiselect("4. Metode Pembayaran:", pay_list, default=pay_list)

# 5. Filter Tipe Pengantaran
deliv_list = sorted(df_tx['tipe_pengantaran'].unique().tolist())
sel_deliv = st.sidebar.multiselect("5. Tipe Pengantaran:", deliv_list, default=deliv_list)

# Terapkan filter
if len(date_range) != 2:
    st.info("Pilih tanggal awal dan akhir untuk menampilkan analisis.")
    st.stop()
start_d, end_d = date_range
tx_business = df_tx[df_tx['tanggal'].between(start_d, end_d)]
tx_f = tx_business[tx_business['metode_pembayaran'].isin(sel_pay)
                   & tx_business['tipe_pengantaran'].isin(sel_deliv)]
detail_base = df_detail[df_detail['id_transaksi'].isin(tx_f['id_transaksi'])]
det_f = detail_base[detail_base['product_id'].isin(catalog['product_id'])]
bep_f = df_bep[df_bep['tanggal'].between(start_d, end_d)]

st.title("📊 Business Intelligence Dashboard — UNAND Co-Workspace")
st.caption("Tanggal berlaku untuk semua analisis. Pembayaran dan pengantaran berlaku untuk "
           "ringkasan, tren, produk, distribusi, dan audit. Kategori dan produk hanya "
           "memfilter analisis produk dan daftar invoice untuk audit. Target/BEP hanya mengikuti tanggal.")
st.caption(f"Periode analisis {start_d:%d/%m/%Y} – {end_d:%d/%m/%Y}, termasuk kedua tanggal.")

# ==================== 1. SALES OVERVIEW (KPI CARDS) ====================
c1, c2, c3, c4 = st.columns(4)
total_sales = tx_f['total'].sum()
total_tx = len(tx_f)
total_products = detail_base.loc[detail_base['tipe'].eq('PRODUCT'), 'jumlah'].sum()
atv = total_sales / total_tx if total_tx > 0 else 0

c1.metric("1. Total Net Sales", rupiah(total_sales), help="Jumlah total neto seluruh header transaksi terfilter.")
c2.metric("2. Total Transactions", integer(total_tx), help="Jumlah header unik dalam cakupan transaksi.")
c3.metric("3. Total Products Sold", f"{integer(total_products)} pcs",
          help="Jumlah unit bertipe PRODUCT pada transaksi terfilter. EXTRA dikecualikan.")
c4.metric("4. Average Transaction Value", rupiah(atv), help="Total Net Sales dibagi Total Transactions.")

tab1, tab2, tab3, tab4 = st.tabs([
    "📈 Tren & Waktu",
    "🍹 Produk & Kategori",
    "💳 Pembayaran & Pengantaran",
    "🎯 Target/BEP & Audit Transaksi"
])

with tab1:
    trend_grain = st.selectbox("Periode tren penjualan", list(PERIODS))
    calendar = pd.DataFrame({'tanggal': pd.date_range(start_d, end_d).date})
    sales = tx_f.groupby('tanggal', as_index=False).agg(total=('total', 'sum'), transaksi=('id_transaksi', 'size'))
    daily_trend = calendar.merge(sales, on='tanggal', how='left', validate='one_to_one').fillna(0)
    trend = summarize_periods(daily_trend, trend_grain, ['total', 'transaksi'])
    fig = px.line(trend, x='mulai', y='total', markers=True, custom_data=['Periode', 'transaksi'],
                  title=f"Penjualan neto {trend_grain.lower()}", labels={'mulai': 'Tanggal', 'total': 'Penjualan neto (Rp)'})
    if trend_grain == 'Bulanan':
        months = ['Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni',
                  'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember']
        fig.update_xaxes(title='Bulan', tickmode='array', tickvals=trend['mulai'].tolist(),
                         ticktext=[f"{months[d.month - 1]} {d.year}" for d in trend['mulai']],
                         tickangle=-45, automargin=True)
    fig.update_traces(hovertemplate='%{customdata[0]}<br>Neto: Rp%{y:,.0f}<br>Transaksi: %{customdata[1]:,.0f}<extra></extra>')
    show_chart(fig)
    st.caption("Tanggal tanpa transaksi dalam cakupan filter bernilai nol. Minggu dimulai Senin. "
               "Periode pertama dan terakhir hanya mencakup tanggal yang dipilih.")

    col_h, col_w = st.columns(2)
    with col_h:
        hourly = tx_f.groupby(['jam', 'periode_waktu'], as_index=False).agg(transaksi=('id_transaksi', 'size')).sort_values('jam')
        fig = px.bar(hourly, x='jam', y='transaksi', color='periode_waktu', title="Jumlah transaksi per jam",
                     labels={'jam': 'Jam', 'transaksi': 'Jumlah transaksi', 'periode_waktu': 'Periode waktu'})
        fig.update_xaxes(dtick=1)
        show_chart(fig)
        if hourly.empty:
            st.caption("Belum ada transaksi untuk menentukan jam tersibuk.")
        else:
            peak = hourly['transaksi'].max()
            hours = ', '.join(f"{hour:02d}.00" for hour in hourly.loc[hourly['transaksi'].eq(peak), 'jam'])
            st.caption(f"Jam tersibuk: {hours} · {integer(peak)} transaksi per jam tersebut.")

    with col_w:
        measures = ['Total penjualan neto', 'Rata-rata penjualan per tanggal tercatat', 'Jumlah transaksi']
        measure = st.selectbox("Ukuran per hari dalam minggu", measures)
        weekdays = ['Senin', 'Selasa', 'Rabu', 'Kamis', 'Jumat', 'Sabtu', 'Minggu']
        weekday = tx_f.groupby(pd.to_datetime(tx_f['tanggal']).dt.dayofweek).agg(
            neto=('total', 'sum'), transaksi=('id_transaksi', 'size'), tercatat=('tanggal', 'nunique')
        ).reindex(range(7), fill_value=0)
        weekday['rata_rata'] = weekday['neto'].div(weekday['tercatat'].where(weekday['tercatat'].gt(0)))
        weekday['Hari'] = weekdays
        column = dict(zip(measures, ['neto', 'rata_rata', 'transaksi']))[measure]
        fig = px.bar(weekday, x='Hari', y=column, title=f"{measure} menurut hari", custom_data=['tercatat'],
                     labels={column: 'Jumlah transaksi' if column == 'transaksi' else 'Penjualan neto (Rp)'})
        amount = '%{y:,.0f} transaksi' if column == 'transaksi' else 'Rp%{y:,.0f}'
        fig.update_traces(hovertemplate='%{x}<br>' + amount + '<br>Tanggal tercatat: %{customdata[0]}<extra></extra>')
        show_chart(fig)
        st.caption("Rata-rata membagi penjualan neto dengan jumlah tanggal unik yang memiliki transaksi terfilter "
                   "pada hari tersebut. Tanpa tanggal tercatat, rata-rata tidak tersedia.")

with tab2:
    st.caption("Penjualan bruto menjumlahkan line_total detail sebelum diskon tingkat transaksi. "
               "Peringkat produk hanya mencakup tipe PRODUCT.")
    products = catalog.loc[catalog['tipe'].eq('PRODUCT'), ['product_id', 'kode_produk', 'nama_produk']].copy()
    product_sales = det_f.loc[det_f['tipe'].eq('PRODUCT')].groupby('product_id', as_index=False).agg(
        jumlah=('jumlah', 'sum'), bruto=('line_total', 'sum')
    )
    ranked = products.merge(product_sales, on='product_id', how='left', validate='one_to_one')
    ranked['Produk'] = ranked['nama_produk'] + ' · ' + ranked['kode_produk']
    sold = ranked[ranked['jumlah'].notna()]
    col_p1, col_p2 = st.columns(2)
    with col_p1:
        top_qty = sold.sort_values(['jumlah', 'kode_produk'], ascending=[False, True]).head(10)
        ranking_chart(top_qty, 'Produk', 'jumlah', 'Top 10 produk berdasarkan kuantitas', 'pcs')
    with col_p2:
        top_rev = sold.sort_values(['bruto', 'kode_produk'], ascending=[False, True]).head(10)
        ranking_chart(top_rev, 'Produk', 'bruto', 'Top 10 produk berdasarkan penjualan bruto', 'Rp')

    col_c1, col_c2 = st.columns(2)
    with col_c1:
        categories = det_f.groupby('kategori', as_index=False).agg(bruto=('line_total', 'sum'))
        categories = categories.sort_values(['bruto', 'kategori'], ascending=[False, True])
        categories['kontribusi'] = share(categories['bruto'], categories['bruto'].sum()).map(percent)
        ranking_chart(categories, 'kategori', 'bruto', 'Kontribusi penjualan bruto per kategori', 'Rp', contribution=True)
        st.caption("Kontribusi memakai total bruto semua detail terfilter, termasuk tipe EXTRA bila terpilih.")
    with col_c2:
        lowest = ranked.assign(jumlah=ranked['jumlah'].fillna(0)).sort_values(['jumlah', 'kode_produk']).head(10)
        ranking_chart(lowest, 'Produk', 'jumlah', '10 produk dengan kuantitas terendah', 'pcs')
        st.caption("Nol berarti tidak ada penjualan dalam cakupan filter. Data stok dan status aktif menu "
                   "belum tersedia untuk menyimpulkan minat pelanggan.")
    if det_f.empty:
        st.info("Tidak ada detail penjualan yang cocok dengan filter produk dan transaksi.")

with tab3:
    for panel, key, label in zip(st.columns(2), ['metode_pembayaran', 'tipe_pengantaran'],
                                 ['Metode pembayaran', 'Tipe pengantaran']):
        with panel:
            distribution = tx_f.groupby(key, as_index=False).agg(
                Transaksi=('id_transaksi', 'size'), Neto=('total', 'sum')
            ).rename(columns={key: label})
            distribution['% transaksi'] = share(distribution['Transaksi'], total_tx)
            distribution['% neto'] = share(distribution['Neto'], total_sales)
            fig = px.pie(distribution, names=label, values='Transaksi', hole=0.45,
                         title=f"Distribusi transaksi menurut {label.lower()}")
            fig.update_traces(hovertemplate='%{label}<br>%{value:,.0f} transaksi · %{percent:.2%}<extra></extra>')
            show_chart(fig)
            show_table(distribution[[label, 'Transaksi', '% transaksi', 'Neto', '% neto']],
                       {'Transaksi': integer, '% transaksi': percent, 'Neto': rupiah, '% neto': percent})
    if tx_f.empty:
        st.info("Tidak ada transaksi untuk cakupan pembayaran dan pengantaran ini.")

with tab4:
    daily_sales = tx_business.groupby('tanggal', as_index=False)['total'].sum()
    daily_eval = bep_f.merge(daily_sales, on='tanggal', how='left', validate='one_to_one').sort_values('tanggal')
    daily_eval['total'] = daily_eval['total'].fillna(0)
    bep_achieved = (daily_eval['total'] >= daily_eval['bep_harian']).sum()
    target_achieved = (daily_eval['total'] >= daily_eval['target_penjualan_harian']).sum()
    total_target_period = daily_eval['target_penjualan_harian'].sum()
    total_bep_period = daily_eval['bep_harian'].sum()
    realized = daily_eval['total'].sum()
    pct_target = realized / total_target_period * 100 if total_target_period else None
    pct_bep = realized / total_bep_period * 100 if total_bep_period else None
    st.caption("Simulasi memakai seluruh tanggal bertarget dalam rentang terpilih. Tanggal tanpa transaksi "
               "memiliki realisasi nol. Jadwal operasional aktual belum dikonfirmasi. Target dan BEP "
               "adalah acuan sintetis. Biaya operasional aktual belum dihitung.")
    target_grain = st.selectbox("Periode evaluasi Target/BEP", list(PERIODS))
    evaluation = summarize_periods(daily_eval, target_grain, ['total', 'target_penjualan_harian', 'bep_harian']).rename(
        columns={'total': 'Realisasi', 'target_penjualan_harian': 'Target', 'bep_harian': 'BEP'})
    for ref in ['Target', 'BEP']:
        evaluation[f'% {ref}'] = 100 * evaluation['Realisasi'] / evaluation[ref].where(evaluation[ref].ne(0))
        evaluation[f'Gap {ref}'] = evaluation['Realisasi'] - evaluation[ref]
        evaluation[f'Status {ref}'] = evaluation[f'Gap {ref}'].ge(0).map({True: 'Tercapai', False: 'Belum tercapai'})

    g1, g2 = st.columns([1, 2])
    with g1:
        if pct_target is None:
            st.info("Persentase pencapaian target tidak tersedia karena total target nol.")
        else:
            fig_gauge = go.Figure(go.Indicator(
                mode="gauge+number+delta", value=pct_target, number={'suffix': "%", 'valueformat': '.2f'},
                delta={'reference': 100}, title={'text': "Pencapaian target penjualan"},
                gauge={'axis': {'range': [0, max(150, pct_target)]}, 'bar': {'color': "#2E86C1"},
                       'threshold': {'line': {'color': "red", 'width': 4}, 'thickness': 0.75, 'value': 100}}))
            show_chart(fig_gauge)
        st.metric("Realisasi penjualan bisnis", rupiah(realized))
        st.metric("Total target", rupiah(total_target_period), f"{rupiah(realized - total_target_period)} terhadap target")
        st.metric("Total BEP", rupiah(total_bep_period), f"{rupiah(realized - total_bep_period)} terhadap BEP")
        st.metric("Pencapaian BEP", percent(pct_bep))
        st.info(f"Hari mencapai target: {target_achieved} / {len(daily_eval)} tanggal simulasi\n\n"
                f"Hari mencapai BEP: {bep_achieved} / {len(daily_eval)} tanggal simulasi")

    with g2:
        fig = go.Figure()
        for col, dash in [('Realisasi', 'solid'), ('Target', 'dot'), ('BEP', 'dash')]:
            fig.add_scatter(x=evaluation['mulai'], y=evaluation[col], name=col, mode='lines+markers',
                            line={'dash': dash}, customdata=evaluation['Periode'],
                            hovertemplate='%{customdata}<br>' + col + ': Rp%{y:,.0f}<extra></extra>')
        fig.update_layout(title=f"Realisasi, target dan BEP {target_grain.lower()}", xaxis_title="Tanggal",
                          yaxis_title="Nilai (Rp)", hovermode="x unified")
        show_chart(fig)
    st.caption("Pencapaian periode membagi jumlah realisasi dengan jumlah acuan pada tanggal yang sama. "
               "Gap adalah realisasi dikurangi acuan. Jumlah hari tercapai selalu dihitung per tanggal.")
    evaluation_columns = ['Periode', 'Realisasi', 'Target', 'BEP', '% Target', '% BEP',
                          'Gap Target', 'Gap BEP', 'Status Target', 'Status BEP']
    show_table(evaluation[evaluation_columns], {'Realisasi': rupiah, 'Target': rupiah, 'BEP': rupiah,
               '% Target': percent, '% BEP': percent, 'Gap Target': rupiah, 'Gap BEP': rupiah})

    st.subheader("Audit transaksi")
    search = st.text_input("Cari ID transaksi atau nomor invoice").strip()
    candidates = tx_f[tx_f['id_transaksi'].isin(det_f['id_transaksi'])]
    if search:
        candidates = candidates[candidates['id_transaksi'].str.contains(search, case=False, regex=False) |
                                candidates['no_invoice'].str.contains(search, case=False, regex=False)]
    candidates = candidates.sort_values(['datetime', 'id_transaksi'], ascending=[False, True]).set_index('id_transaksi')
    if candidates.empty:
        st.info("Tidak ada invoice yang cocok dengan filter dan pencarian.")
    else:
        invoice_labels = candidates.index.to_series() + ' · Invoice ' + candidates['no_invoice']
        selected = st.selectbox("Pilih transaksi untuk melihat invoice lengkap", candidates.index.tolist(),
                                index=None, format_func=invoice_labels.get, placeholder="Pilih transaksi")
        if selected is not None:
            header = candidates.loc[selected]
            st.write("**Ringkasan transaksi**")
            summary = pd.DataFrame([{
                'ID transaksi': selected, 'No. invoice': header['no_invoice'],
                'Tanggal dan waktu': header['datetime'].strftime('%d/%m/%Y %H:%M:%S'),
                'Metode pembayaran': header['metode_pembayaran'], 'Tipe pengantaran': header['tipe_pengantaran'],
                'Subtotal': header['subtotal'], 'Diskon': header['discount'], 'Total transaksi': header['total'],
                'Dibayarkan': header['dibayarkan'], 'Kembalian': header['kembalian'],
            }])
            show_table(summary, {col: rupiah for col in ['Subtotal', 'Diskon', 'Total transaksi', 'Dibayarkan', 'Kembalian']})
            st.write("**Seluruh detail produk pada invoice**")
            columns = ['id_transaksi', 'no_invoice', 'kode_produk', 'nama_produk', 'tipe', 'kategori', 'jumlah', 'harga', 'line_total']
            lines = detail_base.loc[detail_base['id_transaksi'].eq(selected)].sort_values('sales_id')[columns]
            show_table(lines.iloc[:, 2:], {'jumlah': integer, 'harga': rupiah, 'line_total': rupiah})
            detail_total = lines['line_total'].sum()
            gap = detail_total - header['subtotal']
            status = "Balance" if gap == 0 else "Tidak Balance"
            st.write(f"**{status}** · Jumlah line total {rupiah(detail_total)} · Subtotal invoice "
                     f"{rupiah(header['subtotal'])} · Selisih {rupiah(gap)}")
            st.download_button("Unduh rincian invoice (CSV)", lines.to_csv(index=False).encode('utf-8-sig'),
                               file_name=f"audit_{selected}.csv", mime="text/csv")
