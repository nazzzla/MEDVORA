# MEDVORA

**Intelligent Hospital Inventory Management System**

MEDVORA adalah aplikasi manajemen persediaan rumah sakit yang kami kembangkan sebagai proyek akhir mata kuliah SIMRS, Teknologi Kedokteran ITS. Aplikasi ini mencakup pencatatan barang masuk dan keluar, pengadaan, distribusi ke unit pelayanan, serta pemantauan stok dan kedaluwarsa.

MEDVORA berjalan secara mandiri dengan database SQLite. Seluruh data yang digunakan untuk demo merupakan data fiktif.

## Fitur

| Modul | Kegunaan |
|---|---|
| Dashboard | Melihat ringkasan persediaan, stok kritis, barang mendekati kedaluwarsa, PO dan permintaan unit. |
| Master data | Mengelola barang, kategori, lokasi penyimpanan dan supplier. |
| Monitoring stok | Mengetahui jumlah barang berdasarkan batch dan lokasi, termasuk stok yang tersedia dan riwayat pergerakannya. |
| Barang masuk dan keluar | Mencatat penerimaan serta pengeluaran barang dengan alokasi FIFO/FEFO. |
| Permintaan dan distribusi | Mengajukan kebutuhan unit, menyetujui permintaan, mengirim dan menerima barang. |
| Pengadaan | Membuat Purchase Request (PR), Purchase Order (PO) dan mencatat penerimaan barang, termasuk penerimaan parsial. |
| Stock opname | Membandingkan stok dalam sistem dengan hasil penghitungan fisik dan menyesuaikan selisih setelah persetujuan. |
| Retur dan kedaluwarsa | Mencatat pengembalian, karantina dan pemusnahan barang. |
| MEDVORA Insights | Memperkirakan kebutuhan pemesanan berdasarkan riwayat pemakaian, sisa stok dan reorder point. |
| Laporan | Menampilkan laporan dengan filter serta ekspor Excel, PDF dan CSV. |
| Administrasi | Mengatur akun pengguna, hak akses, notifikasi dan audit log. |

Insights menggunakan perhitungan berbasis aturan, bukan model AI atau machine learning.

## Hak akses pengguna

| Peran | Tugas |
|---|---|
| Administrator | Mengelola akun, konfigurasi dan seluruh modul. |
| Petugas Gudang | Mencatat barang masuk/keluar, memproses distribusi, retur dan stock opname. |
| Petugas Pengadaan | Mengelola supplier, membuat PR/PO dan mencatat penerimaan pengadaan. |
| Petugas Unit | Mengajukan kebutuhan barang dan mengonfirmasi penerimaan di unitnya. |
| Kepala Inventory | Menyetujui permintaan, PR/PO, penyesuaian stok dan tindakan lain yang memerlukan persetujuan. |
| Manajemen | Melihat dashboard, stok, Insights dan laporan tanpa membuat transaksi. |

Hak akses diperiksa pada sisi server menggunakan RBAC (*Role-Based Access Control*). Daftar izin tiap peran dapat dilihat di [inventory/permissions.py](inventory/permissions.py).

### Contoh alur permintaan barang

```mermaid
flowchart LR
    A["Unit mengajukan"] --> B["Kepala menyetujui"]
    B --> C["Gudang memproses"]
    C --> D["Gudang mengirim"]
    D --> E["Unit menerima"]
```

Persetujuan belum mengubah stok fisik. Saat permintaan diproses, stok dicadangkan dari gudang sumber. Stok sumber berkurang setelah pengiriman, sedangkan stok unit bertambah ketika penerimaan dikonfirmasi. Karena itu, jumlah stok seluruh rumah sakit tidak selalu sama dengan stok yang bisa diambil dari satu gudang.

## Teknologi

- **Backend:** Python 3.11+, Flask, Flask-SQLAlchemy
- **Database:** SQLite
- **Frontend:** Jinja2, HTML, CSS, JavaScript, Chart.js dan Lucide
- **Autentikasi:** Flask-Login, Flask-WTF
- **Ekspor:** Pandas, OpenPyXL dan ReportLab
- **Pengujian:** pytest

## Menjalankan aplikasi

Pastikan Git dan Python 3.11 atau yang lebih baru sudah terpasang.

```bash
git clone https://github.com/nazzzla/MEDVORA.git
cd MEDVORA
```

