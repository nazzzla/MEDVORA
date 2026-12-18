# Penggunaan GitHub

GitHub dipakai untuk version control, cadangan kode, dan kolaborasi pengembangan MEDVORA.

1. Buat repo kosong di GitHub.
2. `git init && git add . && git commit -m "MEDVORA"`
3. `git branch -M main && git remote add origin <URL> && git push -u origin main`
4. Periksa `git status` sebelum commit: `.env`, `instance/*.db`, dan kunci/secret apa pun tidak boleh ikut (sudah di `.gitignore`).
5. Kerja berdua: satu branch per fitur (`git checkout -b fitur-x`), gabungkan lewat pull request, jalankan `pytest` sebelum merge.
