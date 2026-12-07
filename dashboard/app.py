"""Dash application: answers the question from the DuckDB warehouse.

Question: which residue properties (exposure, conservation, residue type)
distinguish cryptic-site residues from the others, and does it vary by
protein family?

    python dashboard/app.py            # then open http://127.0.0.1:8050

The app only reads the warehouse (read-only connection); run the pipeline first.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from dash import Dash, Input, Output, dash_table, dcc, html

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import config  # noqa: E402
from src.load.warehouse import connect  # noqa: E402

# ------------------------------------------------------------------ palette (validated, see docs)
CRYPTIC, OTHER = "#257de0", "#f47230"          # categorical slots 1-2
POS, NEG, MID = "#2370cd", "#ec4647", "#efefef"  # diverging blue <-> red, gray midpoint
TEXT, TEXT2, GRID, SURFACE = "#191919", "#666666", "#e6e6e6", "#ffffff"
FONT = "system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif"
ALL = "__all__"


# ------------------------------------------------------------------ data
def load_data(path: Path = config.WAREHOUSE_PATH):
    con = connect(path, read_only=True)
    residues = con.execute("""
        SELECT f.residue_key, f.is_cryptic, f.rel_exposure, f.exposure_class, f.conservation_score,
               p.protein_key, p.pdb_id, p.auth_chain,
               rt.code3, rt.code1, rt.name AS residue_name, rt.polarity,
               fa.superfamily_id, fa.superfamily_name, fa.class_name
        FROM fact_residue f
        JOIN dim_protein p USING (protein_key)
        JOIN dim_residue_type rt USING (residue_type_key)
        JOIN dim_family fa USING (family_key)
    """).df()
    quarantine = con.execute("""
        SELECT test_name, source_table, count(*) AS rows, any_value(reason) AS example_reason
        FROM audit.quarantine GROUP BY ALL ORDER BY rows DESC
    """).df()
    last_run = con.execute("""
        SELECT run_id, status, residues_entered, residues_loaded, residues_quarantined, finished_at_utc
        FROM audit.run_log WHERE status = 'success' ORDER BY finished_at_utc DESC LIMIT 1
    """).df()
    con.close()
    residues["group"] = np.where(residues["is_cryptic"], "Cryptic", "Other")
    residues["class_name"] = residues["class_name"].fillna("No CATH domain")
    # some CATH superfamilies have no name in the RCSB annotation (profiling finding)
    residues["superfamily_name"] = residues["superfamily_name"].fillna("unnamed superfamily")
    return residues, quarantine, last_run


def family_table(df: pd.DataFrame, min_proteins: int) -> pd.DataFrame:
    """Per family: proteins, residues and cryptic-minus-other differences (BR6).

    Exposure: difference of medians. Conservation: difference of MEANS, because the PDBe
    score is a small integer (mostly 0 or 1) and a median difference is almost always 0 or 1.
    """
    fam = df[df["superfamily_id"] != config.UNASSIGNED_FAMILY]
    rows = []
    for (sf, name), g in fam.groupby(["superfamily_id", "superfamily_name"], dropna=False):
        c, o = g[g["is_cryptic"]], g[~g["is_cryptic"]]
        n_prot = g["protein_key"].nunique()
        if n_prot < min_proteins or len(c) == 0 or len(o) == 0:
            continue
        rows.append({
            "superfamily_id": sf, "superfamily_name": name or sf,
            "n_proteins": n_prot, "n_proteins_with_cryptic": c["protein_key"].nunique(),
            "n_cryptic": len(c), "n_other": len(o),
            "d_exposure": round(c["rel_exposure"].median() - o["rel_exposure"].median(), 3),
            "d_conservation": round(c["conservation_score"].mean() - o["conservation_score"].mean(), 3),
            "mean_cons_cryptic": round(c["conservation_score"].mean(), 2),
            "mean_cons_other": round(o["conservation_score"].mean(), 2),
        })
    cols = ["superfamily_id", "superfamily_name", "n_proteins", "n_proteins_with_cryptic", "n_cryptic",
            "n_other", "d_exposure", "d_conservation", "mean_cons_cryptic", "mean_cons_other"]
    return pd.DataFrame(rows, columns=cols)


def enrichment(df: pd.DataFrame) -> pd.DataFrame:
    """BR7: share of each residue type among cryptic residues / share among the others."""
    c = df[df["is_cryptic"]]["code3"].value_counts()
    o = df[~df["is_cryptic"]]["code3"].value_counts()
    t = pd.DataFrame({"n_cryptic": c, "n_other": o}).fillna(0)
    t["share_cryptic"] = t["n_cryptic"] / max(t["n_cryptic"].sum(), 1)
    t["share_other"] = t["n_other"] / max(t["n_other"].sum(), 1)
    t["ratio"] = t["share_cryptic"] / t["share_other"].replace(0, np.nan)
    t["log2_ratio"] = np.log2(t["ratio"])
    return t.dropna(subset=["log2_ratio"]).sort_values("log2_ratio").reset_index(names="code3")


# ------------------------------------------------------------------ figures
def _layout(fig: go.Figure, title: str, xaxis: str, yaxis: str, height: int = 340) -> go.Figure:
    fig.update_layout(
        title={"text": title, "x": 0.01, "xanchor": "left", "y": 0.98, "yref": "container", "yanchor": "top",
               "font": {"size": 15, "color": TEXT}},
        font={"family": FONT, "color": TEXT2, "size": 12}, height=height,
        paper_bgcolor=SURFACE, plot_bgcolor=SURFACE, margin={"l": 56, "r": 16, "t": 84, "b": 48},
        legend={"orientation": "h", "y": 1.01, "yanchor": "bottom", "x": 0, "xanchor": "left",
                "font": {"color": TEXT}},
        hoverlabel={"bgcolor": SURFACE, "font": {"color": TEXT, "family": FONT}}, bargap=0.15, bargroupgap=0.05,
    )
    fig.update_xaxes(title=xaxis, showgrid=False, linecolor=GRID, ticks="outside", tickcolor=GRID)
    fig.update_yaxes(title=yaxis, gridcolor=GRID, zeroline=False)
    return fig


def fig_exposure(df):
    bins = np.arange(0, 1.55, 0.05)
    fig = go.Figure()
    for grp, color in (("Cryptic", CRYPTIC), ("Other", OTHER)):
        x = df.loc[df["group"] == grp, "rel_exposure"]
        counts, edges = np.histogram(x, bins=bins)
        pct = 100 * counts / max(counts.sum(), 1)
        med = x.median() if len(x) else np.nan
        fig.add_bar(x=(edges[:-1] + edges[1:]) / 2, y=pct, width=0.022, marker_color=color,
                    name=f"{grp} (median {med:.2f}, n={len(x):,})", marker_line_width=0,
                    customdata=np.stack([edges[:-1], edges[1:], counts], axis=1),
                    hovertemplate=f"<b>{grp}</b><br>exposure %{{customdata[0]:.2f}}–%{{customdata[1]:.2f}}"
                                  "<br>%{y:.1f}% of group (%{customdata[2]:,} residues)<extra></extra>")
        if len(x):
            fig.add_vline(x=med, line_color=color, line_width=2, line_dash="dot")
    fig.add_vline(x=config.BURIED_RSA_THRESHOLD, line_color=TEXT2, line_width=1)
    fig.add_annotation(x=config.BURIED_RSA_THRESHOLD, y=0.97, yref="paper", text="buried | exposed",
                       showarrow=False, xanchor="center", yanchor="top", bgcolor=SURFACE,
                       font={"size": 11, "color": TEXT2})
    fig.update_layout(barmode="group")
    return _layout(fig, "Relative solvent exposure (dotted line = median)",
                   "relative exposure (SASA / max SASA)", "% of residues in group")


def fig_conservation(df):
    fig = go.Figure()
    scores = np.arange(0, 10)
    for grp, color in (("Cryptic", CRYPTIC), ("Other", OTHER)):
        x = df.loc[df["group"] == grp, "conservation_score"].round().astype(int)
        counts = x.value_counts().reindex(scores, fill_value=0)
        pct = 100 * counts / max(counts.sum(), 1)
        fig.add_bar(x=scores, y=pct, marker_color=color, marker_line_width=0,
                    name=f"{grp} (mean {x.mean():.2f})" if len(x) else grp, customdata=counts.values,
                    hovertemplate=f"<b>{grp}</b><br>score %{{x}}<br>%{{y:.1f}}% of group "
                                  "(%{customdata:,} residues)<extra></extra>")
    fig.update_layout(barmode="group")
    fig.update_xaxes(dtick=1)
    return _layout(fig, "PDBe conservation score (0 = variable, 9 = conserved)",
                   "conservation score", "% of residues in group")


def fig_enrichment(df):
    e = enrichment(df)
    colors = [POS if v >= 0 else NEG for v in e["log2_ratio"]]
    fig = go.Figure(go.Bar(
        y=e["code3"], x=e["log2_ratio"], orientation="h", marker_color=colors, marker_line_width=0,
        customdata=np.stack([e["ratio"], e["n_cryptic"], e["n_other"]], axis=1),
        hovertemplate="<b>%{y}</b><br>enrichment ×%{customdata[0]:.2f}"
                      "<br>%{customdata[1]:,.0f} cryptic · %{customdata[2]:,.0f} other<extra></extra>"))
    fig.add_vline(x=0, line_color=TEXT2, line_width=1)
    fig = _layout(fig, "Residue-type enrichment in cryptic sites<br><sup>blue = over-represented, red = under-represented</sup>",
                  "log2(share among cryptic / share among other)", "", height=600)
    fig.update_yaxes(gridcolor=SURFACE)
    fig.update_xaxes(showgrid=True, gridcolor=GRID)
    return fig


def fig_families(tab: pd.DataFrame, measure: str):
    col = "d_exposure" if measure == "exposure" else "d_conservation"
    label = "Δ median relative exposure" if measure == "exposure" else "Δ mean conservation score"
    if tab.empty:
        fig = go.Figure()
        fig.add_annotation(text="No family reaches the minimum number of proteins", showarrow=False,
                           x=0.5, y=0.5, xref="paper", yref="paper", font={"color": TEXT2})
        return _layout(fig, "Per-family difference (cryptic − other)", "", "")
    t = tab.sort_values(col)
    names = [f"{n[:42]} ({sf})  n={p}" for n, sf, p in zip(t["superfamily_name"], t["superfamily_id"], t["n_proteins"])]
    colors = [POS if v >= 0 else NEG for v in t[col]]
    fig = go.Figure(go.Scatter(
        x=t[col], y=names, mode="markers", marker={"size": 11, "color": colors, "line": {"color": SURFACE, "width": 2}},
        customdata=np.stack([t["n_proteins"], t["n_cryptic"], t["n_other"]], axis=1),
        hovertemplate="<b>%{y}</b><br>" + label + ": %{x}<br>%{customdata[0]} proteins · "
                      "%{customdata[1]:,} cryptic / %{customdata[2]:,} other residues<extra></extra>"))
    fig.add_vline(x=0, line_color=TEXT2, line_width=1)
    fig = _layout(fig, f"Per-family difference, cryptic − other ({len(t)} families)", label, "",
                  height=max(320, 28 * len(t) + 110))
    fig.update_xaxes(showgrid=True, gridcolor=GRID, zeroline=False)
    fig.update_yaxes(gridcolor=SURFACE, automargin=True)
    return fig


# ------------------------------------------------------------------ layout
def kpi(label, value, note=""):
    return html.Div([html.Div(label, className="kpi-label"), html.Div(value, className="kpi-value"),
                     html.Div(note, className="kpi-note")], className="kpi")


def create_app(path: Path = config.WAREHOUSE_PATH) -> Dash:
    residues, quarantine, last_run = load_data(path)
    families = (residues[residues["superfamily_id"] != config.UNASSIGNED_FAMILY]
                .groupby(["superfamily_id", "superfamily_name"], dropna=False)["protein_key"].nunique()
                .sort_values(ascending=False).reset_index())
    fam_options = [{"label": f"{n or sf} ({sf}) · {p} proteins", "value": sf}
                   for sf, n, p in families.itertuples(index=False)]
    class_options = [{"label": "All CATH classes", "value": ALL}] + [
        {"label": c, "value": c} for c in sorted(residues["class_name"].unique())]
    run_note = ""
    if len(last_run):
        r = last_run.iloc[0]
        run_note = f"run {r['run_id']} · {r['residues_entered']:,} entered · {r['residues_loaded']:,} loaded"

    app = Dash(__name__, title="Cryptic binding sites — residue properties")
    app.layout = html.Div([
        html.Header([
            html.H1("What distinguishes cryptic-site residues?"),
            html.P("Residues of apo protein structures from CryptoBench, compared by solvent exposure "
                   "(RCSB coordinates), evolutionary conservation (PDBe) and residue type, overall and per "
                   "CATH superfamily."),
        ]),
        html.Div([
            html.Div([html.Label("CATH class"), dcc.Dropdown(class_options, ALL, id="class-filter", clearable=False)],
                     className="filter"),
            html.Div([html.Label("Superfamilies (empty = all)"),
                      dcc.Dropdown(fam_options, [], id="family-filter", multi=True,
                                   placeholder="All superfamilies")], className="filter wide"),
            html.Div([html.Label("Min. proteins per family"),
                      dcc.Slider(1, 20, 1, value=config.MIN_PROTEINS_PER_FAMILY, id="min-proteins",
                                 marks={1: "1", 5: "5", 10: "10", 20: "20"})], className="filter"),
        ], className="filters"),
        html.Div(id="kpis", className="kpis"),
        html.Div([dcc.Graph(id="fig-exposure", config={"displaylogo": False}),
                  dcc.Graph(id="fig-conservation", config={"displaylogo": False})], className="grid2"),
        html.Div([
            dcc.Graph(id="fig-enrichment", config={"displaylogo": False}),
            html.Div([
                dcc.RadioItems([{"label": " Δ exposure", "value": "exposure"},
                                {"label": " Δ conservation", "value": "conservation"}],
                               "exposure", id="family-measure", inline=True, className="radio"),
                dcc.Graph(id="fig-families", config={"displaylogo": False}),
            ]),
        ], className="grid12"),
        html.H2("Per-family table"),
        html.P("Only families with at least the minimum number of proteins (business rule BR6). "
               "d_exposure = median among cryptic residues − median among the others; d_conservation = "
               "difference of means (the score is a small integer, so medians are too coarse).", className="note"),
        dash_table.DataTable(id="family-table", sort_action="native", page_size=12,
                             style_table={"overflowX": "auto"},
                             style_cell={"fontFamily": FONT, "fontSize": 13, "padding": "6px", "textAlign": "left"},
                             style_header={"fontWeight": 600, "backgroundColor": "#f6f6f6"}),
        html.H2("Data quality: rows set aside this run"),
        html.P(run_note, className="note"),
        dash_table.DataTable(data=quarantine.to_dict("records"),
                             columns=[{"name": c, "id": c} for c in quarantine.columns],
                             style_cell={"fontFamily": FONT, "fontSize": 13, "padding": "6px", "textAlign": "left",
                                         "whiteSpace": "normal", "height": "auto"},
                             style_header={"fontWeight": 600, "backgroundColor": "#f6f6f6"}),
    ], className="page")

    @app.callback(Output("kpis", "children"), Output("fig-exposure", "figure"),
                  Output("fig-conservation", "figure"), Output("fig-enrichment", "figure"),
                  Input("class-filter", "value"), Input("family-filter", "value"))
    def update_main(cls, fams):
        df = filtered(residues, cls, fams)
        n_q = int(quarantine["rows"].sum()) if len(quarantine) else 0
        kpis = [kpi("Proteins (apo chains)", f"{df['protein_key'].nunique():,}"),
                kpi("Residues", f"{len(df):,}"),
                kpi("Cryptic residues", f"{100 * df['is_cryptic'].mean():.1f} %" if len(df) else "–",
                    f"{int(df['is_cryptic'].sum()):,} residues"),
                kpi("Rows in quarantine", f"{n_q:,}", "whole run, all filters")]
        return kpis, fig_exposure(df), fig_conservation(df), fig_enrichment(df)

    @app.callback(Output("fig-families", "figure"), Output("family-table", "data"),
                  Output("family-table", "columns"),
                  Input("class-filter", "value"), Input("family-filter", "value"),
                  Input("min-proteins", "value"), Input("family-measure", "value"))
    def update_families(cls, fams, min_proteins, measure):
        tab = family_table(filtered(residues, cls, fams), int(min_proteins or 1))
        cols = [{"name": c, "id": c} for c in tab.columns]
        return fig_families(tab, measure), tab.sort_values("n_proteins", ascending=False).to_dict("records") if len(tab) else [], cols

    return app


def filtered(df: pd.DataFrame, cls: str, fams) -> pd.DataFrame:
    if cls and cls != ALL:
        df = df[df["class_name"] == cls]
    if fams:
        df = df[df["superfamily_id"].isin(fams)]
    return df


if __name__ == "__main__":
    create_app().run(debug=False, host="127.0.0.1", port=8050)
