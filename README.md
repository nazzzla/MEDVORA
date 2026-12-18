# MEDVORA — Intelligent Hospital Inventory Management System

> **Better Stock, Better Care.** · *Kelola persediaan, optimalkan pelayanan.*

MEDVORA adalah aplikasi web **Manajemen Persediaan Rumah Sakit** yang **berdiri sendiri (standalone)**, dibuat sebagai proyek Teknologi Kedokteran ITS. Aplikasi ini lengkap dengan autentikasi, database, antarmuka, dan REST API sendiri; tidak bergantung pada SIMRS atau aplikasi lain.

> **Status & batasan (jujur):** ini adalah proyek tugas kuliah / prototipe akademik. Bukan sistem produksi, tidak tersertifikasi medis, dan tidak diklaim memenuhi regulasi rumah sakit mana pun. Seluruh data adalah **data demo fiktif** — tidak ada data pasien. Logo dan merek MEDVORA dibuat sendiri (bukan SmartCare).

## Fitur

| Area | Isi |
|---|---|
| Dashboard | Bento grid, KPI dari database (nilai persediaan, stok kritis, kedaluwarsa, PO aktif, permintaan pending), 7 grafik Chart.js, daftar prioritas |
| Master | Barang (barcode, tabel/kartu, drawer detail), Kategori, Lokasi/Gudang/Unit, Supplier |
| Stok | Monitoring per barang/batch/lokasi, status Habis/Kritis/Menipis/Overstock/Karantina/Kedaluwarsa/Aman, Kartu Stok (ledger tak dapat diubah) |
| Transaksi | Barang Masuk (dari PO/non-PO), Barang Keluar (FEFO/FIFO otomatis), pembatalan dengan jurnal pembalik |
| Permintaan & Distribusi | Draft → Diajukan → Disetujui → Diproses → Dikirim → Diterima → Selesai; stok "dalam perjalanan" tidak terhitung ganda |
| Pengadaan | Purchase Request, Purchase Order (kanban/tabel/cetak), penerimaan parsial, supplier |
| Kontrol | Stock Opname (persetujuan sebelum penyesuaian), Retur, Kedaluwarsa (kalender, karantina, pemusnahan) |
| MEDVORA Insights | Rekomendasi **berbasis aturan** (bukan AI/ML): ADC, Days of Stock Remaining, Reorder Point, rekomendasi qty — rumus transparan di tiap kartu |
| Laporan | 12 laporan, ekspor Excel/PDF/CSV, cetak |
| Sistem | Login, 6 peran RBAC (server + UI), notifikasi dari kondisi database, pencarian global & Ctrl+K, audit log, tema terang/gelap/sistem, halaman **API & Sistem** (status modul, uji koneksi database, penguji endpoint REST API) |

## Teknologi
Python 3.11+ · Flask (app factory + Blueprint) · Flask-SQLAlchemy · Flask-Login · Flask-WTF (CSRF) · Flask-Migrate · SQLite · Jinja2 · CSS kustom · Chart.js · Lucide · Pandas · OpenPyXL · ReportLab · Pytest.
Chart.js, Lucide, dan font (Plus Jakarta Sans, Inter) di-*vendor* di `inventory/static/vendor` & `fonts` sehingga berjalan tanpa internet.

## Instalasi cepat
```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # lalu ubah SECRET_KEY
flask --app app init-db            # membuat tabel
flask --app app seed               # data demo (~1 menit)
python app.py                      # http://127.0.0.1:5000
```
Pemilihan environment: `FLASK_ENV` ∈ {`development`, `production`, `testing`}; development hanya dipakai bila `FLASK_ENV` **tidak diset sama sekali**. Aturan yang sama (`config.resolve_config`) dipakai `app.py`, Flask CLI, `python seed.py`, dan `create_app()`.
Keamanan seed: `flask seed`, `flask seed --force`, `reset-demo`, tombol reset di halaman Pengaturan, dan `python seed.py` **ditolak di lingkungan produksi** (`FLASK_ENV=production`, juga bila hanya diset lewat `.env`; nilai `FLASK_ENV` tak dikenal seperti `prod`/`staging` **menghentikan aplikasi dengan pesan jelas**, tidak diam-diam menjadi development), dan `--force` (yang menghapus semua tabel) hanya diizinkan bila `MEDVORA_DEMO_MODE=1`. Penjaga ada di `seed.run_seed()`.
Perintah lain: `flask --app app reset-demo` (hapus & isi ulang data demo), `pytest` (jalankan tes).

## Akun demo (hanya untuk demo lokal)
Seed membuat **10 akun** (6 peran + 4 akun unit tambahan). Semua memakai kata sandi demo **`Medvora#2026`**, yang ditampilkan di halaman login selama `MEDVORA_DEMO_MODE=1` (matikan di luar demo).

