# Laporan Verifikasi Akhir MEDVORA

Semua angka di bawah berasal dari eksekusi nyata pada 15 Des 2026 (Python 3.13, Flask 3.1, SQLite). Skrip verifikasi ad-hoc dijalankan terhadap **salinan** database seed (bukan database asli); suite `pytest` memakai database memori.

## 1. Hasil pengujian
| Pemeriksaan | Hasil |
|---|---|
| `pytest` (suite otomatis) | **121 passed** (87 awal + 6 tes keamanan + 28 tes keamanan seed/environment), ~35 dtk |
| Akses peran: 10 akun seed × 104 pasangan route/metode | 0 kasus peran terlarang yang lolos (semua respons 403); 0 kasus peran yang berhak mendapat 500 |
| Akses tanpa login: semua route | 92 × redirect ke login, 9 × 401 (API); tidak ada yang lolos (kecuali `/api/inventory/health` yang memang publik) |
| Alur kerja pada data seed (A–F di bawah) | Semua pemeriksaan lulus; invarian ledger terpenuhi setelah setiap langkah |
| Keamanan (CSRF, hash, cookie, API key, prod config, git) | Lihat bagian 3 |

Catatan interpretasi akses: skrip menandai 40 respons 403 pada peran yang berhak. Seluruhnya adalah (a) POST `/…/action` tanpa nilai `action` (aksi tidak dikenal → 403) atau (b) perwakilan unit membuka permintaan/distribusi milik **unit lain** (pembatasan objek, memang diharapkan). Bukan celah.

## 2. Verifikasi alur kerja (data seed nyata)
Invarian yang diperiksa setelah **setiap** langkah, langsung pada tabel SQL: tidak ada saldo/reserved/karantina negatif; reserved+karantina ≤ qty; `stock_balances.quantity` = Σ(qty_in − qty_out) ledger per (barang, batch, gudang); `balance_after` berjalan konsisten; reservasi aktif = kolom reserved; tidak ada pengeluaran dari batch setelah tanggal kedaluwarsa.
Baseline seed: 10.622 baris ledger, semua invarian 0 pelanggaran.

| Alur | Yang dibuktikan |
|---|---|
| PO → penerimaan parsial | PO jadi *Partially Received*, `received_qty` & stok naik tepat sebesar jumlah diterima, 1 baris ledger; penerimaan melebihi PO ditolak; pelunasan sisa OK |
| Permintaan → persetujuan → pengiriman → penerimaan | Persetujuan & proses (reservasi) tidak mengurangi stok; dispatch mengurangi sumber, tujuan belum bertambah (dalam perjalanan, total berkurang 20 tanpa hitung ganda); unit lain tidak bisa menerima; receive menambah tujuan, total stok kembali konsisten; receive kedua diabaikan |
| FEFO | Item multi-batch: batch kedaluwarsa terdekat dihabiskan dulu (76), sisanya dari batch berikutnya (2). FIFO dan alokasi multi-batch juga diuji di pytest |
| Stock opname | Stok tidak berubah saat diajukan/disetujui; berubah −3 hanya saat *apply*; 1 baris `OPNAME_ADJ`; `manajemen` tidak bisa menyetujui; apply kedua diabaikan |
| Retur & pembalikan | Retur supplier −4; pembatalan pengeluaran oleh `gudang` ditolak (403), oleh `kepala` berhasil dengan baris `REVERSAL` (baris asli tetap); pembatalan kedua tidak mengubah stok |
| Kedaluwarsa & karantina | Pengeluaran melebihi stok *layak pakai* (tidak menghitung batch kedaluwarsa/karantina) ditolak pada 3 kasus seed; karantina/pelepasan/pemusnahan diuji di pytest |

