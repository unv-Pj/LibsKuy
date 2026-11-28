# Library PDF (GitHub Pages)

Upload PDF ke folder `pdfs/` → web library otomatis ter-update.

## Pemakaian
- Taruh PDF di `pdfs/`. **Subfolder = kategori** (contoh: `pdfs/file/file.pdf` → kategori "file"). PDF di root masuk "Umum".
- Upload lewat web: repo → `pdfs/` → **Add file → Upload files** → Commit. Selesai.
- Judul diambil dari metadata PDF; kalau kosong, dari nama file.
- Ganti judul situs: edit `SITE_TITLE` di `site/index.html`.

## Batasan
- Maks 100 MB per file (GitHub), repo ideal < 1 GB.
- Semua file publik, siapa pun yang punya link bisa download.
- PDF hasil scan tetap muncul, tapi tidak bisa dicari isinya (cuma judul/penulis/kategori).
