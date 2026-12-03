#!/usr/bin/env python3
"""Scan pdfs/ -> library.json (+ thumbnail PDF, + referensi dari file .bib).

Pemakaian: python scripts/build_library.py <folder_sumber> <folder_output>
Butuh: pypdf (pip) dan pdftoppm (poppler-utils, sudah ada di runner GitHub).

Jenis file:
  .pdf -> buku (judul, penulis, thumbnail, cuplikan teks)
  .bib -> koleksi referensi: tiap entri BibTeX masuk refs/<nama>.json,
          di library.json cuma satu item koleksi (UI buka tampilan khusus).
Ekstensi tidak peka huruf besar/kecil (.PDF juga terbaca).
"""
import json, re, subprocess, sys, tempfile, shutil
from pathlib import Path
from datetime import datetime, timezone
from pypdf import PdfReader

src = Path(sys.argv[1] if len(sys.argv) > 1 else "pdfs")
out = Path(sys.argv[2] if len(sys.argv) > 2 else "_site")
thumbs = out / "thumbs"
refs_dir = out / "refs"
thumbs.mkdir(parents=True, exist_ok=True)
refs_dir.mkdir(parents=True, exist_ok=True)


def pretty(name: str) -> str:
    name = re.sub(r"[_\-.]+", " ", name).strip()
    return re.sub(r"\s+", " ", name)


def fmt_id(n: int) -> str:
    return f"{n:,}".replace(",", ".")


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


def added_date(path: Path) -> str:
    """Tanggal file pertama kali di-commit (git). Fallback ke mtime file."""
    try:
        r = subprocess.run(
            ["git", "log", "--diff-filter=A", "--format=%cs", "--", str(path)],
            capture_output=True, text=True, timeout=20,
        )
        lines = [x for x in r.stdout.split() if x]
        if lines:
            return lines[-1]  # commit paling awal
    except Exception:
        pass
    return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).strftime("%Y-%m-%d")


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


# ---------------------------------------------------------------- BibTeX ----
_BRACE = re.compile(r"[{}]")
_ENTRY = re.compile(r"@(\w+)\s*\{")
_FIELD = re.compile(r"\s*,?\s*([A-Za-z][\w-]*)\s*=\s*")


def _match_brace(s: str, i: int) -> int:
    """s[i] == '{'. Kembalikan indeks SETELAH '}' pasangannya (atau len(s))."""
    depth = 0
    for m in _BRACE.finditer(s, i):
        k = m.start()
        if k > 0 and s[k - 1] == "\\":
            continue
        depth += 1 if m.group() == "{" else -1
        if depth == 0:
            return k + 1
    return len(s)


def _clean(v: str) -> str:
    v = _BRACE.sub("", v)
    for a, b in (("\\&", "&"), ("\\_", "_"), ("\\%", "%"), ("\\#", "#"), ("\\$", "$")):
        v = v.replace(a, b)
    return re.sub(r"\s+", " ", v).strip()


def _fields(body: str) -> dict:
    out_f, p, n = {}, 0, len(body)
    while p < n:
        m = _FIELD.match(body, p)
        if not m:
            break
        name, p = m.group(1).lower(), m.end()
        if p >= n:
            break
        if body[p] == "{":
            e = _match_brace(body, p)
            val = body[p + 1:e - 1]
            p = e
        elif body[p] == '"':
            e = p + 1
            while e < n and not (body[e] == '"' and body[e - 1] != "\\"):
                e += 1
            val = body[p + 1:e]
            p = e + 1
        else:
            e = p
            while e < n and body[e] not in ",}":
                e += 1
            val = body[p:e]
            p = e
        out_f[name] = _clean(val)
    return out_f


def parse_bib(text: str):
    """Hasilkan baris ringkas: [judul, penulis, tanggal, organisasi, url, tipe, bahasa]."""
    rows, i = [], 0
    while True:
        m = _ENTRY.search(text, i)
        if not m:
            break
        etype = m.group(1).lower()
        brace_at = m.end() - 1
        end = _match_brace(text, brace_at)
        i = end
        if etype in ("comment", "string", "preamble"):
            continue
        inner = text[m.end():end - 1]
        comma = inner.find(",")
        if comma < 0:
            continue
        f = _fields(inner[comma + 1:])
        title = f.get("title", "")
        url = f.get("url", "")
        if not title and not url:
            continue
        author = re.sub(r"\s+and\s+", ", ", f.get("author", ""))
        date = f.get("date") or f.get("year", "")
        org = f.get("organization") or f.get("institution") or f.get("publisher") \
            or f.get("journal") or f.get("booktitle") or ""
        rows.append([title or url, author, date, org, url, etype, f.get("language", "")])
    return rows


# ---------------------------------------------------------------- main ------
books = []
files = sorted((p for p in src.rglob("*") if p.is_file() and p.suffix.lower() in (".pdf", ".bib")),
               key=lambda p: str(p).lower())
for f in files:
    rel = f.relative_to(src)
    # semua subfolder = jalur kategori bertingkat ("Umum" kalau file ada di root)
    cat_path = [pretty(x) for x in rel.parts[:-1]] or ["Umum"]
    slug = re.sub(r"[^a-z0-9]+", "-", str(rel.with_suffix("")).lower()).strip("-") or "buku"

    if f.suffix.lower() == ".bib":
        try:
            rows = parse_bib(f.read_text(encoding="utf-8", errors="replace"))
        except Exception as e:
            print(f"[warn] .bib gagal diparse: {rel} ({e})", file=sys.stderr)
            continue
        (refs_dir / f"{slug}.json").write_text(
            json.dumps({"cols": ["title", "author", "date", "org", "url", "type", "lang"], "rows": rows},
                       ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8")
        name = pretty(f.stem)
        books.append({
            "kind": "refs",
            "title": name[:1].upper() + name[1:] + " (referensi)",
            "author": "",
            "category": cat_path[0],
            "path": cat_path,
            "desc": f"Koleksi {fmt_id(len(rows))} referensi (BibTeX).",
            "pages": 0,
            "size": f.stat().st_size,
            "added": added_date(f),
            "file": "pdfs/" + rel.as_posix(),
            "thumb": None,
            "refs": f"refs/{slug}.json",
            "count": len(rows),
        })
        print(f"[ok] {rel}  ({len(rows)} referensi)")
        continue

    title, author, pages, desc = pretty(f.stem), "", 0, ""
    try:
        reader = PdfReader(str(f))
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

    has_thumb = thumb(f, thumbs / f"{slug}.jpg")
    books.append({
        "title": title,
        "author": author,
        "category": cat_path[0],
        "path": cat_path,
        "desc": desc,
        "pages": pages,
        "size": f.stat().st_size,
        "added": added_date(f),
        "file": "pdfs/" + rel.as_posix(),
        "thumb": f"thumbs/{slug}.jpg" if has_thumb else None,
    })
    print(f"[ok] {rel}  ({pages} hal)")

(out / "library.json").write_text(
    json.dumps({"generated": datetime.now(timezone.utc).isoformat(), "books": books},
               ensure_ascii=False, indent=1),
    encoding="utf-8",
)
# ringkasan kecil untuk badge README (shields.io dynamic badge)
pdf_items = [b for b in books if not b.get("refs")]
(out / "stats.json").write_text(json.dumps({
    "books": len(pdf_items),
    "refs": sum(b.get("count", 0) for b in books if b.get("refs")),
    "categories": len({b["path"][0] for b in books}),
    "size_mb": round(sum(b["size"] for b in books) / 1048576, 1),
    "updated": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
}), encoding="utf-8")
print(f"Selesai: {len(books)} item -> {out/'library.json'}")
