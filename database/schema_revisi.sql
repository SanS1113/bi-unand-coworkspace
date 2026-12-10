-- Jalankan pada database revisi yang kosong.
BEGIN;
DO $$
BEGIN
    IF current_database() <> 'db_unand_workspace_rev' THEN
        RAISE EXCEPTION 'Skema ini memerlukan db_unand_workspace_rev';
    END IF;
END $$;

CREATE TABLE public.dim_date (
    date_id INTEGER PRIMARY KEY,
    tanggal DATE NOT NULL UNIQUE,
    hari SMALLINT NOT NULL,
    bulan SMALLINT NOT NULL,
    nama_bulan VARCHAR(15) NOT NULL,
    kuartal SMALLINT NOT NULL,
    tahun SMALLINT NOT NULL,
    weekday VARCHAR(15) NOT NULL,
    jenis_hari VARCHAR(10) NOT NULL
);
CREATE TABLE public.dim_time (
    time_id INTEGER PRIMARY KEY,
    jam SMALLINT NOT NULL UNIQUE,
    periode_waktu VARCHAR(20) NOT NULL
);
CREATE TABLE public.dim_product (
    product_id INTEGER PRIMARY KEY,
    kode_produk VARCHAR(30) NOT NULL UNIQUE,
    nama_produk VARCHAR(150) NOT NULL,
    nama_pos VARCHAR(150) NOT NULL,
    tipe VARCHAR(20) NOT NULL,
    kategori VARCHAR(100) NOT NULL
);
CREATE TABLE public.dim_payment (
    payment_id INTEGER PRIMARY KEY,
    metode_pembayaran VARCHAR(30) NOT NULL UNIQUE
);
CREATE TABLE public.dim_delivery (
    delivery_id INTEGER PRIMARY KEY,
    tipe_pengantaran VARCHAR(20) NOT NULL UNIQUE
);
CREATE TABLE public.fact_sales (
    sales_id BIGINT PRIMARY KEY,
    date_id INTEGER NOT NULL REFERENCES public.dim_date,
    time_id INTEGER NOT NULL REFERENCES public.dim_time,
    product_id INTEGER NOT NULL REFERENCES public.dim_product,
    payment_id INTEGER NOT NULL REFERENCES public.dim_payment,
    delivery_id INTEGER NOT NULL REFERENCES public.dim_delivery,
    id_transaksi VARCHAR(100) NOT NULL,
    no_invoice VARCHAR(100) NOT NULL,
    datetime TIMESTAMP NOT NULL,
    jumlah INTEGER NOT NULL,
    harga NUMERIC(18,2) NOT NULL,
    line_total NUMERIC(18,2) NOT NULL,
    subtotal_transaksi NUMERIC(18,2) NOT NULL,
    discount_transaksi NUMERIC(18,2) NOT NULL,
    total_transaksi NUMERIC(18,2) NOT NULL,
    dibayarkan NUMERIC(18,2) NOT NULL,
    kembalian NUMERIC(18,2) NOT NULL
);
CREATE INDEX idx_fact_sales_tx ON public.fact_sales (id_transaksi);
CREATE TABLE public.fact_daily_target_bep (
    date_id INTEGER PRIMARY KEY REFERENCES public.dim_date,
    target_penjualan_harian NUMERIC(18,2) NOT NULL,
    bep_harian NUMERIC(18,2) NOT NULL
);

CREATE VIEW public.vw_transaction AS
SELECT DISTINCT id_transaksi, no_invoice, date_id, time_id, payment_id, delivery_id,
       datetime, subtotal_transaksi AS subtotal, discount_transaksi AS discount,
       total_transaksi AS total, dibayarkan, kembalian
FROM public.fact_sales;
COMMIT;
