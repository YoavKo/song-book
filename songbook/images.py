"""Slide images: generate them with a local model, review them, approve them.

    uv run --group images python -m songbook.images generate SONGS_DIR [NUMBERS...] [--redo] [--steps N]
    uv run --group images python -m songbook.images review   SONGS_DIR
    uv run --group images python -m songbook.images approve  SONGS_DIR NUMBERS... | all
    uv run --group images python -m songbook.images reject   SONGS_DIR NUMBERS...

A song gets an image from its {image_desc: ...} field (an English description of the
scene). `generate` writes a candidate to SONGS_DIR/images/candidates/; `review` writes and
opens a page with all candidates; `approve` moves a candidate to SONGS_DIR/images/ and
writes {image: images/<name>.png} into the song file (only approved images reach the
slides; the chord book never shows them); `reject` deletes a candidate, so the next
`generate` makes a new one (with a new random seed). NUMBERS are song numbers (the number
at the start of the file name), e.g. 1 2 17, or ranges like 1-10.

The model is SD-Turbo (stabilityai/sd-turbo, downloaded from Hugging Face on first use,
about 2.5 GB) running on the CPU.
"""
from __future__ import annotations

import html
import random
import re
import sys
import time
from pathlib import Path

from .parser import SONG_SUFFIXES, parse_file

MODEL = "stabilityai/sd-turbo"
WIDTH, HEIGHT = 768, 432            # 16:9, like the slides
STEPS = 2
# appended to every description, so the images look like one set
STYLE = ("soft painterly illustration, warm muted colors, gentle light, calm composition, "
         "no text, no letters, no words")


def song_files(songs_dir: Path) -> list[Path]:
    return sorted(p for p in songs_dir.iterdir() if p.suffix.lower() in SONG_SUFFIXES)


def song_key(path: Path) -> str:
    """Image file name stem: the song number (001) or, without one, the file stem."""
    m = re.match(r"(\d+)", path.name)
    return m.group(1) if m else path.stem


def song_number(path: Path) -> int | None:
    m = re.match(r"(\d+)", path.name)
    return int(m.group(1)) if m else None


def parse_numbers(args: list[str]) -> set[int]:
    out = set()
    for a in args:
        if "-" in a:
            lo, hi = a.split("-", 1)
            out.update(range(int(lo), int(hi) + 1))
        else:
            out.add(int(a))
    return out


def select(songs_dir: Path, args: list[str]) -> list[Path]:
    files = song_files(songs_dir)
    if not args or args == ["all"]:
        return files
    want = parse_numbers(args)
    return [f for f in files if song_number(f) in want]


def candidate(songs_dir: Path, f: Path) -> Path:
    return songs_dir / "images" / "candidates" / f"{song_key(f)}.png"


def generate(songs_dir: Path, args: list[str], redo: bool, steps: int) -> None:
    todo = []
    for f in select(songs_dir, args):
        song = parse_file(f)
        if not song.meta.get("image_desc"):
            continue
        if song.meta.get("image") and not redo:
            continue                          # already approved
        if candidate(songs_dir, f).exists() and not redo:
            continue                          # waiting for review
        todo.append((f, song))
    if not todo:
        print("nothing to generate (no {image_desc}, or already generated / approved; --redo to redo)")
        return
    import torch
    from diffusers import AutoPipelineForText2Image
    print(f"loading {MODEL} ...", flush=True)
    pipe = AutoPipelineForText2Image.from_pretrained(MODEL, torch_dtype=torch.float32)
    pipe.set_progress_bar_config(disable=True)
    try:
        from tqdm import tqdm
        bar = tqdm(todo, unit="image")
    except ImportError:
        bar = todo
    for f, song in bar:
        seed = random.randrange(2**31)
        prompt = f"{song.meta['image_desc']}, {STYLE}"
        t = time.time()
        image = pipe(prompt=prompt, num_inference_steps=steps, guidance_scale=0.0,
                     width=WIDTH, height=HEIGHT, generator=torch.Generator().manual_seed(seed)).images[0]
        out = candidate(songs_dir, f)
        out.parent.mkdir(parents=True, exist_ok=True)
        image.save(out)
        if bar is todo:
            print(f"{out.name}: {time.time() - t:.1f}s")
    print(f"done: review with  uv run --group images python -m songbook.images review {songs_dir}")


