-- Jalankan di database revisi atau mart hasil restore.
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL search_path = public, pg_catalog;

SELECT current_database(), table_type, count(*) AS objek
FROM information_schema.tables WHERE table_schema = 'public' GROUP BY table_type;
SELECT count(*) AS fk FROM information_schema.table_constraints
WHERE table_schema = 'public' AND constraint_type = 'FOREIGN KEY';
SELECT 'dim_date' AS tabel, count(*) AS baris FROM dim_date
UNION ALL SELECT 'dim_time', count(*) FROM dim_time
UNION ALL SELECT 'dim_product', count(*) FROM dim_product
UNION ALL SELECT 'dim_payment', count(*) FROM dim_payment
UNION ALL SELECT 'dim_delivery', count(*) FROM dim_delivery
UNION ALL SELECT 'fact_sales', count(*) FROM fact_sales
UNION ALL SELECT 'fact_daily_target_bep', count(*) FROM fact_daily_target_bep
UNION ALL SELECT 'vw_transaction', count(*) FROM vw_transaction;

-- Seluruh hitungan orphan pada enam relasi harus nol.
SELECT count(*) FILTER (WHERE d.date_id IS NULL) AS tanggal_yatim,
       count(*) FILTER (WHERE h.time_id IS NULL) AS jam_yatim,
       count(*) FILTER (WHERE p.product_id IS NULL) AS produk_yatim,
       count(*) FILTER (WHERE m.payment_id IS NULL) AS pembayaran_yatim,
       count(*) FILTER (WHERE v.delivery_id IS NULL) AS pengantaran_yatim,
       (SELECT count(*) FROM fact_daily_target_bep b LEFT JOIN dim_date d USING (date_id)
        WHERE d.date_id IS NULL) AS target_yatim
FROM fact_sales s LEFT JOIN dim_date d USING (date_id)
LEFT JOIN dim_time h USING (time_id) LEFT JOIN dim_product p USING (product_id)
LEFT JOIN dim_payment m USING (payment_id) LEFT JOIN dim_delivery v USING (delivery_id);

-- Kedua pemeriksaan harus menghasilkan nol baris.
SELECT id_transaksi FROM vw_transaction GROUP BY id_transaksi HAVING count(*) <> 1;
WITH detail AS (
    SELECT id_transaksi, sum(line_total) AS bruto FROM fact_sales GROUP BY id_transaksi
)
SELECT id_transaksi, t.subtotal, d.bruto, t.discount, t.total
FROM detail d FULL JOIN vw_transaction t USING (id_transaksi)
WHERE t.subtotal IS DISTINCT FROM d.bruto OR t.total IS DISTINCT FROM t.subtotal - t.discount;

-- MartRegression membandingkan setiap header dan setiap kemunculan detail dengan CSV.
SELECT count(*) AS transaksi, sum(total) AS neto, round(avg(total), 2) AS atv, sum(discount) AS diskon,
       (SELECT sum(jumlah) FROM fact_sales JOIN dim_product USING (product_id)
        WHERE tipe = 'PRODUCT') AS unit_produk
FROM vw_transaction;

SELECT jenis_hari, target_penjualan_harian, bep_harian, count(*) AS hari
FROM fact_daily_target_bep JOIN dim_date USING (date_id) GROUP BY 1,2,3 ORDER BY 1;
WITH daily_sales AS (
    SELECT date_id, sum(total) AS neto FROM vw_transaction GROUP BY date_id
), daily_eval AS (
    SELECT coalesce(neto,0) AS realisasi, target_penjualan_harian AS target, bep_harian AS bep
    FROM fact_daily_target_bep LEFT JOIN daily_sales USING (date_id)
)
SELECT count(*) AS jumlah_hari, sum(realisasi) AS total_realisasi, sum(target) AS total_target,
       sum(bep) AS total_bep, round(100 * sum(realisasi) / nullif(sum(target),0),2) AS persen_target,
       round(100 * sum(realisasi) / nullif(sum(bep),0),2) AS persen_bep,
       sum(realisasi-target) AS target_gap, sum(realisasi-bep) AS bep_gap,
       count(*) FILTER (WHERE realisasi >= target) AS hari_capai_target,
       count(*) FILTER (WHERE realisasi >= bep) AS hari_capai_bep