## 3. Keamanan
| Area | Temuan |
|---|---|
| CSRF | Aktif di runtime normal. POST tanpa token → 400 pada semua endpoint yang dicoba (login, barang, penerimaan, pengeluaran, aksi permintaan/PO/opname, pengguna, pengaturan, preferensi, logout). Pada produksi (HTTPS) Referer juga diperiksa Flask-WTF |
| Hash password | Werkzeug `scrypt` dengan salt unik (10 hash berbeda); tidak ada plaintext di DB |
| Sesi | Cookie `HttpOnly`, `SameSite=Lax`; `Secure` pada konfigurasi produksi (terbukti pada respons HTTPS); masa sesi 8 jam. Login menolak open-redirect (`next` eksternal) |
| RBAC server-side | Diuji lewat akses URL langsung untuk 10 akun; UI hanya menyembunyikan menu, server tetap menegakkan izin |
| API key | Dibandingkan dari variabel lingkungan; kunci kosong/tidak diset → ditolak; kunci salah/prefiks → 401; kunci tidak muncul di respons API maupun halaman API & Sistem. Metode tulis lain pada endpoint baca → 405 |
| SECRET_KEY | Produksi **menolak start** tanpa `SECRET_KEY`. Development memakai default tidak aman (hanya untuk lokal) |
| Mode demo | `MEDVORA_DEMO_MODE` default 0 pada produksi; kotak akun demo tidak muncul di produksi; reset data demo ditolak pada produksi (diuji; user tetap 10) |
| `.env` & database | `git init` pada salinan: `.env` dan `instance/*.db` **tidak** ter-track; `.env.example` ter-track dan hanya berisi placeholder |
| Header | `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN` ada |

## 4. Masalah yang ditemukan dan diperbaiki
1. **POST API dengan sesi login tanpa token CSRF menghasilkan HTTP 500** (pengecualian `ValidationError` tidak ditangkap). Permintaan tetap ditolak, tetapi seharusnya 400 `csrf_failed`. *Diperbaiki* di `inventory/api/__init__.py`; tes regresi ditambahkan (terbukti gagal tanpa perbaikan).
2. **Kata sandi demo tertanam di JavaScript halaman login pada produksi** walau kotak demo tersembunyi. *Diperbaiki*: nilai hanya dirender bila mode demo aktif; tes ditambahkan.
3. **Logout dapat dipicu lewat GET** (logout lintas-situs). *Diperbaiki*: hanya POST (UI sudah memakai form POST + CSRF); tes ditambahkan.

Tidak ada cacat integritas stok yang ditemukan pada alur yang diuji.

## 5. Keterbatasan yang tersisa (tidak diperbaiki — di luar lingkup fase ini)
- **Tidak ada pembatasan percobaan login / lockout** (12 kegagalan beruntun tidak mengunci akun). Perlu rate limiting sebelum penggunaan nyata.
- Tidak ada `Content-Security-Policy` dan `Strict-Transport-Security` (HSTS) dari aplikasi; sebaiknya diatur di reverse proxy.
- Tidak ada kebijakan kompleksitas/rotasi kata sandi dan tidak ada MFA; kata sandi demo identik untuk 10 akun (hanya untuk demo).
- Default `SECRET_KEY` development bersifat publik; wajib diganti di luar lokal.
- Pengujian: tidak ada uji beban, uji konkurensi (dua pengguna mengubah stok bersamaan), uji PostgreSQL/MySQL, uji lintas browser otomatis, maupun pemindaian kerentanan/penetration test profesional.
- Skrip verifikasi alur kerja pada seed dijalankan sebagai skrip ad-hoc, bukan bagian suite `pytest` (suite memakai dataset minimal); tautan notifikasi yang mengarah ke halaman yang tidak boleh dibuka peran tertentu tidak diperiksa satu per satu.
- Sistem tetap prototipe akademik: tidak tersertifikasi medis dan tidak diklaim memenuhi regulasi.

## 6. Tambahan: keamanan seed (fase lanjutan)
Temuan: `flask seed`/`--force` dapat mengisi akun demo atau menjatuhkan semua tabel di produksi, dan `python seed.py` memakai `create_app("development")` yang di-hardcode sehingga mengabaikan `FLASK_ENV`.
Perbaikan (tanpa mengubah logika inventori/UI):
- `seed.run_seed()` memuat penjaga `_guard_seed()` sebelum menyentuh database: produksi selalu ditolak (walau `MEDVORA_DEMO_MODE=1`); `--force` hanya bila `MEDVORA_DEMO_MODE=1`.
- `seed.py` kini memuat `.env` lebih dulu (seperti `app.py`), memilih environment dari `FLASK_ENV` (default development), menolak nilai tak dikenal (mis. `prod`) alih-alih diam-diam jadi development, dan menampilkan pesan `DITOLAK:` (exit code 1) tanpa traceback, termasuk bila produksi tanpa `SECRET_KEY`.

