"""Regresi dashboard dengan AppTest, Data Mart lokal dan CSV Milestone 4 sebagai pembanding."""
import base64
from datetime import date
from io import BytesIO
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
import streamlit as st
from dotenv import dotenv_values
from sqlalchemy import URL, create_engine
from streamlit.testing.v1 import AppTest


ROOT = Path(__file__).resolve().parents[1]


def chart(app, title):
    for element in app.get('plotly_chart'):
        spec = json.loads(element.proto.spec)
        if spec['layout']['title']['text'] == title:
            return spec['data']
    raise AssertionError(f"Grafik tidak ditemukan: {title}")


def values(trace, axis):
    data = trace[axis]
    if isinstance(data, dict):  # Plotly 6+ juga dapat mengirim typed array.
        return np.frombuffer(base64.b64decode(data['bdata']), dtype=data['dtype'])
    return np.asarray(data)


def table(app, column):
    return next(item.value for item in app.dataframe if column in item.value)


def overview(app):
    return [metric.value for metric in app.metric[:4]]


class DashboardRegression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = next((ROOT / 'dataset').glob('*.csv'))
        cls.lines = pd.read_csv(path, dtype={'no_invoice': str}, parse_dates=['date'])
        cls.tx = cls.lines.drop_duplicates('id_transaksi')

    def setUp(self):
        self.app = AppTest.from_file(str(ROOT / 'dashboard/app.py'), default_timeout=60)
        self.run_app()

    def run_app(self):
        self.app.run()
        self.assertFalse(self.app.exception, [e.message for e in self.app.exception])

    def test_overview_rankings_weekday_and_distributions(self):
        app = self.app
        self.assertEqual(overview(app), ['Rp491.353.200', '13.392', '31.040 pcs', 'Rp36.690'])
        self.assertEqual(len(app.tabs), 4)
        full = table(app, 'Periode')
        self.assertEqual(len(full), 304)
        weekday = pd.to_datetime(full['Periode'], format='%d/%m/%Y').dt.dayofweek < 5
        np.testing.assert_array_equal(full['Target'], np.where(weekday, 1_800_000, 2_000_000))
        np.testing.assert_array_equal(full['BEP'], np.where(weekday, 1_200_000, 1_500_000))
        self.assertEqual((full['Gap Target'] >= 0).sum(), 136)
        self.assertEqual((full['Gap BEP'] >= 0).sum(), 196)
        self.assertEqual((full['Target'].sum(), full['BEP'].sum()), (564_600_000, 390_900_000))
        self.assertEqual((full['Gap Target'].sum(), full['Gap BEP'].sum()), (-73_246_800, 100_453_200))
        products = self.lines[self.lines.tipe.eq('PRODUCT')].groupby('kode_produk', as_index=False).agg(
            jumlah=('jumlah', 'sum'), bruto=('line_total', 'sum'))
        for title, measure, ascending in [
            ('Top 10 produk berdasarkan kuantitas', 'jumlah', False),
            ('Top 10 produk berdasarkan penjualan bruto', 'bruto', False),
            ('10 produk dengan kuantitas terendah', 'jumlah', True),
        ]:
            expected = products.sort_values([measure, 'kode_produk'], ascending=[ascending, True]).head(10)
            trace = chart(app, title)[0]
            self.assertEqual([s.split(' · ')[-1] for s in trace['y']], expected.kode_produk.tolist())
            np.testing.assert_array_equal(values(trace, 'x'), expected[measure])
        categories = self.lines.groupby('kategori').line_total.sum().sort_values(ascending=False)
        trace = chart(app, 'Kontribusi penjualan bruto per kategori')[0]
        np.testing.assert_array_equal(values(trace, 'x'), categories.loc[trace['y']])
        for name, (percentage,) in zip(trace['y'], trace['customdata']):
            self.assertAlmostEqual(float(percentage.rstrip('%').replace(',', '.')),
                                   100 * categories[name] / categories.sum(), places=2)
        hourly = self.tx.groupby('hour').size()
        observed = {hour: count for trace in chart(app, 'Jumlah transaksi per jam')
                    for hour, count in zip(values(trace, 'x'), values(trace, 'y'))}
        self.assertEqual(observed, hourly.to_dict())
        self.assertTrue(any(f'{hourly.idxmax():02d}.00' in c.value for c in app.caption))
        per_day = self.tx.groupby('date').total.sum()
        weekday = per_day.groupby(per_day.index.dayofweek)
        for option, expected in [('Total penjualan neto', weekday.sum()),
                                 ('Rata-rata penjualan per tanggal tercatat', weekday.mean()),
                                 ('Jumlah transaksi', self.tx.groupby(self.tx.date.dt.dayofweek).size())]:
            app.selectbox[1].select(option)
            self.run_app()
            trace = chart(app, f'{option} menurut hari')[0]
            expected = expected.reindex(range(7))
            if option != 'Rata-rata penjualan per tanggal tercatat':
                expected = expected.fillna(0)
            np.testing.assert_allclose(values(trace, 'y'), expected.to_numpy(), equal_nan=True)
        for label, key in [('Metode pembayaran', 'metode_pembayaran'), ('Tipe pengantaran', 'tipe_pengantaran')]:
            rows = table(app, label).set_index(label)
            expected = self.tx.groupby(key).total
            np.testing.assert_array_equal(rows['Transaksi'], expected.size().loc[rows.index])
            np.testing.assert_array_equal(rows['Neto'], expected.sum().loc[rows.index])
            np.testing.assert_allclose(rows['% transaksi'], 100 * rows.Transaksi / len(self.tx))
            np.testing.assert_allclose(rows['% neto'], 100 * rows.Neto / self.tx.total.sum())

    def test_partial_weeks_and_months(self):
        app = self.app
        start, end = date(2026, 1, 29), date(2026, 3, 3)
        app.date_input[0].set_value((start, end))
        self.run_app()
        selected = self.tx[self.tx.date.dt.date.between(start, end)]
        calendar = pd.date_range(start, end)
        daily = selected.groupby('date').total.agg(['sum', 'size']).reindex(calendar, fill_value=0)
        daily_ref = table(app, 'Periode').copy()
        day_counts = app.info[0].value
        for selection, frequency in [('Harian', 'D'), ('Mingguan', 'W-SUN'), ('Bulanan', 'M')]:
            app.selectbox[0].select(selection)
            app.selectbox[2].select(selection)
            self.run_app()
            periods = calendar.to_period(frequency)
            expected = daily.groupby(periods).sum()
            trace = chart(app, f'Penjualan neto {selection.lower()}')[0]
            np.testing.assert_array_equal(values(trace, 'y'), expected['sum'])
            np.testing.assert_array_equal([r[1] for r in trace['customdata']], expected['size'])
            self.assertEqual(sum(values(trace, 'y')), selected.total.sum())
            rows = table(app, 'Periode')
            for col in ['Realisasi', 'Target', 'BEP']:
                np.testing.assert_array_equal(rows[col], daily_ref[col].groupby(periods).sum())
            for ref in ['Target', 'BEP']:
                np.testing.assert_allclose(rows[f'% {ref}'], 100 * rows.Realisasi / rows[ref])
                np.testing.assert_array_equal(rows[f'Gap {ref}'], rows.Realisasi - rows[ref])
                np.testing.assert_array_equal(rows[f'Status {ref}'].eq('Tercapai'), rows.Realisasi >= rows[ref])
            self.assertEqual(app.info[0].value, day_counts)

    def test_combined_filters_and_complete_invoice(self):
        app = self.app
        app.date_input[0].set_value((date(2026, 1, 2), date(2026, 1, 31)))
        self.run_app()
        kpis = overview(app)
        evaluation = table(app, 'Periode').copy()
        app.multiselect[0].set_value(['MANUAL BREW'])
        self.run_app()
        app.multiselect[1].set_value(['MB-001'])
        self.run_app()
        self.assertEqual(overview(app), kpis)
        app.multiselect[2].set_value(['CASH'])
        app.multiselect[3].set_value(['TA'])
        self.run_app()
        pd.testing.assert_frame_equal(table(app, 'Periode'), evaluation)
        self.assertEqual(overview(app), ['Rp2.699.000', '58', '172 pcs', 'Rp46.534'])
        lines = self.lines[self.lines.date.between('2026-01-02', '2026-01-31') &
                           self.lines.metode_pembayaran.eq('CASH') & self.lines.tipe_pengantaran.eq('TA')]
        candidates = lines[lines.kode_produk.eq('MB-001')]
        self.assertEqual(len(app.selectbox[-1].options), candidates.id_transaksi.nunique())
        self.assertEqual(values(chart(app, 'Top 10 produk berdasarkan penjualan bruto')[0], 'x').sum(),
                         candidates.line_total.sum())
        tx_id = next(tx for tx in candidates.id_transaksi if lines[lines.id_transaksi.eq(tx)].kode_produk.nunique() > 1)
        all_lines = lines[lines.id_transaksi.eq(tx_id)]
        header = all_lines.iloc[0]
        app.text_input[0].set_value(header.no_invoice)
        self.run_app()
        app.selectbox[-1].select(tx_id)
        with patch('streamlit.download_button', wraps=st.download_button) as download:
            self.run_app()
        invoice = table(app, 'Subtotal')
        self.assertEqual(len(invoice), 1)
        self.assertEqual(invoice['Total transaksi'].iloc[0], header.total)
        detail = table(app, 'kode_produk')
        self.assertEqual(detail.line_total.sum(), header.subtotal)
        self.assertTrue(any('**Balance**' in item.value for item in app.markdown))
        export = pd.read_csv(BytesIO(download.call_args.args[1]), dtype={'no_invoice': str})
        for actual in [detail, export]:
            cols = actual.columns.tolist()
            pd.testing.assert_frame_equal(actual.sort_values(cols).reset_index(drop=True),
                                          all_lines[cols].sort_values(cols).reset_index(drop=True), check_dtype=False)
        app.text_input[0].set_value('[')
        self.run_app()
        self.assertTrue(any('Tidak ada invoice' in item.value for item in app.info))

    def test_empty_scopes_and_zero_denominators(self):
        app = self.app
        app.date_input[0].set_value((date(2026, 1, 1), date(2026, 1, 1)))
        app.multiselect[2].set_value([])
        self.run_app()
        self.assertEqual(overview(app), ['Rp0', '0', '0 pcs', 'Rp0'])
        self.assertEqual(len(table(app, 'Periode')), 1)
        self.assertEqual(table(app, 'Periode')['% Target'].iat[0], 0)
        lowest = chart(app, '10 produk dengan kuantitas terendah')[0]
        self.assertEqual(len(lowest['y']), 10)
        self.assertTrue((values(lowest, 'x') == 0).all())
        codes = self.lines.loc[self.lines.tipe.eq('PRODUCT'), 'kode_produk'].drop_duplicates().sort_values().head(10)
        self.assertEqual([s.split(' · ')[-1] for s in lowest['y']], codes.tolist())
        read = pd.read_sql

        def zero_reference(query, conn):
            frame = read(query, conn)
            if 'fact_daily_target_bep' in query:
                frame[['target_penjualan_harian', 'bep_harian']] = 0
            return frame

        st.cache_data.clear()
        self.addCleanup(st.cache_data.clear)
        with patch('pandas.read_sql', side_effect=zero_reference):
            self.run_app()
        self.assertTrue(table(app, 'Periode')[['% Target', '% BEP']].isna().all().all())
        self.assertEqual(app.metric[-1].value, '—')

    def test_missing_targets_or_empty_mart(self):
        read = pd.read_sql
        self.addCleanup(st.cache_data.clear)
        for all_empty in (False, True):
            def read_subset(query, conn):
                if all_empty or 'fact_daily_target_bep' in query:
                    query += ' WHERE FALSE'
                return read(query, conn)

            st.cache_data.clear()
            with patch('pandas.read_sql', side_effect=read_subset):
                self.run_app()
            if all_empty:
                self.assertFalse(self.app.metric)
                self.assertTrue(any('Belum ada tanggal' in item.value for item in self.app.info))
            else:
                self.assertTrue(table(self.app, 'Periode').empty)
                self.assertEqual(self.app.metric[-1].value, '—')


