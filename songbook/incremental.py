"""Incremental builds: reuse the pages of an earlier PDF for songs that did not change.

Every build writes a song list next to its PDF (proto.csv / slides.csv): one row per song
with its file name, a hash of its content, the build hash, its page in the PDF and its
printed page number. Given the old PDF and that list (`--base old.pdf`), a build typesets
only the songs that were added or changed, and puts the new PDF together from those pages
and the unchanged pages of the old one. Removed songs drop out.

A song's old page is reused only when its content hash, the build hash (the layout code, the
LaTeX package versions and the build options) and its printed page number are the same.
This works because every song is exactly one page (book) or one slide (slides).
"""
from __future__ import annotations

import csv
import hashlib
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIELDS = ["file", "title", "hash", "build", "git", "printed_page", "pdf_page"]
_IMAGE_FIELDS = re.compile(r"^‏?\{\s*(image|image_desc|image desc|תמונה|תיאור[ _]תמונה)\s*:.*\}\s*$", re.M)


def song_hash(path: Path, image: Path | None = None, drop_image_fields: bool = False) -> str:
    """Hash of a song file (and of its slide image, if given). With drop_image_fields the
    {image...} lines do not count (the chord book does not show them)."""
    text = path.read_text(encoding="utf8")
    if drop_image_fields:
        text = _IMAGE_FIELDS.sub("", text)
    h = hashlib.sha256(text.encode("utf8"))
    if image is not None and image.is_file():
        h.update(image.read_bytes())
    return h.hexdigest()[:16]


def _h(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:8]


def build_hash(code: list[Path], options: dict) -> str:
    """What shapes every page, as three short hashes "code-tex-options": the layout code, the
    LaTeX package versions (tex.lock) and the build options. Kept apart so a stale base can
    be explained."""
    code_h = _h(b"".join(p.read_bytes() for p in sorted(code) if p.is_file()))
    lock = ROOT / "tex.lock"
    tex_h = _h(lock.read_bytes() if lock.is_file() else b"")
    return f"{code_h}-{tex_h}-{_h(repr(sorted(options.items())).encode())}"


def git_version(code: list[Path]) -> str:
    """The git commit of the code (short hash), "-dirty" when a code file has uncommitted
    changes; "" outside git."""
    try:
        rev = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True,
                             text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--", *map(str, code)], cwd=ROOT,
                               capture_output=True, text=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""
    return rev + ("-dirty" if dirty else "")


@dataclass
class Row:
    file: str
    title: str
    hash: str
    build: str
    git: str
    printed_page: str
    pdf_page: int          # 1-based


def read_list(path: Path) -> dict[str, Row]:
    with open(path, newline="", encoding="utf8") as f:
        return {r["file"]: Row(r["file"], r["title"], r["hash"], r["build"], r.get("git") or "",
                               r["printed_page"], int(r["pdf_page"])) for r in csv.DictReader(f)}


def write_list(path: Path, rows: list[Row]) -> None:
    with open(path, "w", newline="", encoding="utf8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow(r.__dict__)


def base_list_for(base_pdf: Path, base_list: Path | None) -> Path:
    return base_list or base_pdf.with_suffix(".csv")


def plan(new_rows: list[Row], old: dict[str, Row]) -> dict[int, int]:
    """{index in new_rows: old pdf page} for the songs whose old page can be reused. Prints
    what will be typeset and why; stale pages (built by other code, LaTeX packages or
    options) as an error message."""
    keep, why = {}, {}
    stale: dict[str, set[str]] = {}
    for i, r in enumerate(new_rows):
        o = old.get(r.file)
        if o is None:
            why[i] = "added"
        elif o.build != r.build:
            why[i] = "stale"
            parts_old, parts_new = (o.build.split("-") + ["", "", ""])[:3], r.build.split("-")
            for name, a, b in zip(("layout code", "LaTeX packages", "build options"), parts_old, parts_new):
                if a != b:
                    stale.setdefault(name, set()).add(o.git or "?")
        elif o.hash != r.hash:
            why[i] = "changed"
        elif o.printed_page != r.printed_page:
            why[i] = f"page {o.printed_page} -> {r.printed_page}"
        else:
            keep[i] = o.pdf_page
    removed = [f for f in old if f not in {r.file for r in new_rows}]
    if stale:
        now = new_rows[0].git or "?"
        causes = "; ".join(f"{name} changed" + (f" (base built with git {', '.join(sorted(g))}, now {now})"
                                                 if name == "layout code" else "")
                           for name, g in stale.items())
        print(f"error: {sum(1 for w in why.values() if w == 'stale')} pages of the base PDF are stale: "
              f"{causes}. Typesetting them again.", file=sys.stderr)
    counts: dict[str, int] = {}
    for w in why.values():
        counts[w if not w.startswith("page") else "page number moved"] = counts.get(
            w if not w.startswith("page") else "page number moved", 0) + 1
    detail = ", ".join(f"{n} {w}" for w, n in counts.items())
    print(f"base: {len(keep)} pages reused, {len(why)} to typeset" + (f" ({detail})" if detail else "")
          + f", {len(removed)} removed")
    for i, w in sorted(why.items()):
        if w in ("added", "changed"):
            print(f"  {w}: {new_rows[i].file}")
    for f in removed:
        print(f"  removed: {f}")
    return keep


def assemble(out_pdf: Path, front: tuple[Path, int] | None, pieces: list[tuple[Path, int]],
             outline: list[tuple[str, int]] | None = None) -> None:
    """Write out_pdf from pages of other PDFs: first the `front` PDF's first N pages (e.g.
    the index), then `pieces`, each (pdf, 1-based page). `outline`: bookmarks (title, page
    in out_pdf, 1-based). Written to a temporary file first, since a source may be out_pdf."""
    from pypdf import PdfReader, PdfWriter
    readers: dict[Path, PdfReader] = {}

    def reader(p: Path) -> PdfReader:
        if p not in readers:
            readers[p] = PdfReader(p)
        return readers[p]

    w = PdfWriter()
    if front:
        for i in range(front[1]):
            w.add_page(reader(front[0]).pages[i])
    for pdf, page in pieces:
        w.add_page(reader(pdf).pages[page - 1])
    for title, page in outline or []:
        w.add_outline_item(title, page - 1)
    tmp = out_pdf.with_name(out_pdf.name + ".tmp")
    with open(tmp, "wb") as f:
        w.write(f)
    os.replace(tmp, out_pdf)


def page_count(pdf: Path) -> int:
    from pypdf import PdfReader
    return len(PdfReader(pdf).pages)
