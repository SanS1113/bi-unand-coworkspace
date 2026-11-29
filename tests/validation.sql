-- Jalankan di db_unand_workspace. Semua hasil memakai snapshot yang sama.
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;

-- Angka referensi merupakan pembanding untuk CSV Januari–Oktober 2026.
SELECT tabel, aktual, referensi, aktual - referensi AS selisih
FROM (VALUES
    ('dim_date', (SELECT count(*) FROM public.dim_date), 304),
    ('dim_time', (SELECT count(*) FROM public.dim_time), 12),
    ('dim_product', (SELECT count(*) FROM public.dim_product), 53),
    ('dim_payment', (SELECT count(*) FROM public.dim_payment), 2),
    ('dim_delivery', (SELECT count(*) FROM public.dim_delivery), 2),
    ('fact_transaction', (SELECT count(*) FROM public.fact_transaction), 13392),
    ('fact_sales_detail', (SELECT count(*) FROM public.fact_sales_detail), 31438),
    ('fact_daily_target_bep', (SELECT count(*) FROM public.fact_daily_target_bep), 304)
) AS counts(tabel, aktual, referensi);

-- KPI tanpa filter. Agregat header dan detail dihitung secara independen.
SELECT coalesce(sum(total), 0) AS net_sales,
       count(*) AS total_transactions,
       coalesce(round(sum(total) / nullif(count(*), 0)), 0) AS atv_rupiah,
       (SELECT coalesce(sum(s.jumlah), 0)
        FROM public.fact_sales_detail s
        JOIN public.dim_product p USING (product_id)
        WHERE p.tipe = 'PRODUCT') AS total_products_sold
FROM public.fact_transaction;

-- Hasil kosong berarti setiap business key transaksi terisi dan unik.
SELECT id_transaksi, count(*) AS jumlah_header
FROM public.fact_transaction
GROUP BY id_transaksi
HAVING id_transaksi IS NULL OR count(*) > 1;

-- Setiap hitungan pelanggaran harus nol. LEFT JOIN juga menangkap FK kosong.
SELECT 'fact_transaction' AS tabel, count(*) AS baris_tanpa_referensi
FROM public.fact_transaction t
LEFT JOIN public.dim_date d USING (date_id)
LEFT JOIN public.dim_time h USING (time_id)
LEFT JOIN public.dim_payment p USING (payment_id)
LEFT JOIN public.dim_delivery v USING (delivery_id)
WHERE d.date_id IS NULL OR h.time_id IS NULL OR p.payment_id IS NULL OR v.delivery_id IS NULL
UNION ALL
SELECT 'fact_sales_detail', count(*)
FROM public.fact_sales_detail s
LEFT JOIN public.dim_date d USING (date_id)
LEFT JOIN public.dim_time h USING (time_id)
LEFT JOIN public.dim_product p USING (product_id)
LEFT JOIN public.fact_transaction t USING (id_transaksi, no_invoice, date_id, time_id)
WHERE d.date_id IS NULL OR h.time_id IS NULL OR p.product_id IS NULL OR t.fact_transaction_id IS NULL
UNION ALL
SELECT 'fact_daily_target_bep', count(*)
FROM public.fact_daily_target_bep b
LEFT JOIN public.dim_date d USING (date_id)
WHERE d.date_id IS NULL;

-- Hasil kosong berarti setiap tanggal kalender memiliki tepat satu acuan.
SELECT d.tanggal, count(b.date_id) AS jumlah_acuan
FROM public.dim_date d
LEFT JOIN public.fact_daily_target_bep b USING (date_id)
GROUP BY d.tanggal
HAVING count(b.date_id) <> 1;

