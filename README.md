# MEDVORA — Intelligent Hospital Inventory Management System

![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Backend-Flask-000000?logo=flask)
![SQLite](https://img.shields.io/badge/Database-SQLite-003B57?logo=sqlite)
![Jinja2](https://img.shields.io/badge/Frontend-Jinja2-B41717?logo=jinja)
![Chart.js](https://img.shields.io/badge/Charts-Chart.js-FF6384?logo=chartdotjs&logoColor=white)
![Pytest](https://img.shields.io/badge/Testing-pytest-0A9EDC?logo=pytest)
![Status](https://img.shields.io/badge/Status-Prototipe%20akademik-087F73)

**Better Stock, Better Care.**  
*Kelola persediaan, optimalkan pelayanan.*

MEDVORA adalah aplikasi web manajemen persediaan rumah sakit yang dikembangkan sebagai proyek Teknologi Kedokteran ITS. Sistem ini menghubungkan pencatatan barang medis dan nonmedis, pengendalian persediaan, pengadaan, serta distribusi kepada unit pelayanan dalam satu aplikasi mandiri (*standalone*).

Tujuannya adalah membantu petugas mengetahui **apa yang tersedia, di mana barang disimpan, bagaimana stok berubah, dan siapa yang bertanggung jawab atas setiap transaksi**. MEDVORA bukan sistem rekam medis dan tidak bergantung pada dashboard SIMRS lain.

> **Ruang lingkup:** prototipe akademik untuk pembelajaran dan demonstrasi dengan data fiktif. Bukan perangkat lunak produksi rumah sakit, tidak tersertifikasi medis, dan tidak diklaim memenuhi regulasi tertentu.

## Panduan dokumentasi

| Kebutuhan | Dokumen |
|---|---|
| Memulai pengembangan atau menjalankan demo | [Handoff](docs/HANDOFF.md) |
| Memahami pembagian kerja dan kontribusi | [Contributing](CONTRIBUTING.md) |
| Memahami penggunaan setiap menu | [Manual pengguna](docs/user_manual.md) |
| Mempelajari arsitektur aplikasi | [Arsitektur](docs/architecture.md) |
| Memahami tabel dan relasi | [Database](docs/database.md) |
| Menggunakan endpoint REST | [Dokumentasi API](docs/api.md) |
| Memeriksa hasil serta batasan pengujian | [Laporan verifikasi](docs/verification_report.md) |
| Menyiapkan presentasi | [Naskah demo](docs/demo_script.md) |
| Mengelola repository dan cadangan kode | [Panduan GitHub](docs/github.md) |

## Fitur utama

| Modul | Fungsi |
|---|---|
| Dashboard | Ringkasan persediaan dari database, grafik aktivitas, stok kritis, kedaluwarsa, PO aktif dan permintaan tertunda. |
| Master Barang | Identitas barang, kode, barcode, kategori, satuan, harga, batas stok dan supplier. |
| Kategori, Lokasi, Supplier | Pengelompokan barang, pengelolaan gudang dan lokasi unit, serta informasi pemasok. |
| Monitoring Stok | Informasi jumlah fisik dan stok tersedia, penelusuran batch dan lokasi serta status persediaan. |
| Barang Masuk | Penerimaan dari PO maupun non-PO; konfirmasi menambah stok dan mencatat pergerakan. |
| Barang Keluar | Pengeluaran dari lokasi sumber melalui alokasi FIFO/FEFO, validasi ketersediaan dan pencatatan ledger. |
| Permintaan & Distribusi | Pengajuan kebutuhan unit, persetujuan, reservasi stok, pengiriman dan konfirmasi penerimaan. |
| Pengadaan | Purchase Request (PR), Purchase Order (PO), persetujuan serta penerimaan parsial. |
| Stock Opname | Pencatatan hasil hitung fisik, persetujuan selisih dan penerapan penyesuaian. |
| Retur & Kedaluwarsa | Pengembalian barang, karantina, pemantauan masa berlaku dan pemusnahan sesuai izin. |
| MEDVORA Insights | Analisis berbasis aturan: konsumsi rata-rata, estimasi sisa hari stok, reorder point dan rekomendasi jumlah pesanan. |
| Laporan | 12 jenis laporan yang didokumentasikan, dengan filter, ekspor Excel/PDF/CSV dan cetak. |
| Sistem | Login, pembatasan akses, notifikasi, pencarian global, audit log, tema terang/gelap/sistem dan halaman API & Sistem. |

## Peran dan hak akses

MEDVORA menggunakan Role-Based Access Control (RBAC). Izin diperiksa di server melalui dekorator `@require` dan digunakan untuk penyesuaian navigasi. Pengguna yang tidak memiliki izin tidak memperoleh akses hanya dengan mengetik URL langsung.

| Role | Akses utama | Pembatasan penting |
|---|---|---|
| Administrator (`admin`) | Seluruh izin, termasuk pengguna, sistem dan audit. | Untuk demonstrasi dan administrasi, bukan alasan untuk melewati alur kerja normal. |
| Petugas Gudang (`gudang`) | Kelola barang, penerimaan, pengeluaran, pemrosesan permintaan, transfer, retur, opname dan kedaluwarsa; lihat supplier, PO, laporan. | Tidak memiliki izin approval permintaan, PR/PO, approval opname atau pembatalan transaksi. |
| Petugas Pengadaan (`pengadaan`) | Kelola supplier, PR, PO, penerimaan pengadaan; lihat Insights dan laporan. | Tidak memiliki izin approval PR/PO atau permintaan unit maupun pemrosesan distribusi. |
| Petugas Unit (`unit`) | Lihat dashboard, barang, kategori dan stok; buat permintaan, lihat transfer, konfirmasi penerimaan sesuai lingkup objek/unit. | Tidak memiliki izin approval, pengeluaran gudang, pengadaan, laporan atau pengelolaan user. |
| Kepala Inventory (`kepala`) | Approval permintaan/PR/PO/opname, pemusnahan, retur, pembatalan transaksi, monitoring, Insights dan laporan. | Tidak memiliki izin umum membuat penerimaan barang, barang keluar atau memproses pengiriman. |
| Manajemen (`manajemen`) | Akses baca dashboard, master, stok, transaksi, pengadaan, Insights dan laporan. | Tidak memiliki izin pengelolaan transaksi, approval atau administrasi user. |

Administrator mempunyai wildcard `*`; pemisahan tugas di atas menjelaskan penggunaan operasional non-admin. Detail izin mengikuti [inventory/permissions.py](inventory/permissions.py); status transaksi dan lingkup objek juga menentukan tindakan yang boleh dilakukan.

## Alur bisnis

### Permintaan dan distribusi antarunit

```mermaid
flowchart LR
    A["Unit: buat dan ajukan"] --> B["Kepala: tinjau"]
    B --> C{"Disetujui?"}
    C -->|Tidak| R["Ditolak"]
    C -->|Ya| D["Gudang: pilih sumber dan reservasi"]
    D --> E["Gudang: kirim"]
    E --> F["Unit: terima"]
    F --> G["Selesai"]
```

| Tahap | Dampak stok |
|---|---|
| Draft, Diajukan, Disetujui | Stok fisik belum berubah. |
| Diproses | Stok dicadangkan dari sumber; mengurangi stok bebas pakai tanpa mengurangi jumlah fisik. |
| Dikirim | Stok fisik lokasi asal berkurang; barang dalam perjalanan. |
| Diterima/Selesai | Stok lokasi tujuan bertambah. |

Validasi dilakukan pada gudang sumber yang dipilih. Misalnya, total RS memiliki 60 box masker tetapi semua berada di lokasi penyimpanan unit; permintaan 50 box dari gudang pusat yang kosong tetap tidak dapat diproses. Total RS tidak menjamin setiap gudang mempunyai stok tersebut.

### Pengadaan

Petugas Pengadaan membuat PR/PO sesuai tahapan persetujuan. Kepala Inventory berwenang menyetujui PR/PO. Pemesanan tidak menambah stok sampai penerimaan dikonfirmasi. Jika PO berjumlah 100 unit dan baru diterima 60, stok bertambah 60 dengan 40 masih menunggu.

## Integritas persediaan

- Stok disimpan berdasarkan barang, batch dan lokasi. Stok fisik berbeda dari stok bebas pakai; reservasi, karantina dan kondisi batch turut menentukan ketersediaan.
- FIFO memprioritaskan barang yang diterima lebih dahulu; FEFO memprioritaskan batch layak pakai dengan kedaluwarsa terdekat.
- Validasi service dan constraint database mencegah stok negatif. Batch tidak layak pakai dikecualikan dari alokasi normal.
- Kartu stok mencatat pergerakan masuk/keluar. Pembatalan memakai jurnal pembalik, bukan menghapus transaksi asli.
- Stock opname tidak langsung mengubah stok ketika diajukan; penyesuaian berlaku setelah tahapan persetujuan dan penerapan.

**MEDVORA Insights bukan AI/ML.** Indikatornya menggunakan aturan statistik sederhana, riwayat konsumsi dan parameter persediaan. Data yang tidak memadai perlu ditafsirkan dengan hati-hati; rekomendasi tidak otomatis membuat keputusan pembelian.

## Teknologi

| Lapisan | Teknologi |
|---|---|
| Runtime | Python 3.11 atau lebih baru |
| Backend | Flask, app factory, Blueprint |
| Model & database | SQLAlchemy, Flask-SQLAlchemy, SQLite; Flask-Migrate tersedia sebagai dependensi |
| Autentikasi & form | Flask-Login, Flask-WTF |
| Frontend | Jinja2, HTML, CSS kustom, JavaScript, Chart.js, Lucide |
| Ekspor | Pandas, OpenPyXL, ReportLab |
| Pengujian | pytest |
| Aset | Plus Jakarta Sans, Inter dan aset grafik/ikon disimpan lokal di proyek |

## Instalasi lokal

Prasyarat: Git, Python 3.11+, terminal dan browser. VS Code opsional. Tidak perlu Node.js, Claude, Copilot atau server database terpisah.

```bash
git clone https://github.com/nazzzla/MEDVORA.git
cd MEDVORA
```

Jika folder proyek sudah tersedia, cukup buka folder tersebut; tidak perlu clone ulang.

### macOS / Linux

```bash
python3 --version
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
cp .env.example .env
```

Pastikan interpreter yang digunakan minimal Python 3.11. Jika Python 3.11 diinstal melalui Homebrew namun `python3` masih menunjuk versi lama, gunakan `"$(brew --prefix python@3.11)/bin/python3.11" -m venv .venv` pada virtual environment yang baru.

### Windows (PowerShell)

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Salin template konfigurasi hanya untuk instalasi baru; jangan menimpa `.env` yang sudah berisi konfigurasi lokal.

### Konfigurasi awal dan menjalankan aplikasi

Buka `.env` dan pastikan `FLASK_ENV=development`, `MEDVORA_DEMO_MODE=1`. Buat nilai `SECRET_KEY` acak dengan `python -c "import secrets; print(secrets.token_hex(32))"`, lalu salin hasilnya ke `.env` secara lokal. Untuk SQLite default, hapus atau komentari baris `DATABASE_URL`; aplikasi akan memakai path absolut `instance/medvora.db` dari konfigurasi. Jangan memasukkan rahasia ke repo.

```bash
python -m flask --app app init-db
python -m flask --app app seed
python app.py
```

Buka [http://127.0.0.1:5000](http://127.0.0.1:5000). Tunggu seed selesai sebelum login. Perintah init dan seed ditujukan untuk lingkungan demo lokal.

### Akun latihan

| Username | Role |
|---|---|
| admin | Administrator |
| gudang | Petugas Gudang |
| pengadaan | Petugas Pengadaan |
| kepala | Kepala Inventory |
| manajemen | Manajemen |
| unit, unit_icu, unit_ibs, unit_lab, unit_rnp | Petugas Unit |

Sepuluh akun fiktif dibuat oleh seed. Pada mode demo, informasi login latihan ditampilkan di halaman login. Kata sandi tidak diulang di dokumentasi ini; jangan gunakan akun latihan untuk data nyata atau mengekspos server demo ke internet.

## Variabel lingkungan

| Variabel | Keterangan |
|---|---|
| FLASK_ENV | `development`, `testing` atau `production`. Nilai tidak dikenal (termasuk kosong) ditolak. Development adalah default bila variabel tidak diset. |
| SECRET_KEY | Rahasia penandatanganan sesi; produksi memerlukan nilai yang disediakan. Gunakan nilai acak lokal. |
| DATABASE_URL | Opsional untuk SQLite default; database eksternal belum divalidasi. |
| HOSPITAL_NAME | Nama fasilitas yang ditampilkan. |
| MEDVORA_DEMO_MODE | `1` untuk latihan, `0` untuk menonaktifkan mode latihan. |
| MEDVORA_API_KEY | Kunci opsional akses API dari klien eksternal; kosong menonaktifkan akses berbasis API key. |
| PORT | Port server lokal, default 5000. |

## Arsitektur dan struktur repository

```text
MEDVORA/
├── app.py                   # titik masuk
├── config.py                # konfigurasi dan pemilihan environment
├── seed.py                  # generator data latihan
├── requirements.txt
├── .env.example             # template konfigurasi
├── inventory/
│   ├── models/              # master data, transaksi dan ledger
│   ├── services/            # aturan domain, stok, workflow, insights, laporan
│   ├── routes/              # endpoint halaman Flask
│   ├── api/                 # REST API
│   ├── permissions.py       # definisi dan pemeriksaan izin
│   ├── navigation.py        # navigasi berdasarkan akses
│   ├── forms/
│   ├── templates/inventory/ # HTML/Jinja2
│   └── static/              # CSS, JavaScript, font, ikon
├── tests/
└── docs/
```

Aliran utama: browser → route/API Flask → service → model SQLAlchemy → database. Service stok menjadi titik perubahan persediaan; pengendalian commit berada pada pemanggil agar transaksi terkait dapat dikelola bersama.

## REST API

Prefix: `/api/inventory`. Endpoint GET yang didokumentasikan: `health`, `summary`, `items`, `items/<id>`, `categories`, `warehouses`, `stock`, `alerts`, dan `requests`. Endpoint POST: `requests`. Autentikasi melalui sesi atau header `X-API-Key` sesuai konfigurasi; health publik menurut laporan pengujian. Lihat [kontrak API](docs/api.md). API tidak berarti sistem sudah tersambung ke SIMRS eksternal.

## Keamanan dan pengujian

- RBAC diterapkan pada backend, bukan hanya sidebar.
- Laporan verifikasi mencatat hash password scrypt, CSRF untuk request yang memerlukan perlindungan sesi, serta cookie HttpOnly/SameSite dan Secure di konfigurasi produksi.
- Seed latihan dan reset ditolak di production; opsi destruktif memerlukan mode demo. Pemilihan environment yang salah tidak diam-diam beralih ke development.
- File `.env`, virtual environment dan database lokal tidak untuk di-commit.

Jalankan tes dalam virtual environment:

```bash
python -m pytest -q
```

| Pemeriksaan | Hasil terdokumentasi |
|---|---|
| Suite pytest | 121 passed (87 awal + 6 keamanan + 28 seed/environment) |
| Pemeriksaan akses | 10 akun latihan × 104 pasangan route/metode |
| Seed latihan | 117 barang dan 10.622 baris ledger pada eksekusi yang dilaporkan |
| Alur bisnis | Penerimaan parsial, distribusi, FIFO/FEFO, opname, retur, pembalikan dan pembatasan stok |

Sumber: [laporan verifikasi tanggal 15 Desember 2026](docs/verification_report.md) pada commit awal [21418a4](https://github.com/nazzzla/MEDVORA/commit/21418a480af76b3a3d7e0a8bfa8843bbea452904). Angka tersebut adalah hasil yang dicatat dalam repository, bukan hasil CI atau pengujian ulang saat dokumentasi ini ditulis.

## Pemecahan masalah

| Masalah | Tindakan |
|---|---|
| ReportLab menolak versi Python | Periksa `python --version`. Buat virtual environment baru dengan Python 3.11+. |
| SQLite: unable to open database file | Periksa alamat database di `.env`. Gunakan default konfigurasi dengan mengomentari `DATABASE_URL`; jika memakai path relatif SQLite, jangan menggandakan `instance/`. |
| No such table | Jalankan `python -m flask --app app init-db` untuk database demo yang dituju. |
| Login gagal | Pastikan seed selesai dan gunakan informasi akun latihan di login. |
| Stok cukup di RS tetapi proses gagal | Periksa stok layak pakai secara spesifik di gudang sumber, batch dan reservasi. |
| Port 5000 dipakai | macOS/Linux: `PORT=5055 python app.py`; PowerShell: `$env:PORT="5055"; python app.py`. |
| Ikon atau grafik hilang | Pastikan seluruh folder aset lokal tersedia. |

**Perhatian:** `reset-demo`, `seed --force` dan eksekusi langsung seed dapat menimpa data demo. Jangan gunakan untuk database kerja; buat cadangan dan periksa konfigurasi sebelum memutuskan melakukan reset.

## Tim pengembang

Kelompok MEDVORA beranggotakan lima orang. Username GitHub dan kontribusi masing-masing dilengkapi sesuai pekerjaan aktual.

| Nama anggota | Username GitHub | Area / kontribusi yang disepakati |
|---|---|---|
| Nazwa Zuhrotul Laili | [@username] | [Isi kontribusi aktual] |
| Nazla Angelicha | [@username] | [Isi kontribusi aktual] |
| Yuwan Vira Antika Rini | [@username] | [Isi kontribusi aktual] |
| Erselina Aulia Dinata | [@username] | [Isi kontribusi aktual] |
| Friska Putri | [@username] | [Isi kontribusi aktual] |

Lihat [CONTRIBUTING.md](CONTRIBUTING.md) untuk alur kerja dan pembagian area yang disarankan. Riwayat pekerjaan yang sudah tercatat dapat ditinjau melalui [Commits](https://github.com/nazzzla/MEDVORA/commits/main/) dan [Contributors](https://github.com/nazzzla/MEDVORA/graphs/contributors).

## Keterbatasan

- Standalone; belum ada integrasi eksternal SIMRS, BPJS, e-katalog, atau barcode scanner perangkat keras.
- SQLite untuk demonstrasi; beban, akses bersamaan dan PostgreSQL/MySQL belum diuji.
- Tidak ada login rate limiting/lockout, MFA atau CSP/HSTS menurut laporan verifikasi; belum ada audit keamanan profesional.
- Pengujian lintas browser/perangkat secara otomatis dan seluruh tautan notifikasi per role belum tercakup lengkap.
- Ketepatan waktu ledger untuk transaksi baru pernah menjadi catatan saat demo; perlu verifikasi lokal terpisah.
- Tidak ada klaim sertifikasi, kesiapan produksi atau kepatuhan regulasi. Gunakan data fiktif.

---

MEDVORA — proyek akademik Teknologi Kedokteran ITS.
