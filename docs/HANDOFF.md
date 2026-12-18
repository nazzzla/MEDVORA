# Handoff MEDVORA

Panduan praktis untuk anggota kelompok yang baru membuka repository, melanjutkan pekerjaan, atau menyiapkan demonstrasi.

## 1. Mulai dalam empat langkah

1. **Buka repo.** Clone [MEDVORA](https://github.com/nazzzla/MEDVORA) atau buka folder lokal yang sudah ada di VS Code. Baca [README](../README.md).
2. **Siapkan Python.** Gunakan Python 3.11+, virtual environment .venv, dan instal requirements.txt.
3. **Siapkan database latihan.** Salin .env.example ke .env jika belum ada, buat secret lokal, pastikan development dan mode demo aktif. Jalankan init-db lalu seed ke database demo baru.
4. **Jalankan dan coba.** Gunakan python app.py, buka http://127.0.0.1:5000, masuk dengan salah satu akun latihan yang tampil pada login.

Perintah dasar setelah virtual environment aktif:

```bash
python --version
python -m pip install -r requirements.txt
python -m flask --app app init-db
python -m flask --app app seed
python app.py
```

Untuk menjalankan kembali aplikasi yang sudah disiapkan, cukup aktifkan virtual environment dan jalankan python app.py. Tidak perlu mengulang seed. Gunakan Ctrl+C untuk berhenti; deactivate untuk keluar dari virtual environment.

## 2. Di mana kode penting berada?

| Lokasi | Untuk memahami |
|---|---|
| ../app.py | startup aplikasi |
| ../config.py | environment, database, cookie, demo mode |
| ../seed.py | data latihan dan perlindungan reset |
| ../inventory/permissions.py | role, permission, dekorator require |
| ../inventory/navigation.py | menu yang tampil untuk tiap akun |
| ../inventory/models/ | identitas barang, batch, saldo, dokumen dan ledger |
| ../inventory/services/stock.py | aturan perubahan stok dan alokasi |
| ../inventory/services/workflow.py | proses status dan persetujuan |
| ../inventory/services/insights.py | indikator rekomendasi berbasis aturan |
| ../inventory/routes/ | pengendali halaman dan aksi |
| ../inventory/api/ | kontrak endpoint REST |
| ../inventory/templates/inventory/ | tampilan Jinja |
| ../inventory/static/ | gaya, JavaScript dan aset |
| ../tests/ | tes regresi dan fungsional |

Mulai dengan [arsitektur](architecture.md), [database](database.md), [manual pengguna](user_manual.md), [API](api.md) dan [laporan verifikasi](verification_report.md).

## 3. Peta tanggung jawab dan alur demonstrasi

| Akun | Tindakan utama |
|---|---|
| gudang | lihat stok, catat barang masuk/keluar, alokasikan dan kirim |
| unit_icu (atau akun unit yang sesuai) | buat dan ajukan permintaan, konfirmasi penerimaan |
| kepala | nilai permintaan dan beri persetujuan |
| pengadaan | PR, PO dan penerimaan pengadaan |
| manajemen | lihat dashboard, Insights dan laporan |
| admin | administrasi akun dan sistem |

Administrator memiliki seluruh izin. Untuk memperlihatkan RBAC, gunakan akun non-admin dalam simulasi.

### Skenario demo rekomendasi (gunakan data fiktif)

| Langkah | Aksi di browser | Bukti yang ditunjukkan |
|---|---|---|
| 1 — gudang | Monitoring Stok → cari barang → detail batch/lokasi. | Catat stok tersedia pada gudang sumber, bukan sekadar total RS. |
| 2 — unit | Permintaan Barang → buat permintaan kecil → ajukan. | Nomor permintaan, unit, jumlah, status Diajukan. |
| 3 — kepala | Buka permintaan dengan nomor yang sama → setujui. | Status Disetujui, stok fisik belum berkurang. |
| 4 — gudang | Buka permintaan → pilih gudang sumber yang memiliki stok → proses/alokasi → kirim. | Reservasi dan status pengiriman; stok sumber berkurang saat dikirim. |
| 5 — unit yang sama | Buka permintaan/distribusi → konfirmasi penerimaan. | Stok tujuan bertambah, status penerimaan berubah. |
| 6 — manajemen | Dashboard, Insights, Laporan → filter periode → coba ekspor. | Ringkasan berbasis database dan data yang dapat ditelusuri. |

Nama tombol mengikuti UI pada versi lokal. Pilih barang dan jumlah yang telah diperiksa sebelumnya. Jangan memaksa workflow apabila gudang sumber tidak memenuhi kebutuhan.

### Memahami angka pada layar

- Fisik (Lokasi): stok tercatat pada cakupan lokasi yang dipilih.
- Tersedia (RS): jumlah stok layak pakai pada cakupan rumah sakit, bukan jaminan stok tersedia pada satu gudang.
- Dialokasikan: stok dicadangkan untuk kebutuhan yang sedang diproses.
- Batch & Lokasi: posisi barang saat ini per lot dan tempat simpan.
- Pergerakan Terakhir: riwayat transaksi; saldo adalah sisa setelah pergerakan sesuai cakupan ledger.
- Dalam PO: kebutuhan pemesanan yang belum diterima sesuai statusnya; bukan stok fisik.

Contoh yang pernah muncul pada demo: 60 box Surgical Mask ada di Penyimpanan Unit Pelayanan, sementara Gudang Pusat kosong. Permintaan 50 box dari Gudang Pusat gagal karena sumber tersebut tidak memiliki stok siap pakai. Cari barang lain yang tersedia di tiga gudang yang diizinkan atau isi persediaan demo dengan penerimaan yang sah sebelum mendemonstrasikan alur sukses.

## 4. Pemeriksaan dan troubleshooting

| Gejala | Pemeriksaan |
|---|---|
| Versi ReportLab tidak kompatibel | Python 3.11+, dan pastikan pip terikat pada interpreter .venv yang aktif. |
| Database tidak terbuka | Gunakan default SQLite dengan mengomentari DATABASE_URL pada .env, atau periksa path database yang dipilih. Hindari instance/instance/. |
| Init-db/seed tidak dikenali | Periksa error import aplikasi terlebih dahulu; pastikan berada di root project dan dependensi terinstal. |
| Login ditolak | Pastikan database benar dan seed sudah selesai. Jangan memakai database pengguna lain. |
| Menu tidak muncul / HTTP 403 | Periksa role dan lingkup unit; baca permissions.py. Pembatasan dapat memang disengaja. |
| Stok RS cukup, pengiriman gagal | Periksa lokasi sumber, batch expired/rusak, karantina dan reservasi. |
| Waktu transaksi tidak sesuai | Catatan demo menunjukkan jam ledger perlu diverifikasi. Catat transaksi baru dan bandingkan waktu input, konfirmasi, ledger; jangan mengubah jam sistem atau catatan historis sembarangan. |
| Gagal mengekspor | Cek filter, izin, format yang tersedia dan dependensi exporter. |

## 5. Pengujian

```bash
python -m pytest -q
```

Baseline terdokumentasi: 121 tes lulus pada 15 Desember 2026, termasuk tes keamanan seed dan environment. Lihat [verification_report.md](verification_report.md). Ini bukan hasil pengujian ulang dari dokumen handoff.

Smoke test manual yang disarankan sebelum demo:

- [ ] Login sebagai gudang, unit, kepala dan manajemen.
- [ ] Barang masuk 5 unit menambah saldo.
- [ ] Barang keluar 2 unit mengurangi saldo lokasi sumber.
- [ ] Batch dan pergerakan tercatat sesuai referensi.
- [ ] Distribusi lintas role berhasil dari gudang dengan stok memadai.
- [ ] Unit lain tidak dapat menerima dokumen milik unit pemohon.
- [ ] Pengeluaran melebihi stok layak pakai ditolak.
- [ ] Laporan bisa difilter dan satu file ekspor dapat dibuka.
- [ ] Aplikasi dapat dimulai ulang dan data tetap tersimpan.

## 6. Menjaga data dan kerja kelompok

**Jangan menjalankan reset-demo atau seed --force hanya untuk mengatasi error.** Perintah tersebut destruktif di lingkungan demo yang mengizinkan reset. Eksekusi langsung python seed.py juga dapat menimpa data demo.

Untuk backup manual SQLite lokal, hentikan server dan pastikan tidak ada proses lain yang menulis database, lalu salin database ke lokasi pribadi yang aman dan beri penanda waktu. Pastikan sumbernya benar dari konfigurasi .env; default adalah instance/medvora.db. Jangan commit database atau backup. Tidak ada klaim backup otomatis atau uji restore otomatis dalam MEDVORA.

Gunakan [CONTRIBUTING](../CONTRIBUTING.md) untuk alur kerja tim. Simpan perubahan kecil dan laporkan tes aktual. Jangan menambah fitur besar menjelang presentasi sebelum alur utama stabil.

## 7. Status dan batasan

MEDVORA adalah prototipe akademik mandiri dengan SQLite dan data latihan. Belum diuji untuk beban tinggi, konkurensi, PostgreSQL/MySQL, keamanan profesional maupun penggunaan produksi. Belum ada login rate limiting, MFA atau CSP/HSTS menurut laporan verifikasi. Insights berbasis rumus dan aturan, bukan machine learning. Integrasi dengan SIMRS kelas tidak dibutuhkan dan tidak diklaim tersedia.

Basis dokumen: repository main pada commit 21418a4, README dan laporan verifikasi, serta pemeriksaan langsung config.py dan permissions.py. Dokumen ini bukan audit penuh seluruh source code maupun sertifikat keamanan.