-- Grain evaluasi adalah satu tanggal bertarget. Hari tanpa transaksi memiliki realisasi nol.
WITH sales AS (
    SELECT date_id, sum(total) AS realisasi
    FROM public.fact_transaction
    GROUP BY date_id
), daily AS (
    SELECT b.date_id, b.target_penjualan_harian AS target, b.bep_harian AS bep,
           coalesce(s.realisasi, 0) AS realisasi, s.date_id IS NULL AS tanpa_transaksi
    FROM public.fact_daily_target_bep b
    LEFT JOIN sales s USING (date_id)
)
SELECT count(*) AS tanggal_simulasi, count(*) FILTER (WHERE tanpa_transaksi) AS tanggal_tanpa_transaksi,
       coalesce(sum(realisasi), 0) AS realisasi, coalesce(sum(target), 0) AS target,
       coalesce(sum(bep), 0) AS bep,
       round(100 * sum(realisasi) / nullif(sum(target), 0), 2) AS persen_target,
       round(100 * sum(realisasi) / nullif(sum(bep), 0), 2) AS persen_bep,
       count(*) FILTER (WHERE realisasi >= target) AS hari_capai_target,
       count(*) FILTER (WHERE realisasi >= bep) AS hari_capai_bep,
       coalesce(sum(realisasi - target), 0) AS selisih_target,
       coalesce(sum(realisasi - bep), 0) AS selisih_bep
FROM daily;

-- P1. Kueri berikut memakai periode penuh kecuali contoh kombinasi filter.
-- Tren harian, mingguan (Senin–Minggu) dan bulanan. Ubah batas untuk menguji periode parsial.
WITH batas AS (
    SELECT min(tanggal) AS awal, max(tanggal) AS akhir FROM public.dim_date
), harian AS (
    SELECT d.tanggal, coalesce(sum(t.total), 0) AS neto, count(t.id_transaksi) AS transaksi
    FROM public.dim_date d CROSS JOIN batas b
    LEFT JOIN public.fact_transaction t ON t.date_id = d.date_id
    WHERE d.tanggal BETWEEN b.awal AND b.akhir
    GROUP BY d.tanggal
)
SELECT g.grain, min(tanggal) AS mulai, max(tanggal) AS selesai, sum(neto) AS neto, sum(transaksi) AS transaksi
FROM harian CROSS JOIN (VALUES ('day'), ('week'), ('month')) g(grain)
GROUP BY g.grain, date_trunc(g.grain, tanggal)
ORDER BY g.grain, mulai;

-- Semua jam dengan transaksi. Peringkat satu dapat dimiliki lebih dari satu jam.
SELECT h.jam, h.periode_waktu, count(*) AS transaksi, dense_rank() OVER (ORDER BY count(*) DESC) AS peringkat
FROM public.fact_transaction t JOIN public.dim_time h USING (time_id)
GROUP BY h.jam, h.periode_waktu ORDER BY h.jam;

-- Senin=1 sampai Minggu=7. Pembagi rata-rata hanya tanggal yang memiliki transaksi.
WITH weekday_sales AS (
    SELECT extract(isodow FROM d.tanggal) AS hari, sum(t.total) AS neto,
           count(*) AS transaksi, count(DISTINCT d.tanggal) AS tanggal_tercatat
    FROM public.fact_transaction t JOIN public.dim_date d USING (date_id)
    GROUP BY 1
)
SELECT hari, coalesce(neto, 0) AS neto, coalesce(transaksi, 0) AS transaksi,
       coalesce(tanggal_tercatat, 0) AS tanggal_tercatat, neto / nullif(tanggal_tercatat, 0) AS rata_rata
FROM generate_series(1, 7) AS days(hari) LEFT JOIN weekday_sales USING (hari)
ORDER BY hari;

-- Top 10 PRODUCT untuk dua ukuran. Kode produk memecahkan seri secara deterministik.
WITH produk AS (
    SELECT p.product_id, p.kode_produk, p.nama_produk, sum(s.jumlah) AS jumlah, sum(s.line_total) AS bruto
    FROM public.fact_sales_detail s JOIN public.dim_product p USING (product_id)
    WHERE p.tipe = 'PRODUCT' GROUP BY p.product_id, p.kode_produk, p.nama_produk
), ranked AS (
    SELECT *, row_number() OVER (ORDER BY jumlah DESC, kode_produk) AS rank_jumlah,
              row_number() OVER (ORDER BY bruto DESC, kode_produk) AS rank_bruto
    FROM produk
)
SELECT ukuran, posisi, kode_produk, nama_produk, jumlah, bruto FROM ranked
CROSS JOIN LATERAL (VALUES ('Kuantitas', rank_jumlah), ('Bruto', rank_bruto)) r(ukuran, posisi)
WHERE posisi <= 10 ORDER BY ukuran, posisi;