Hasil nyata: 15 tes di `tests/test_seed_safety.py` lulus, termasuk 4 tes subprocess `python seed.py` pada SQLite sementara yang sudah berisi tabel dan user (FLASK_ENV=production, `.env`-only, nilai tak dikenal, tanpa SECRET_KEY): exit ≠ 0, tabel & user tetap, tanpa akun demo, tanpa traceback. Dengan `create_app("development")` dikembalikan, tes subprocess produksi gagal (terbukti mendeteksi bypass). Pemeriksaan manual pada salinan database seed berlabel produksi: `python seed.py`, `flask seed`, `seed --force`, `reset-demo` semuanya ditolak, data tetap 10 user / 10.622 baris ledger. Seed development berfungsi (117 barang, 10.622 baris ledger).
Catatan: tes subprocess memakai database sementara; tidak ada yang dijalankan terhadap database produksi sungguhan.

## 7. Tambahan: fallback environment diam-diam (fase lanjutan)
Temuan kritis: `create_app()` memakai `CONFIGS.get(nama, CONFIGS["development"])`, sehingga `FLASK_ENV=prod` (salah ketik) diam-diam menjadi **development**, dengan `DEMO_MODE` aktif. Akibatnya `flask --app app seed --force` dapat menjatuhkan semua tabel; perlindungan pada `python seed.py` saja tidak cukup.
Perbaikan (tanpa mengubah logika inventori/UI):
- `config.resolve_config()` menjadi satu-satunya aturan pemilihan environment: `None` → baca `FLASK_ENV`; **development hanya bila FLASK_ENV tidak diset sama sekali**; nama lain di luar `development|production|testing` (termasuk `prod`, `staging`, `Production`, ` production`, string kosong) → `ConfigError` dengan pesan yang menyebut nilai salah dan daftar nilai valid.
- `create_app(config_name=None)` memakai aturan itu (tidak ada lagi fallback). `app.py` memanggil `create_app()` tanpa argumen dan keluar dengan pesan bersih (exit 1, tanpa traceback); Flask CLI mengimpor `app.py` sehingga ikut terlindungi; `seed.py` memakai `create_app()` yang sama dan mencetak `DITOLAK: …`.

Hasil nyata (pytest 121 passed; 13 tes baru ditambahkan, tes lama tidak diubah): subprocess `flask --app app seed --force` dengan `FLASK_ENV` = `prod`, `staging`, `Production`, `developmnet`, kosong, pada SQLite sementara berisi tabel+user dan `MEDVORA_DEMO_MODE=1`: exit ≠ 0, tabel & user utuh, tanpa akun demo, tanpa traceback, pesan menyebut environment yang salah. Juga diuji: `production` valid tetap ditolak seed; `import app` dengan env salah keluar bersih; `resolve_config`/`create_app` menerima development/testing/production dan menolak nilai salah; `flask routes` berjalan pada ketiga environment valid dan tanpa FLASK_ENV. Dengan fallback dikembalikan, tes `flask seed --force` + `FLASK_ENV=prod` gagal (bypass terdeteksi).
Pemeriksaan manual pada salinan database seed (10 user, 10.622 baris ledger) untuk `prod`, `staging`, `production`: `flask seed`, `seed --force`, `reset-demo`, dan `python seed.py` semuanya ditolak (exit 1) dan data tetap utuh. Seed development (`flask seed` tanpa FLASK_ENV) berhasil.
Cakupan: perlindungan ini berlaku untuk titik masuk `app.py`, Flask CLI, `python seed.py`, dan `create_app()`. Tidak ada pelindung terhadap seseorang yang sengaja menjalankan kode Python sendiri yang memanggil `db.drop_all()`; itu di luar model ancaman.