class MartRegression(unittest.TestCase):
    def test_header_dan_seluruh_detail_sama_dengan_csv(self):
        cfg = {**dotenv_values(ROOT / '.env'), **os.environ}
        url = URL.create('postgresql+psycopg2', username=cfg.get('DB_USER', 'postgres'),
                         password=cfg.get('DB_PASS'), host=cfg.get('DB_HOST', 'localhost'),
                         port=int(cfg.get('DB_PORT', '5432')), database=cfg.get('DB_DM', 'db_unand_workspace_rev'))
        engine = create_engine(url)
        self.addCleanup(engine.dispose)
        source = pd.read_csv(next((ROOT / 'dataset').glob('*.csv')), dtype={'no_invoice': str},
                             parse_dates=['datetime', 'date'])
        context = """
            JOIN public.dim_date d USING (date_id)
            JOIN public.dim_time h USING (time_id)
            JOIN public.dim_payment m USING (payment_id)
            JOIN public.dim_delivery v USING (delivery_id)
        """
        common = """id_transaksi, no_invoice, datetime, d.tanggal AS date, h.jam AS hour,
                    d.weekday, m.metode_pembayaran, v.tipe_pengantaran, dibayarkan, kembalian"""
        with engine.connect().execution_options(isolation_level='REPEATABLE READ') as conn:
            headers = pd.read_sql(f"""SELECT {common}, subtotal, discount, total
                FROM public.vw_transaction {context}""", conn, parse_dates=['date'])
            lines = pd.read_sql(f"""SELECT {common}, subtotal_transaksi AS subtotal,
                discount_transaksi AS discount, total_transaksi AS total, jumlah, harga, line_total,
                p.kode_produk, p.nama_produk, p.nama_pos, p.tipe, p.kategori
                FROM public.fact_sales {context} JOIN public.dim_product p USING (product_id)""",
                conn, parse_dates=['date'])
        expected_headers = source[headers.columns].drop_duplicates()
        self.assertTrue(headers.id_transaksi.is_unique)
        self.assertTrue(expected_headers.id_transaksi.is_unique)
        for actual, expected in [(headers, expected_headers), (lines, source)]:
            cols = actual.columns.tolist()
            pd.testing.assert_frame_equal(
                actual.sort_values(cols).reset_index(drop=True),
                expected[cols].sort_values(cols).reset_index(drop=True),
                check_dtype=False, check_exact=True)

