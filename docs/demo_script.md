# Naskah Demo MEDVORA

Persiapan: `flask --app app reset-demo`, jalankan `python app.py`, siapkan dua jendela browser (atau satu jendela dengan profil berbeda): **unit** dan **gudang/kepala**.

## Versi singkat (± 5 menit)
1. **Masalah & solusi (30 dtk)** – Persediaan RS sering habis atau kedaluwarsa; MEDVORA memberi satu sumber data stok yang dapat ditelusuri. Tunjukkan slogan *Better Stock, Better Care*.
2. **Dashboard (60 dtk)** – Login `admin`. Tunjukkan KPI dari database, grafik, daftar prioritas, tema gelap.
3. **Alur permintaan (120 dtk)** – `unit`: buat permintaan → ajukan. `kepala`: setujui (tunjukkan stok **belum** berkurang). `gudang`: proses → kirim (stok sumber berkurang, status Dalam Perjalanan). `unit`: terima. Buka Kartu Stok untuk melihat ledger.
4. **Insights (45 dtk)** – Buka kartu rekomendasi, tunjukkan rumus ADC/ROP.
5. **Kontrol (45 dtk)** – Coba keluarkan barang melebihi stok → ditolak. Tunjukkan kalender kedaluwarsa.
6. **Penutup (15 dtk)** – REST API bawaan, hasil tes, keterbatasan: prototipe akademik standalone.

## Versi lengkap (± 12 menit)
Tambahkan: Master Barang & barcode, PR → PO → penerimaan parsial, stock opname dengan persetujuan, retur & karantina, laporan Excel/PDF, audit log, RBAC (login `manajemen`, coba buka Pengguna → 403), halaman API & Sistem (status nyata), API (`curl` /health dan /items).

## Naskah 2 presenter
**Presenter A (alur & bisnis)**: pembukaan masalah → dashboard → alur permintaan sebagai pengguna unit dan kepala → Insights → penutup.
**Presenter B (teknis)**: arsitektur (Blueprint, services, ledger) → aturan stok (FEFO, tanpa negatif) di sisi gudang → PR/PO dan opname → RBAC & audit → REST API → hasil tes & keterbatasan.
Serah-terima: A mengatakan "Bagaimana sistem menjaga stok tetap benar? Silakan, B." – B kembali ke A untuk penutup.

## Pertanyaan yang mungkin muncul
- *Apakah Insights memakai AI?* Tidak; aturan statistik yang transparan.
- *Apakah siap produksi?* Tidak; prototipe akademik dengan data fiktif.
- *Apakah terhubung ke SIMRS lain?* Tidak; MEDVORA aplikasi mandiri dengan database dan API sendiri.
