"""Crop docs/figures/dashboard.png into page-sized panels for the report and the presentation."""
from pathlib import Path

from PIL import Image

FIG = Path(__file__).resolve().parents[1] / "docs" / "figures"
img = Image.open(FIG / "dashboard.png")
w, h = img.size
img.crop((0, 0, w, min(h, 700))).save(FIG / "dashboard_top.png")          # filters, KPIs, distributions
img.crop((0, 690, w, min(h, 1330))).save(FIG / "dashboard_middle.png")    # enrichment + family chart (top)
print(img.size)
