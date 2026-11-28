#!/usr/bin/env python3
"""Scan pdfs/, ekstrak metadata + thumbnail + cuplikan teks, tulis library.json.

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


def added_date(pdf: Path) -> str:
    """Tanggal file pertama kali di-commit (git). Fallback ke mtime file."""
    try:
        r = subprocess.run(
            ["git", "log", "--diff-filter=A", "--format=%cs", "--", str(pdf)],
            capture_output=True, text=True, timeout=20,
        )
        lines = [x for x in r.stdout.split() if x]
        if lines:
            return lines[-1]  # commit paling awal
    except Exception:
        pass
    return datetime.fromtimestamp(pdf.stat().st_mtime, timezone.utc).strftime("%Y-%m-%d")


def snippet(reader: PdfReader, limit: int = 220) -> str:
    """Cuplikan prosa dari 3 halaman pertama (baris pendek = judul/nomor halaman, dibuang)."""
    keep = []
    for page in reader.pages[:3]:
        try:
            text = page.extract_text() or ""
        except Exception:
            continue
        for line in text.splitlines():
            line = re.sub(r"\s+", " ", line).strip()
            if len(line) >= 40:
                keep.append(line)
        if sum(len(x) for x in keep) >= limit:
            break
    s = " ".join(keep).strip()
    if len(s) < 40:
        return ""
    return s[:limit].rsplit(" ", 1)[0] + "…" if len(s) > limit else s


books = []
for pdf in sorted(src.rglob("*.pdf"), key=lambda p: str(p).lower()):
    rel = pdf.relative_to(src)
    # semua subfolder = jalur kategori bertingkat ("Umum" kalau PDF ada di root)
    cat_path = [pretty(x) for x in rel.parts[:-1]] or ["Umum"]
    title, author, pages, desc = pretty(pdf.stem), "", 0, ""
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
        desc = snippet(reader)
    except Exception as e:
        print(f"[warn] metadata gagal: {rel} ({e})", file=sys.stderr)

    slug = re.sub(r"[^a-z0-9]+", "-", str(rel.with_suffix("")).lower()).strip("-") or "buku"
    has_thumb = thumb(pdf, thumbs / f"{slug}.jpg")
    books.append({
        "title": title,
        "author": author,
        "category": cat_path[0],
        "path": cat_path,
        "desc": desc,
        "pages": pages,
        "size": pdf.stat().st_size,
        "added": added_date(pdf),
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
