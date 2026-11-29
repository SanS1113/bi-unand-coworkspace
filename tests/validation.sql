WITH daily_sales AS (
    SELECT
        date_id,
        SUM(total) AS realisasi
    FROM fact_transaction
    GROUP BY date_id
),
daily_eval AS (
    SELECT
        b.date_id,
        COALESCE(s.realisasi, 0) AS realisasi,
        b.target_penjualan_harian AS target,
        b.bep_harian AS bep
    FROM fact_daily_target_bep b
    LEFT JOIN daily_sales s
        ON b.date_id = s.date_id
)
SELECT
    COUNT(*) AS jumlah_hari,
    SUM(realisasi) AS total_realisasi,
    SUM(target) AS total_target,
    SUM(bep) AS total_bep,

    ROUND(
        SUM(realisasi) * 100.0 /
        NULLIF(SUM(target), 0), 2
    ) AS persen_target,

    ROUND(
        SUM(realisasi) * 100.0 /
        NULLIF(SUM(bep), 0), 2
    ) AS persen_bep,

    SUM(realisasi) - SUM(target) AS target_gap,
    SUM(realisasi) - SUM(bep) AS bep_gap,

    COUNT(*) FILTER (
        WHERE realisasi >= target
    ) AS hari_capai_target,

    COUNT(*) FILTER (
        WHERE realisasi >= bep
    ) AS hari_capai_bep

FROM daily_eval;