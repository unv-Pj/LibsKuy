#!/usr/bin/env python3
"""Scan pdfs/, ekstrak metadata + thumbnail halaman 1, tulis library.json.

Pemakaian: python scripts/build_library.py <folder_pdf> <folder_output>
Butuh: pypdf (pip) dan pdftoppm (poppler-utils, sudah ada di runner GitHub).
"""
import json, re, subprocess, sys, tempfile, shutil
from pathlib import Path
from datetime import datetime, timezone
from pypdf import PdfReader

src = Path(sys.argv[1] if len(sys.argv) > 1 else "pdfs")
out = Path(sys.argv[2] if len(sys.argv) > 2 else "_site")
thumbs = out / "thumbs"
thumbs.mkdir(parents=True, exist_ok=True)


def pretty(name: str) -> str:
    name = re.sub(r"[_\-.]+", " ", name).strip()
    return re.sub(r"\s+", " ", name)


def thumb(pdf: Path, dest: Path) -> bool:
    with tempfile.TemporaryDirectory() as tmp:
        prefix = Path(tmp) / "p"
        r = subprocess.run(
            ["pdftoppm", "-jpeg", "-jpegopt", "quality=75", "-f", "1", "-l", "1",
             "-scale-to-x", "360", "-scale-to-y", "-1", str(pdf), str(prefix)],
            capture_output=True,
        )
        files = sorted(Path(tmp).glob("p*.jpg"))
        if r.returncode != 0 or not files:
            return False
        shutil.copy(files[0], dest)
        return True


books = []
for pdf in sorted(src.rglob("*.pdf"), key=lambda p: str(p).lower()):
    rel = pdf.relative_to(src)
    # subfolder pertama = kategori ("Umum" kalau PDF ada di root)
    category = pretty(rel.parts[0]) if len(rel.parts) > 1 else "Umum"
    title, author, pages = pretty(pdf.stem), "", 0
    try:
        reader = PdfReader(str(pdf))
        pages = len(reader.pages)
        meta = reader.metadata or {}
        t = (meta.get("/Title") or "").strip()
        # pakai metadata hanya kalau kelihatan masuk akal
        if len(t) > 3 and not t.lower().endswith((".doc", ".docx", ".indd", ".tex")) \
                and "untitled" not in t.lower():
            title = t
        author = (meta.get("/Author") or "").strip()
        if author.lower() in ("anonymous", "unknown", "admin", "user", "author"):
            author = ""
    except Exception as e:
        print(f"[warn] metadata gagal: {rel} ({e})", file=sys.stderr)

    slug = re.sub(r"[^a-z0-9]+", "-", str(rel.with_suffix("")).lower()).strip("-") or "buku"
    has_thumb = thumb(pdf, thumbs / f"{slug}.jpg")
    st = pdf.stat()
    books.append({
        "title": title,
        "author": author,
        "category": category,
        "pages": pages,
        "size": st.st_size,
        "added": datetime.fromtimestamp(st.st_mtime, timezone.utc).strftime("%Y-%m-%d"),
        "file": "pdfs/" + rel.as_posix(),
        "thumb": f"thumbs/{slug}.jpg" if has_thumb else None,
    })
    print(f"[ok] {rel}  ({pages} hal)")

(out / "library.json").write_text(
    json.dumps({"generated": datetime.now(timezone.utc).isoformat(), "books": books},
               ensure_ascii=False, indent=1),
    encoding="utf-8",
)
print(f"Selesai: {len(books)} buku -> {out/'library.json'}")
