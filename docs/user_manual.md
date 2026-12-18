# Panduan Pengguna MEDVORA

## Masuk
Buka `/inventory/login`, pilih akun demo atau ketik username & kata sandi. Tema (terang/gelap/sistem) diatur dari ikon di topbar dan tersimpan per pengguna.

## Navigasi
Sidebar (dapat diciutkan) hanya menampilkan menu sesuai peran. `Ctrl+K` membuka pencarian cepat; `g` lalu `d`/`i`/`s` untuk pintasan Dashboard/Barang/Stok. Lonceng menampilkan notifikasi (stok kritis, kedaluwarsa, PO terlambat, permintaan menunggu).

## Alur kerja per peran
- **Perwakilan Unit** – *Permintaan Barang → Buat*, pilih barang & jumlah, ajukan; pantau status; saat barang tiba buka *Distribusi* → **Terima**.
- **Kepala Inventory** – *Permintaan* → tinjau, **Setujui** (boleh ubah jumlah) atau **Tolak** (alasan wajib). Juga menyetujui PR/PO, opname, dan memusnahkan barang kedaluwarsa. Persetujuan tidak mengurangi stok.
- **Petugas Gudang** – **Proses** permintaan (memilih gudang sumber, reservasi stok FEFO), **Kirim** (stok sumber berkurang, status Dalam Perjalanan), mencatat Barang Masuk/Keluar, opname, retur, karantina.
- **Petugas Pengadaan** – Supplier, Purchase Request → PO (persetujuan → Ordered), penerimaan parsial pada *Penerimaan PO*.
- **Manajemen** – hanya melihat dashboard, Insights, dan laporan.
- **Administrator** – semua akses + pengguna, audit log, pengaturan, halaman API & Sistem.

## Aturan yang akan menolak tindakan Anda
Stok akan menjadi negatif · batch kedaluwarsa/karantina dipakai · jumlah ≤ 0 · barang berkedaluwarsa tanpa tanggal kedaluwarsa · penerimaan melebihi PO · konfirmasi dokumen dua kali · selisih opname tanpa alasan.

## Laporan
*Laporan* → pilih jenis & periode → lihat, **Excel**, **PDF**, **CSV**, atau **Cetak**. Setiap ekspor tercatat di audit log.

## MEDVORA Insights
Rekomendasi berbasis aturan (bukan AI). Tiap kartu menampilkan data, rumus, dan tindakan. Barang dengan riwayat pemakaian sedikit ditandai "data terbatas".