def review(songs_dir: Path) -> None:
    cand_dir = songs_dir / "images" / "candidates"
    rows = []
    for f in song_files(songs_dir):
        c = candidate(songs_dir, f)
        if not c.exists():
            continue
        song = parse_file(f)
        rows.append(f"""<figure><img src="{html.escape(c.name)}" loading="lazy">
<figcaption><b>{song_number(f) or ''}</b> <span dir="rtl">{html.escape(song.title)}</span><br>
<small>{html.escape(song.meta.get('image_desc', ''))}</small></figcaption></figure>""")
    if not rows:
        print("no candidates to review")
        return
    page = cand_dir / "review.html"
    page.write_text("""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Slide images to review</title>
<style>body{font-family:sans-serif;background:#14161c;color:#eee;margin:24px}
main{display:grid;grid-template-columns:repeat(auto-fill,minmax(380px,1fr));gap:20px}
img{width:100%;border-radius:6px}figure{margin:0}small{color:#aaa}</style></head><body>
<h1>Slide images to review</h1>
<p>Approve: <code>uv run --group images python -m songbook.images approve SONGS_DIR 1 5 7</code>
(or <code>all</code>). Reject (a new one is made on the next <code>generate</code>):
<code>... reject SONGS_DIR 3</code></p><main>
""" + "\n".join(rows) + "\n</main></body></html>\n", encoding="utf8")
    print(f"{len(rows)} candidates: {page}")
    import subprocess
    subprocess.Popen(["xdg-open", str(page)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


_HEADER_LINE = re.compile(r"^‏?\s*(\{.*\}|#.*)\s*$")
_FIELD_NAMES = {"image": ("image", "תמונה"), "image_desc": ("image_desc", "image desc", "תיאור תמונה", "תיאור_תמונה")}


def set_field(f: Path, field: str, value: str) -> None:
    """Write {field: value} into a song file: replace the field's line if there is one, else
    add it at the end of the header (the directives and # lines at the top of the file)."""
    names = "|".join(re.escape(n) for n in _FIELD_NAMES[field])
    own = re.compile(r"^‏?\{\s*(" + names + r")\s*:.*\}\s*$")
    lines = f.read_text(encoding="utf8").split("\n")
    new = f"{{{field}: {value}}}"
    for i, line in enumerate(lines):
        if own.match(line):
            lines[i] = new
            break
    else:
        end = 0
        while end < len(lines) and _HEADER_LINE.match(lines[end]):
            end += 1
        lines.insert(end, new)
    f.write_text("\n".join(lines), encoding="utf8")


def approve(songs_dir: Path, args: list[str]) -> None:
    n = 0
    for f in select(songs_dir, args):
        c = candidate(songs_dir, f)
        if not c.exists():
            continue
        final = songs_dir / "images" / c.name
        c.replace(final)
        set_field(f, "image", f"images/{final.name}")
        n += 1
        print(f"approved {f.name} -> images/{final.name}")
    print(f"{n} approved")


def reject(songs_dir: Path, args: list[str]) -> None:
    for f in select(songs_dir, args):
        c = candidate(songs_dir, f)
        if c.exists():
            c.unlink()
            print(f"rejected {c.name}")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Generate, review and approve slide images")
    ap.add_argument("command", choices=("generate", "review", "approve", "reject"))
    ap.add_argument("songs_dir")
    ap.add_argument("numbers", nargs="*", help="song numbers or ranges (1 5 10-20), or all")
    ap.add_argument("--redo", action="store_true", help="generate again even if a candidate or an approved image exists")
    ap.add_argument("--steps", type=int, default=STEPS, help=f"model steps per image (default {STEPS})")
    a = ap.parse_args()
    d = Path(a.songs_dir)
    if a.command in ("approve", "reject") and not a.numbers:
        sys.exit(f"{a.command}: give song numbers (or all)")
    {"generate": lambda: generate(d, a.numbers, a.redo, a.steps), "review": lambda: review(d),
     "approve": lambda: approve(d, a.numbers), "reject": lambda: reject(d, a.numbers)}[a.command]()
