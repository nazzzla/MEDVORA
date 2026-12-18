# Berkontribusi pada MEDVORA

Dokumen ini adalah usulan alur kerja kelompok untuk pengembangan dan pemeliharaan MEDVORA. Terapkan setelah disepakati bersama. Aturannya tidak diklaim sudah dipaksakan oleh CI, CODEOWNERS, atau branch protection.

## Anggota kelompok

- Nazwa Zuhrotul Laili
- Nazla Angelicha
- Yuwan Vira Antika Rini
- Erselina Aulia Dinata
- Friska Putri

## Area pengembangan

Pembagian berikut adalah pengelompokan ruang lingkup pekerjaan, bukan daftar kontribusi individual. Penanggung jawab dan reviewer setiap perubahan disepakati bersama sesuai kebutuhan.

| Area | Lingkup |
|---|---|
| Platform dan keamanan | App factory, konfigurasi, autentikasi, permission, seed safety |
| Data dan persediaan | Model, stock ledger, FIFO/FEFO, transaksi |
| Alur operasional | Permintaan, distribusi, PR/PO, opname, retur |
| Antarmuka dan analitik | Template, CSS, JavaScript, dashboard, Insights, laporan |
| Pengujian dan dokumentasi | Pytest, manual, verifikasi, skenario demo |

Riwayat commit dan pull request mencatat perubahan yang dilakukan melalui GitHub. Kontribusi di luar GitHub dapat didokumentasikan sesuai kegiatan yang benar-benar dilakukan. Penggunaan AI dapat dijelaskan pada PR sesuai kebijakan tugas.

## Mulai bekerja

1. Baca [README](README.md) dan [Handoff](docs/HANDOFF.md).
2. Clone repo atau buka salinan lokal yang sudah ada. Pastikan tidak ada pekerjaan lokal yang belum disimpan sebelum sinkronisasi.
3. Ikuti instalasi Python dan database demo di README.
4. Kerjakan satu tujuan per branch. Contoh:

```bash
git switch main
git pull --ff-only
git switch -c docs/perbaikan-panduan
```

Jika tidak mempunyai hak tulis, koordinasikan akses dengan pemilik repository atau gunakan fork dan pull request.

## Aturan perubahan

- Jangan mengubah stok langsung dari template, JavaScript atau manipulasi database manual. Gunakan service domain agar saldo dan ledger tetap konsisten.
- Jangan melemahkan CSRF, RBAC, batasan unit, validasi stok, pembatalan atau proteksi seed demi kemudahan pengujian.
- Perubahan status transaksi harus mengikuti aturan workflow. Uji juga jalur gagal dan tindakan berulang.
- Jangan gunakan data pasien, kredensial asli, database produksi atau data rumah sakit nyata.
- Jangan commit `.env`, database lokal, `.venv`, cache, ekspor sensitif, token ataupun kunci API.
- Jalankan tes menggunakan database latihan atau sementara; backup sebelum reset. Jangan menjalankan seed destruktif pada data kerja.
- Pertahankan gaya antarmuka dan terminologi yang ada kecuali perubahan desain memang disetujui.
- Jangan mengklaim fitur, hasil tes, integrasi atau sertifikasi yang tidak terbukti.

## Pemeriksaan sebelum commit

```bash
python -m pytest -q
git status
git diff
git diff --cached
```

Periksa tidak ada file sensitif yang masuk daftar staging. Untuk perubahan dokumentasi saja, cek semua tautan relatif, perintah instalasi dan konsistensi istilah; jangan melaporkan tes yang tidak dijalankan.

## Pesan commit

Gunakan pesan singkat yang mencerminkan pekerjaan nyata.

| Awalan | Contoh |
|---|---|
| feat: | feat: tambahkan filter laporan |
| fix: | fix: validasi stok sumber distribusi |
| test: | test: tambah regresi reservasi |
| docs: | docs: perjelas instalasi lokal |
| refactor: | refactor: rapikan helper laporan |

Contoh staging yang terfokus:

```bash
git add README.md CONTRIBUTING.md docs/HANDOFF.md
git commit -m "docs: lengkapi dokumentasi MEDVORA"
```

Anggota yang mengerjakan perubahan menggunakan identitas Git sendiri. Jangan memalsukan tanggal, nama, email atau riwayat kontribusi.

## Pull request (PR)

Usulan prosedur: kirim branch ke remote yang tepat, lalu buat PR menuju main melalui GitHub. Minta pemeriksaan minimal oleh anggota yang memahami area perubahan. Jangan menghapus atau menimpa perubahan anggota lain.

Isi deskripsi PR:

- Latar belakang dan perubahan utama.
- File atau modul yang berubah.
- Dampak pada UI, database, hak akses, dan transaksi (jika ada).
- Cara reproduksi atau screenshot bila relevan.
- Perintah tes yang benar-benar dijalankan beserta hasil.
- Keterbatasan dan langkah verifikasi manual.
- Bantuan alat AI, bila dipakai dan relevan menurut aturan mata kuliah.

Checklist reviewer:

- [ ] Scope sesuai tujuan.
- [ ] Tidak ada rahasia atau data sensitif.
- [ ] Hak akses dan alur stok tidak melemah.
- [ ] Tidak ada klaim hasil tes yang tidak dijalankan.
- [ ] Dokumentasi sesuai perilaku aplikasi.
- [ ] Konflik dan error yang ditemukan diselesaikan sebelum merge.

## Pelaporan bug dan persiapan rilis demo

Gunakan Issues bila tersedia, atau daftar kerja kelompok. Catat role, langkah, hasil aktual, hasil yang diharapkan, serta screenshot tanpa informasi rahasia. Contoh: permintaan gagal dari gudang yang stoknya nol meski stok RS tersedia; verifikasi lokasi dan batch sebelum menyebutnya bug.

Sebelum presentasi: lakukan smoke test login, dashboard, penerimaan, pengeluaran, permintaan lintas role, laporan, dan persistensi database. Simpan backup data latihan dan catat batasan yang belum diuji. Jangan melakukan perubahan besar menjelang demo tanpa persetujuan tim.

MEDVORA tetap prototipe akademik. Penggunaan di rumah sakit nyata membutuhkan proses validasi, keamanan, operasional dan persetujuan yang terpisah.
