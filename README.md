# UNAND Co-Workspace · Milestone 4

Dashboard Streamlit menganalisis penjualan POS sintetis Januari–Oktober 2026.
Data Mart mengikuti Tabel 4.8 dan ERD Milestone 3 revisi. Lima dimensi mendukung
dua fakta dengan tingkat detail yang berbeda.

| Objek | Satu baris mewakili | Penggunaan |
|---|---|---|
| `fact_sales` | Satu detail POS, termasuk setiap kemunculan detail identik | Kuantitas dan penjualan bruto produk atau kategori |
| `vw_transaction` | Satu header per `id_transaksi` | Penjualan neto, diskon, jumlah transaksi, ATV, dan audit invoice |
| `fact_daily_target_bep` | Satu tanggal kalender simulasi | Perbandingan realisasi neto dengan target dan BEP harian |

## Menjalankan dashboard

Pada PostgreSQL 17, buat database kosong bernama `db_unand_workspace_rev` untuk instalasi baru.
Dari root proyek, pulihkan dump berisi skema dan data dengan `psql` di PATH.
Pada komputer yang sudah memiliki mart revisi terisi, langsung gunakan konfigurasi berikutnya.

```powershell
psql -X -U postgres -d db_unand_workspace_rev -v ON_ERROR_STOP=1 --single-transaction -f database/db_unand_workspace.sql
```

Siapkan virtual environment sesuai `requirements.txt`. Untuk instalasi pertama,
salin `.env.example` ke `.env` dan isi kredensial PostgreSQL lokal. Pastikan
`DB_DM=db_unand_workspace_rev`. Jalankan dari root proyek dan mulai ulang proses
Streamlit setelah mengganti database agar koneksi dan cache memakai konfigurasi terbaru.

```powershell
.\.venv\Scripts\python.exe -m streamlit run dashboard/app.py
```

## Membangun mart dari sumber

Untuk membangun ulang dari awal, siapkan dua database kosong. Pulihkan sumber ke
`db_source_pos`, lalu terapkan skema ke `db_unand_workspace_rev`.

```powershell
psql -X -U postgres -d db_source_pos -v ON_ERROR_STOP=1 --single-transaction -f database/db_source_pos.sql
psql -X -U postgres -d db_unand_workspace_rev -v ON_ERROR_STOP=1 -f database/schema_revisi.sql
```

Buka `etl/etl_unand_workspace.ipynb` dengan kernel proyek dan jalankan semua sel.
Nilai awal `RUN_FULL_REFRESH = False` menjalankan ekstraksi, transformasi, dan
validasi pra-load. Untuk mengganti isi tujuh tabel di mart revisi, setel ke `True`
dan jalankan ulang semua sel. ETL membandingkan isi tabel dan view dengan hasil
transformasi sebelum commit. Kegagalan membatalkan transaksi pemuatan.

## Memeriksa hasil

```powershell
psql -X -U postgres -d db_unand_workspace_rev -v ON_ERROR_STOP=1 -f tests/validation.sql
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_dashboard.py -v
```

Pada dataset proyek, hasil dua kali Full Refresh adalah 31.438 detail, 13.392
transaksi, neto Rp491.353.200, 31.040 unit PRODUCT, dan ATV Rp36.690,05.
Sebanyak 136 dari 304 tanggal mencapai target dan 196 mencapai BEP simulasi.
Pengujian membandingkan header dan seluruh detail dengan CSV, memeriksa empat tab
dashboard, cakupan filter, periode parsial, hasil kosong, serta audit dan ekspor invoice.
