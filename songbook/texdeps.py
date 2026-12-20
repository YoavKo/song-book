"""LaTeX dependencies, the way uv handles the Python ones.

    pyproject.toml [tool.songbook.tex] packages   the TeX Live packages the build needs  (like [project] dependencies)
    pyproject.toml [tool.songbook.tex] fonts      system fonts the build needs
    .texmf/                                       project-local package tree, TEXMFHOME  (like .venv)
    tex.lock                                      revisions that were installed          (like uv.lock)

Commands (uv run python -m songbook.texdeps ...):
    check     verify XeLaTeX, tlmgr, the packages and the fonts; print what is missing and
              the Ubuntu commands that fix it; exit status 1 if anything is missing
    sync      install the missing packages into .texmf, then write tex.lock     (like uv sync)
    upgrade   update the packages in .texmf to the latest TeX Live revision, then write tex.lock
    lock      write tex.lock from what is installed now

The build (prototype/build_proto.py) runs the check first and installs missing packages
itself. A package counts as installed when the main TeX Live (e.g. ~/.TinyTeX) or .texmf
has it. The XeTeX engine and the fonts cannot go in .texmf. tlmgr always installs the
current revision, so tex.lock records revisions and `sync` warns when they differ.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TREE = ROOT / ".texmf"
LOCK = ROOT / "tex.lock"

INSTALL_TINYTEX = """\
  Install TinyTeX (a small TeX Live, in ~/.TinyTeX, no root needed) on Ubuntu:
    sudo apt install wget perl fontconfig
    wget -qO- "https://yihui.org/tinytex/install-bin-unix.sh" | sh
  Then open a new terminal (TinyTeX puts xelatex and tlmgr in ~/.local/bin or ~/bin)
  and run the build again: it installs the LaTeX packages it needs into .texmf."""


class SetupError(Exception):
    """Something the build needs is missing; the message says how to install it."""


def _config() -> dict:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf8"))
    return data.get("tool", {}).get("songbook", {}).get("tex", {})


def wanted() -> list[str]:
    return list(_config().get("packages", []))


def _read_tlpobjs(text: str) -> dict[str, int]:
    """{package: revision} from tlpdb / tlpobj text (architecture-specific .ARCH entries skipped)."""
    out, name = {}, None
    for line in text.splitlines():
        if line.startswith("name "):
            name = line[5:].strip()
        elif line.startswith("revision ") and name and "." not in name:
            out[name] = int(line.split()[1])
    return out


def _main_tlpdb() -> Path | None:
    """The TeX Live package database of the TeX Live that xelatex belongs to."""
    if not shutil.which("kpsewhich"):
        return None
    r = subprocess.run(["kpsewhich", "-var-value", "SELFAUTOPARENT"], capture_output=True, text=True)
    p = Path(r.stdout.strip()) / "tlpkg" / "texlive.tlpdb"
    return p if r.returncode == 0 and p.is_file() else None


def installed() -> dict[str, tuple[int, str]]:
    """{package: (revision, "project" | "main")}; the project tree wins."""
    out = {}
    main = _main_tlpdb()
    if main:
        out.update({n: (r, "main") for n, r in _read_tlpobjs(main.read_text(encoding="utf8", errors="replace")).items()})
    for p in sorted((TREE / "tlpkg" / "tlpobj").glob("*.tlpobj")):
        out.update({n: (r, "project") for n, r in _read_tlpobjs(p.read_text(encoding="utf8", errors="replace")).items()})
    return out


def missing() -> list[str]:
    have = installed()
    return [p for p in wanted() if p not in have]


def missing_fonts() -> list[str]:
    fonts = list(_config().get("fonts", []))
    if not fonts or not shutil.which("fc-list"):
        return fonts if fonts else []
    have = subprocess.run(["fc-list", ":", "family"], capture_output=True, text=True).stdout
    families = {f.strip() for line in have.splitlines() for f in line.split(",")}
    return [f for f in fonts if f not in families]


def problems() -> list[str]:
    """What is missing for a build that cannot be fixed by installing packages into .texmf,
    each with the commands that fix it (Ubuntu)."""
    out = []
    xelatex, tlmgr = shutil.which("xelatex"), shutil.which("tlmgr")
    if not xelatex and not tlmgr:
        out.append("XeLaTeX is not installed (no xelatex or tlmgr on the PATH).\n" + INSTALL_TINYTEX)
    elif not xelatex:
        out.append(f"tlmgr is installed ({tlmgr}) but XeLaTeX is not. Install it:\n"
                   "    tlmgr install xetex")
    elif not _main_tlpdb():
        out.append(f"XeLaTeX at {xelatex} has no TeX Live package database (Ubuntu's texlive-*\n"
                   "  apt packages have none), so the LaTeX packages cannot be checked or installed.\n"
                   + INSTALL_TINYTEX + "\n  (~/.local/bin comes before /usr/bin on the PATH, so TinyTeX's xelatex is used.)")
    elif missing() and not tlmgr:
        out.append("LaTeX packages are missing (" + " ".join(missing()) + ") and tlmgr is not on the\n"
                   f"  PATH to install them. tlmgr comes with TeX Live, next to {xelatex}.")
    fonts = missing_fonts()
    if fonts and not shutil.which("fc-list"):
        out.append("fontconfig (fc-list) is not installed; XeLaTeX finds system fonts with it:\n"
                   "    sudo apt install fontconfig fonts-freefont-ttf")
    elif fonts:
        out.append("Fonts missing: " + ", ".join(fonts) + ". Install them:\n"
                   "    sudo apt install fonts-freefont-ttf")
    return out


def _tlmgr(*args: str) -> None:
    if not (TREE / "tlpkg" / "texlive.tlpdb").is_file():
        subprocess.run(["tlmgr", "init-usertree", "--usertree", str(TREE)], check=True)
    # tlmgr can exit non-zero after a successful install: in user mode `updmap-user` refuses
    # to update font maps (musixtex-fonts has some), which XeTeX does not need. Callers
    # check the result themselves.
    subprocess.run(["tlmgr", "--usermode", "--usertree", str(TREE), *args])


def write_lock() -> None:
    have = installed()
    release = ""
    main = _main_tlpdb()
    if main and (main.parent.parent / "release-texlive.txt").is_file():
        release = (main.parent.parent / "release-texlive.txt").read_text().splitlines()[0]
    lines = ["# Written by `python -m songbook.texdeps`; do not edit. TeX Live package revisions",
             "# used for the build (tree: project = .texmf, main = the TeX Live installation).",
             f'texlive = "{release}"', "", "[packages]"]
    for p in sorted(wanted()):
        if p in have:
            rev, tree = have[p]
            lines.append(f'{p} = {{ revision = {rev}, tree = "{tree}" }}')
    LOCK.write_text("\n".join(lines) + "\n", encoding="utf8")


def _lock_drift() -> list[str]:
    if not LOCK.is_file():
        return []
    locked = tomllib.loads(LOCK.read_text(encoding="utf8")).get("packages", {})
    have = installed()
    return [f"{p}: locked r{v['revision']}, installed r{have[p][0]}"
            for p, v in sorted(locked.items()) if p in have and have[p][0] != v["revision"]]


def sync() -> None:
    """Install missing packages into .texmf. Raises SetupError when that is not possible."""
    errs = problems()
    if errs:
        raise SetupError("\n\n".join(errs))
    need = missing()
    if need:
        print("installing LaTeX packages into .texmf:", " ".join(need), flush=True)
        _tlmgr("install", *need)
        still = missing()
        if still:
            raise SetupError("tlmgr could not install: " + " ".join(still) + "\n"
                             "  Check the internet connection and the tlmgr messages above, then try:\n"
                             "    tlmgr update --self\n"
                             "    uv run python -m songbook.texdeps sync")
    elif LOCK.is_file():
        for d in _lock_drift():
            print("warning: tex.lock differs:", d)
        return
    write_lock()


def ensure() -> None:
    """For the build: verify the setup and install missing packages (like `uv run` syncing
    the environment). Exits with the problem and how to fix it."""
    try:
        if problems() or missing():
            sync()
    except SetupError as e:
        sys.exit("Cannot build the PDF:\n\n" + str(e) + "\n\nSee \"Setup\" in README.md.")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    try:
        if cmd == "check":
            errs = problems()
            need = missing()
            for e in errs:
                print("problem:", e, "\n")
            if _main_tlpdb():           # without the database every package looks missing
                print("LaTeX packages missing:", " ".join(need) if need else "none")
            for d in _lock_drift():
                print("tex.lock differs:", d)
            if need and not errs:
                print("install them with: uv run python -m songbook.texdeps sync")
            sys.exit(1 if errs or need else 0)
        elif cmd == "sync":
            sync()
            print("LaTeX packages up to date")
        elif cmd in ("upgrade", "lock"):
            if cmd == "upgrade":
                errs = problems()
                if errs:
                    raise SetupError("\n\n".join(errs))
                _tlmgr("update", "--all")
            write_lock()
        else:
            sys.exit(__doc__)
    except SetupError as e:
        sys.exit("Error:\n\n" + str(e))
