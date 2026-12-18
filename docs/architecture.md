# Arsitektur MEDVORA

```mermaid
flowchart LR
  B[Browser] -->|HTML/JS| R[routes /inventory]
  B -->|fetch JSON| R
  S[Skrip / klien eksternal] -->|X-API-Key| A[api /api/inventory]
  R --> V[services]
  A --> V
  V --> M[models SQLAlchemy]
  M --> D[(SQLite / DB lain)]
  V --> L[(stock_movements - ledger)]
```

## Lapisan
- **models/** – skema (core.py master; transactions.py transaksi, ledger, notifikasi, audit).
- **services/** – seluruh aturan bisnis. `stock.py` (alokasi FEFO/FIFO, konfirmasi penerimaan/pengeluaran, transfer, opname, retur, karantina), `workflow.py` (status & persetujuan), `summary.py` (status stok & ringkasan), `insights.py` (aturan), `notifications.py`, `reports.py`/`exporter.py`, `audit.py`, `numbering.py`.
  Service **tidak commit**; pemanggil (route/seed/tes) yang commit, dan helper `attempt()` melakukan rollback bila `StockError`.
- **routes/** – blueprint `inventory` (`/inventory`), izin via dekorator `@require("izin")`.
- **api/** – blueprint `inventory_api` (`/api/inventory`), CSRF-exempt, autentikasi sesi atau `X-API-Key`.

## Model stok
`StockBalance(item, batch, warehouse)` menyimpan `quantity`, `quarantined`, `reserved`.
`Tersedia = quantity − quarantined − reserved` (0 jika batch kedaluwarsa atau kondisi ≠ Baik). Ledger `stock_movements` bersifat tambah-saja; koreksi memakai baris `REVERSAL`.
Alokasi: FEFO untuk barang berkedaluwarsa, FIFO untuk lainnya.

Transfer: `Draft → Siap Dikirim (reservasi) → Dalam Perjalanan (stok sumber berkurang) → Diterima (stok tujuan bertambah)`.

## Status
- Stok: Habis, Kritis (≤ safety), Menipis (≤ minimum), Overstock (> maksimum), Karantina, Kedaluwarsa, Aman.
- Kedaluwarsa: Aman >90 hari, Perhatian 31–90, Peringatan 1–30, Kedaluwarsa ≤0.

## Insights (berbasis aturan)
ADC = total pemakaian konsumsi 30 hari / jumlah hari efektif (minimal 3 transaksi & 7 hari, jika tidak ditandai *data terbatas*); DSR = tersedia / ADC; ROP = ADC × lead time + safety stock; posisi = tersedia + PO berjalan − komitmen; qty rekomendasi = max(0, maksimum − posisi).