FROM daily_eval;

WITH hari AS (
    SELECT tanggal, coalesce(sum(total),0) AS neto, count(t.id_transaksi) AS transaksi
    FROM dim_date LEFT JOIN vw_transaction t USING (date_id) GROUP BY tanggal
)
SELECT unit, date_trunc(unit,tanggal)::date AS periode, sum(neto) AS neto, sum(transaksi) AS transaksi
FROM hari CROSS JOIN (VALUES ('day'),('week'),('month')) g(unit)
GROUP BY 1,2 ORDER BY 1,2;
SELECT jam, count(*) AS transaksi FROM vw_transaction JOIN dim_time USING (time_id)
GROUP BY jam ORDER BY transaksi DESC, jam;

WITH produk AS (
    SELECT kode_produk, nama_produk, coalesce(sum(jumlah),0) AS unit, coalesce(sum(line_total),0) AS bruto
    FROM dim_product LEFT JOIN fact_sales USING (product_id) WHERE tipe = 'PRODUCT' GROUP BY 1,2
)
SELECT *, row_number() OVER (ORDER BY unit DESC,kode_produk) AS peringkat_unit,
       row_number() OVER (ORDER BY bruto DESC,kode_produk) AS peringkat_bruto,
       row_number() OVER (ORDER BY unit,kode_produk) AS peringkat_unit_terendah
FROM produk ORDER BY peringkat_unit;
SELECT kategori, sum(line_total) AS bruto,
       round(100 * sum(line_total) / nullif(sum(sum(line_total)) OVER (),0),2) AS persen
FROM fact_sales JOIN dim_product USING (product_id) GROUP BY kategori ORDER BY bruto DESC;
SELECT metode_pembayaran, count(*) AS transaksi, sum(total) AS neto
FROM vw_transaction JOIN dim_payment USING (payment_id) GROUP BY metode_pembayaran;
SELECT tipe_pengantaran, count(*) AS transaksi, sum(total) AS neto
FROM vw_transaction JOIN dim_delivery USING (delivery_id) GROUP BY tipe_pengantaran;

-- KPI memakai seluruh invoice CASH/TA; filter V60 membatasi analisis produk dan kandidat audit.
WITH tx AS (
    SELECT t.* FROM vw_transaction t JOIN dim_date USING (date_id)
    JOIN dim_payment USING (payment_id) JOIN dim_delivery USING (delivery_id)
    WHERE tanggal BETWEEN '2026-01-02' AND '2026-01-31'
      AND metode_pembayaran = 'CASH' AND tipe_pengantaran = 'TA'
), detail AS (
    SELECT s.*, p.tipe, p.kode_produk, p.kategori FROM fact_sales s
    JOIN tx USING (id_transaksi) JOIN dim_product p ON p.product_id = s.product_id
)
SELECT (SELECT count(*) FROM tx) AS transaksi, (SELECT sum(total) FROM tx) AS neto,
       (SELECT round(avg(total)) FROM tx) AS atv, sum(jumlah) FILTER (WHERE tipe = 'PRODUCT') AS unit_produk,
       sum(line_total) FILTER (WHERE kategori = 'MANUAL BREW' AND kode_produk = 'MB-001') AS bruto_v60,
       count(DISTINCT id_transaksi) FILTER (WHERE kategori = 'MANUAL BREW' AND kode_produk = 'MB-001') AS kandidat
FROM detail;

-- Audit invoice pilihan pada salinan kerja.
SELECT
    t.id_transaksi,
    t.no_invoice,
    COUNT(s.sales_id) AS jumlah_baris_detail,
    t.subtotal AS subtotal_invoice,
    SUM(s.line_total) AS subtotal_detail,
    SUM(s.line_total) - t.subtotal AS selisih,
    CASE
        WHEN SUM(s.line_total) = t.subtotal THEN 'Balance'
        ELSE 'Tidak Balance'
    END AS status
FROM public.vw_transaction t
LEFT JOIN public.fact_sales s
    ON s.id_transaksi = t.id_transaksi
WHERE t.id_transaksi = 'TRI-CUTGS5BLPGRG'
GROUP BY t.id_transaksi, t.no_invoice, t.subtotal;

COMMIT;