-- Kontribusi bruto semua detail, termasuk EXTRA. Discount hanya ada pada header.
SELECT p.kategori, sum(s.line_total) AS bruto,
       100 * sum(s.line_total) / nullif(sum(sum(s.line_total)) OVER (), 0) AS persen_bruto
FROM public.fact_sales_detail s JOIN public.dim_product p USING (product_id)
GROUP BY p.kategori ORDER BY bruto DESC, p.kategori;

-- Produk terendah. Ubah rentang dan array untuk mencocokkan slicer dashboard.
-- NULL berarti semua opsi, array kosong berarti tidak ada pilihan.
WITH params AS (
    SELECT DATE '2026-01-01' AS awal, DATE '2026-10-31' AS akhir,
           NULL::text[] AS pembayaran, NULL::text[] AS pengantaran,
           NULL::text[] AS kategori, NULL::text[] AS kode
), terjual AS (
    SELECT s.product_id, sum(s.jumlah) AS jumlah
    FROM public.fact_transaction t JOIN public.dim_date d USING (date_id)
    JOIN public.dim_payment m USING (payment_id) JOIN public.dim_delivery v USING (delivery_id)
    JOIN public.fact_sales_detail s ON s.id_transaksi = t.id_transaksi CROSS JOIN params f
    WHERE d.tanggal BETWEEN f.awal AND f.akhir
      AND (f.pembayaran IS NULL OR m.metode_pembayaran = ANY(f.pembayaran))
      AND (f.pengantaran IS NULL OR v.tipe_pengantaran = ANY(f.pengantaran))
    GROUP BY s.product_id
)
SELECT p.kode_produk, p.nama_produk, coalesce(t.jumlah, 0) AS kuantitas
FROM public.dim_product p CROSS JOIN params f LEFT JOIN terjual t ON t.product_id = p.product_id
WHERE p.tipe = 'PRODUCT' AND (f.kategori IS NULL OR p.kategori = ANY(f.kategori))
  AND (f.kode IS NULL OR p.kode_produk = ANY(f.kode))
ORDER BY kuantitas, p.kode_produk LIMIT 10;

-- Distribusi pada grain transaksi untuk masing-masing dimensi.
WITH distribusi AS (
    SELECT k.dimensi, k.kode, count(*) AS transaksi, sum(t.total) AS neto
    FROM public.fact_transaction t JOIN public.dim_payment m USING (payment_id)
    JOIN public.dim_delivery v USING (delivery_id)
    CROSS JOIN LATERAL (VALUES ('Pembayaran', m.metode_pembayaran),
                               ('Pengantaran', v.tipe_pengantaran)) k(dimensi, kode)
    GROUP BY k.dimensi, k.kode
)
SELECT dimensi, kode, transaksi, 100.0 * transaksi / nullif(sum(transaksi) OVER w, 0) AS persen_transaksi,
       neto, 100 * neto / nullif(sum(neto) OVER w, 0) AS persen_neto
FROM distribusi WINDOW w AS (PARTITION BY dimensi) ORDER BY dimensi, kode;

-- Target/BEP per periode. Ubah batas tanggal untuk menguji minggu atau bulan parsial.
WITH batas AS (
    SELECT min(tanggal) AS awal, max(tanggal) AS akhir FROM public.dim_date
), sales AS (
    SELECT date_id, sum(total) AS neto FROM public.fact_transaction GROUP BY date_id
), daily AS (
    SELECT d.tanggal, coalesce(s.neto, 0) AS neto, b.target_penjualan_harian AS target, b.bep_harian AS bep
    FROM public.fact_daily_target_bep b JOIN public.dim_date d USING (date_id)
    LEFT JOIN sales s USING (date_id) CROSS JOIN batas
    WHERE d.tanggal BETWEEN awal AND akhir
), periode AS (
    SELECT g.grain, min(tanggal) AS mulai, max(tanggal) AS selesai,
           sum(neto) AS realisasi, sum(target) AS target, sum(bep) AS bep,
           count(*) FILTER (WHERE neto >= target) AS hari_capai_target,
           count(*) FILTER (WHERE neto >= bep) AS hari_capai_bep
    FROM daily CROSS JOIN (VALUES ('day'), ('week'), ('month')) g(grain)
    GROUP BY g.grain, date_trunc(g.grain, tanggal)
)
SELECT *, 100 * realisasi / nullif(target, 0) AS persen_target, 100 * realisasi / nullif(bep, 0) AS persen_bep,
       realisasi - target AS gap_target, realisasi - bep AS gap_bep,
       CASE WHEN realisasi >= target THEN 'Tercapai' ELSE 'Belum tercapai' END AS status_target,
       CASE WHEN realisasi >= bep THEN 'Tercapai' ELSE 'Belum tercapai' END AS status_bep