| Username | Peran | Catatan |
|---|---|---|
| admin | Administrator | akses penuh |
| gudang | Petugas Gudang | |
| pengadaan | Petugas Pengadaan | |
| unit | Perwakilan Unit | unit ICU |
| kepala | Kepala Inventory | persetujuan, pemusnahan |
| manajemen | Manajemen | hanya lihat |
| unit_icu, unit_ibs, unit_lab, unit_rnp | Perwakilan Unit | tambahan, masing-masing unitnya sendiri (peran sama dengan `unit`) |

Halaman login menampilkan tombol untuk 6 akun utama.

## Variabel lingkungan
`SECRET_KEY` (wajib di luar development), `DATABASE_URL`, `HOSPITAL_NAME`, `MEDVORA_DEMO_MODE`, `MEDVORA_API_KEY` (opsional, untuk klien API eksternal lewat header `X-API-Key`; kosong = akses API-key ditolak). **Jangan commit `.env`** (sudah di `.gitignore`).

## Struktur proyek
```
app.py  config.py  seed.py  requirements.txt
inventory/
  __init__.py        create_app() (pabrik aplikasi) & init_medvora(app)
  models/            core.py (master), transactions.py (transaksi, ledger, audit)
  services/          stock (FEFO/FIFO, ledger), workflow, summary, insights, notifications, reports, exporter, audit, numbering
  routes/            blueprint /inventory (auth, dashboard, masters, stok, transaksi, pengadaan, opname, laporan, sistem)
  api/               REST API /api/inventory
  templates/ static/ forms/
tests/               121 tes pytest
docs/                arsitektur, database, API, GitHub, manual pengguna, naskah demo
```
Aturan desain: service tidak melakukan commit (route/seed/test yang commit); semua perubahan stok lewat service `stock` sehingga ledger konsisten.

## Aturan integritas stok
- Tidak ada stok negatif (CHECK constraint DB + validasi service).
- Persetujuan permintaan **tidak** mengurangi stok; stok berkurang saat dikirim, bertambah di tujuan saat diterima (tidak ada duplikasi).
- PO tidak menambah stok; hanya penerimaan barang yang menambah.
- Batch kedaluwarsa / karantina / kondisi rusak tidak tersedia untuk distribusi klinis.
- Konfirmasi ganda ditolak; pembatalan memakai jurnal pembalik (ledger tidak diedit).

## REST API
Ringkas: `GET /api/inventory/{health,summary,items,items/<id>,categories,warehouses,stock,alerts,requests}` dan `POST /api/inventory/requests`. REST API untuk fungsi MEDVORA sendiri dan skrip/klien tambahan di masa depan. Autentikasi: sesi login, atau header `X-API-Key`. Detail di [docs/api.md](docs/api.md).

## Pengujian
```bash
pytest -q
```
Hasil terakhir yang dijalankan di lingkungan pengembangan: **121 passed** (lihat [docs/verification_report.md](docs/verification_report.md)). Cakupan: autentikasi & RBAC, CRUD master, penerimaan/pengeluaran, FEFO/FIFO, stok negatif, batch kedaluwarsa, konfirmasi ganda, pembatalan, alur permintaan→distribusi, transfer, PO parsial, opname, retur, karantina/pemusnahan, Insights, notifikasi, ekspor Excel/PDF/CSV, REST API, audit log.
**Belum diuji:** beban/performa, concurrency multi-pengguna, pengujian otomatis tampilan di banyak browser/perangkat (pemeriksaan visual dilakukan manual dengan Chromium).

## GitHub
GitHub dipakai hanya untuk version control, cadangan, dan kolaborasi pengembangan (lihat [docs/github.md](docs/github.md)). Pastikan `.env`, `instance/`, dan `*.db` tidak ikut (sudah di `.gitignore`).

## Pemecahan masalah
- *`no such table`* → jalankan `flask --app app init-db`.
- *Port terpakai* → `PORT=5055 python app.py`.
- *Login gagal* → pastikan sudah `seed`; kata sandi demo `Medvora#2026`.
- *Ikon/grafik tidak muncul* → pastikan folder `inventory/static/vendor` utuh.
- *Data demo berantakan* → `flask --app app reset-demo`.

## Keterbatasan yang diketahui
- Database default SQLite (satu penulis); belum diuji dengan PostgreSQL/MySQL.
- Aplikasi ini standalone: tidak ada integrasi ke SIMRS atau sistem eksternal (mis. BPJS, e-katalog, mesin barcode).
- Insights memakai aturan statistik sederhana dan data terbatas ditandai; bukan prediksi AI.
- Keamanan: belum ada pembatasan percobaan login (lockout), MFA, CSP/HSTS; lihat [docs/verification_report.md](docs/verification_report.md) untuk hasil verifikasi dan daftar lengkap.
- Tidak ada integrasi barcode scanner perangkat keras (pencarian kode manual).
- Kepatuhan regulasi (mis. e-katalog, CPOB/CDOB, audit farmasi) tidak diklaim.
