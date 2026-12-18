# REST API `/api/inventory`

Autentikasi: (a) sesi login browser (izin peran berlaku; metode tulis memerlukan `X-CSRFToken`), atau (b) header `X-API-Key: <MEDVORA_API_KEY>` untuk skrip/klien eksternal. Bila `MEDVORA_API_KEY` tidak diset, kunci apa pun ditolak.
Format: `{"success":true,"data":...,"meta":...}` atau `{"success":false,"error":{"code","message","details"}}`.

| Metode | Path | Keterangan |
|---|---|---|
| GET | `/health` | Tanpa autentikasi; status & koneksi DB |
| GET | `/summary` | KPI ringkas |
| GET | `/items`, `/items/<id>` | Daftar/detail barang beserta stok |
| GET | `/categories`, `/warehouses` | Master |
| GET | `/stock` | Saldo stok (filter item/lokasi) |
| GET | `/alerts` | Peringatan stok & kedaluwarsa |
| GET | `/requests` | Daftar permintaan |
| POST | `/requests` | Buat permintaan |

Contoh:
```bash
curl -H "X-API-Key: $MEDVORA_API_KEY" http://127.0.0.1:5000/api/inventory/items
curl -X POST -H "X-API-Key: $MEDVORA_API_KEY" -H "Content-Type: application/json" \
  -d '{"department_code":"ICU","priority":"Normal","submit":true,"items":[{"item_code":"BRG-0001","quantity":4}]}' \
  http://127.0.0.1:5000/api/inventory/requests
```
Kesalahan validasi → HTTP 422 dengan `details` per field. Unit hanya dapat membuat permintaan untuk unitnya sendiri; peran hanya-lihat mendapat 403.
Catatan: path lengkap & parameter filter dapat dilihat di `inventory/api/views.py`.