FROM periode ORDER BY grain, mulai;

-- Audit seluruh invoice. Hasil kosong berarti seluruh header memiliki detail yang balance.
WITH detail AS (
    SELECT id_transaksi, count(*) AS baris, sum(line_total) AS subtotal_detail
    FROM public.fact_sales_detail GROUP BY id_transaksi
)
SELECT coalesce(t.id_transaksi, s.id_transaksi) AS id_transaksi, t.no_invoice, s.baris, s.subtotal_detail,
       t.subtotal, s.subtotal_detail - t.subtotal AS selisih
FROM public.fact_transaction t FULL JOIN detail s USING (id_transaksi)
WHERE t.id_transaksi IS NULL OR s.baris IS NULL OR s.subtotal_detail IS DISTINCT FROM t.subtotal;

-- Contoh uji kombinasi lima filter. Cocokkan keempat KPI, bruto produk, cakupan audit,
-- dan realisasi/target/BEP dengan dashboard untuk pilihan yang sama.
WITH params AS (
    SELECT DATE '2026-01-02' AS awal, DATE '2026-01-31' AS akhir, 'CASH' AS pembayaran,
           'TA' AS pengantaran, 'MANUAL BREW' AS kategori, 'MB-001' AS kode
), tx_business AS (
    SELECT t.* FROM public.fact_transaction t JOIN public.dim_date d USING (date_id) CROSS JOIN params f
    WHERE d.tanggal BETWEEN f.awal AND f.akhir
), tx_f AS (
    SELECT t.* FROM tx_business t JOIN public.dim_payment m USING (payment_id)
    JOIN public.dim_delivery v USING (delivery_id) CROSS JOIN params f
    WHERE m.metode_pembayaran = f.pembayaran AND v.tipe_pengantaran = f.pengantaran
), detail_base AS (
    SELECT s.*, p.tipe, p.kategori, p.kode_produk FROM public.fact_sales_detail s
    JOIN tx_f USING (id_transaksi) JOIN public.dim_product p USING (product_id)
), det_f AS (
    SELECT s.* FROM detail_base s CROSS JOIN params f WHERE s.kategori = f.kategori AND s.kode_produk = f.kode
), daily AS (
    SELECT b.date_id, b.target_penjualan_harian, b.bep_harian, coalesce(s.neto, 0) AS realisasi
    FROM public.fact_daily_target_bep b JOIN public.dim_date d USING (date_id)
    LEFT JOIN (SELECT date_id, sum(total) AS neto FROM tx_business GROUP BY date_id) s USING (date_id)
    CROSS JOIN params f WHERE d.tanggal BETWEEN f.awal AND f.akhir
)
SELECT coalesce(sum(total), 0) AS net_sales, count(*) AS transaksi,
       coalesce(sum(total) / nullif(count(*), 0), 0) AS atv,
       (SELECT coalesce(sum(jumlah), 0) FROM detail_base WHERE tipe = 'PRODUCT') AS produk_terjual,
       (SELECT coalesce(sum(line_total), 0) FROM det_f) AS bruto_produk_terpilih,
       (SELECT count(DISTINCT id_transaksi) FROM det_f) AS kandidat_invoice,
       (SELECT count(*) FROM detail_base WHERE id_transaksi IN (SELECT id_transaksi FROM det_f)) AS baris_invoice_lengkap,
       (SELECT coalesce(sum(realisasi), 0) FROM daily) AS realisasi_bisnis,
       (SELECT coalesce(sum(target_penjualan_harian), 0) FROM daily) AS target,
       (SELECT coalesce(sum(bep_harian), 0) FROM daily) AS bep
FROM tx_f;

COMMIT;
