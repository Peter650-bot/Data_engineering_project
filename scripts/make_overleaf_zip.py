"""Package the report and slides as one Overleaf project: dist/overleaf_project.zip.

The repository keeps the .tex files in docs/report and docs/slides with paths like
../figures/. Overleaf is simpler with a flat project, so this script copies the files
into the layout below and rewrites those paths. Run it after make_report_numbers.py.

    report.tex  slides.tex  numbers.tex  ai_disclosure.tex  README.txt
    figures/    (the charts and dashboard screenshot used by the documents)
    diagrams/   (architecture and star schema)

    python scripts/make_overleaf_zip.py
"""
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
OUT = ROOT / "dist" / "overleaf_project.zip"

README = """Overleaf project: report and slides for the DSC 620 final project.

1. Overleaf > New Project > Upload Project > choose this zip.
2. Compiler: pdfLaTeX (Menu > Settings > Compiler).
3. Report: Menu > Main document > report.tex, then Recompile, then download the PDF.
4. Slides: Menu > Main document > slides.tex, then Recompile, then download the PDF.

numbers.tex is generated from the pipeline's last run (scripts/make_report_numbers.py):
do not edit it here; regenerate it and rebuild this zip instead.
Before submitting, finish the part marked [To complete:] in ai_disclosure.tex.
"""


def flatten(tex: str) -> str:
    tex = tex.replace(r"\graphicspath{{../figures/}{../diagrams/}}", r"\graphicspath{{figures/}{diagrams/}}")
    tex = tex.replace(r"\input{../report/numbers.tex}", r"\input{numbers.tex}")
    # comments that describe the repository layout do not apply to the flat project
    return "".join(line for line in tex.splitlines(keepends=True)
                   if not (line.lstrip().startswith("%") and "../" in line))


def main():
    sources = {"report.tex": DOCS / "report" / "report.tex", "slides.tex": DOCS / "slides" / "slides.tex",
               "numbers.tex": DOCS / "report" / "numbers.tex",
               "ai_disclosure.tex": DOCS / "report" / "ai_disclosure.tex"}
    texts = {name: flatten(path.read_text(encoding="utf-8")) for name, path in sources.items()}
    leftovers = [n for n, t in texts.items() if "../" in t]
    if leftovers:
        sys.exit(f"relative paths left in {leftovers}: update flatten()")

    images = sorted({m for t in texts.values()
                     for m in re.findall(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", t)})
    files = {}
    for img in images:
        hits = [d / img for d in (DOCS / "figures", DOCS / "diagrams") if (d / img).exists()]
        if not hits:
            sys.exit(f"image not found: {img}")
        files[f"{hits[0].parent.name}/{img}"] = hits[0]

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in texts.items():
            z.writestr(name, text)
        z.writestr("README.txt", README)
        for arc, path in files.items():
            z.write(path, arc)
    print(f"wrote {OUT.relative_to(ROOT)}")
    with zipfile.ZipFile(OUT) as z:
        for info in z.infolist():
            print(f"  {info.filename:32s} {info.file_size:>9,d} bytes")


if __name__ == "__main__":
    main()