**macOS / Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
python --version
python -m pip install -r requirements.txt
cp .env.example .env
```

**Windows (PowerShell)**

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Untuk instalasi baru, buka `.env` dan atur `FLASK_ENV=development` serta `MEDVORA_DEMO_MODE=1`. Buat `SECRET_KEY` lokal dengan perintah berikut, kemudian masukkan hasilnya ke `.env`.

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

Untuk memakai SQLite bawaan, komentari atau hapus baris `DATABASE_URL`. Database akan tersimpan di `instance/medvora.db`. Jangan menimpa `.env` yang sudah digunakan atau memasukkannya ke GitHub.

Siapkan database demo dan jalankan aplikasi:

```bash
python -m flask --app app init-db
python -m flask --app app seed
python app.py
```

Buka [http://127.0.0.1:5000](http://127.0.0.1:5000) di browser. Setelah instalasi pertama, cukup aktifkan virtual environment dan jalankan `python app.py` untuk membuka aplikasi kembali.

> Gunakan interpreter Python 3.11+ saat membuat virtual environment. Jika Python 3.11 dari Homebrew belum terbaca sebagai `python3`, gunakan `"$(brew --prefix python@3.11)/bin/python3.11" -m venv .venv` pada virtual environment baru.

### Akun demo

| Username | Peran |
|---|---|
| `admin` | Administrator |
| `gudang` | Petugas Gudang |
| `pengadaan` | Petugas Pengadaan |
| `unit`, `unit_icu`, `unit_ibs`, `unit_lab`, `unit_rnp` | Petugas Unit |
| `kepala` | Kepala Inventory |
| `manajemen` | Manajemen |

Informasi login latihan tersedia pada halaman login saat mode demo aktif. Akun ini hanya digunakan untuk demo lokal.

## Struktur proyek

```text
MEDVORA/
├── app.py
├── config.py
├── seed.py
├── requirements.txt
├── inventory/
│   ├── models/       # Model database
│   ├── services/     # Logika stok dan transaksi
│   ├── routes/       # Halaman dan aksi pengguna
│   ├── api/          # REST API
│   ├── templates/    # Tampilan halaman
│   ├── static/       # CSS, JavaScript dan aset
│   └── permissions.py
├── tests/
└── docs/
```

## Pengujian

```bash
python -m pytest -q
```

Pengujian terakhir yang tercatat dalam [laporan verifikasi](docs/verification_report.md) menghasilkan **121 tes lulus**. Tes mencakup autentikasi, hak akses, aturan stok, transaksi, alur distribusi, pengadaan, laporan, API dan proteksi seed. Hasil tersebut berasal dari pengujian pengembangan yang tercatat, bukan pengujian ulang saat README ini diperbarui.

## Dokumentasi

| Dokumen | Isi |
|---|---|
| [Manual pengguna](docs/user_manual.md) | Panduan penggunaan menu dan fitur |
| [Handoff](docs/HANDOFF.md) | Panduan anggota kelompok untuk menjalankan dan melanjutkan proyek |
| [Arsitektur](docs/architecture.md) dan [Database](docs/database.md) | Struktur sistem dan penyimpanan data |
| [API](docs/api.md) | Endpoint REST di `/api/inventory` dan cara autentikasi |
| [Laporan verifikasi](docs/verification_report.md) | Hasil dan cakupan pengujian |
| [Naskah demo](docs/demo_script.md) | Skenario presentasi aplikasi |
| [Panduan kontribusi](CONTRIBUTING.md) | Alur kerja kelompok |
| [Panduan GitHub](docs/github.md) | Pengelolaan repository |

## Catatan pengembangan

- Gunakan `reset-demo` atau `seed --force` hanya jika memang ingin mengulang data latihan. Seed ditolak pada lingkungan production.
- Jika distribusi gagal meskipun stok RS cukup, periksa stok tersedia di gudang yang dipilih, termasuk batch dan reservasi.
- MEDVORA belum terintegrasi dengan sistem eksternal. Pengujian beban, akses bersamaan, database selain SQLite dan audit keamanan profesional belum dilakukan. Login rate limiting dan MFA belum tersedia.
- Aplikasi ini merupakan prototipe akademik, bukan sistem yang siap digunakan untuk operasional rumah sakit.

## Anggota kelompok

- Nazwa Zuhrotul Laili
- Nazla Angelicha
- Yuwan Vira Antika Rini
- Erselina Aulia Dinata
- Friska Putri

Teknologi Kedokteran — Institut Teknologi Sepuluh Nopember
