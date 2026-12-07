// Builds docs/slides/cryptic_sites_presentation.pptx from the pipeline's outputs.
//
//   cd docs/slides && npm install && node make_slides.js
//
// Every number comes from the last run: docs/report/numbers.tex (scripts/make_report_numbers.py)
// and docs/evidence/results.json (scripts/make_figures.py). Charts are native PowerPoint charts.
// Structure follows the course's suggested 10-minute talk: question and sources, architecture,
// live run, dashboard and answer, one problem (2 minutes each). Timings are in the speaker notes.
"use strict";
const fs = require("fs");
const path = require("path");
const pptxgen = require("pptxgenjs");
const JSZip = require(require.resolve("jszip", { paths: [require.resolve("pptxgenjs")] }));

const ROOT = path.resolve(__dirname, "..", "..");
const DOCS = path.join(ROOT, "docs");
const OUT = path.join(__dirname, "cryptic_sites_presentation.pptx");

// ---------------------------------------------------------------- data from the last run
function readNumbers(file) {
	// \newcommand{\name}{value}, value with balanced braces; keep the plain-text ones.
	const tex = fs.readFileSync(file, "utf8");
	const out = {};
	const re = /\\newcommand\{\\([A-Za-z]+)\}\{/g;
	let m;
	while ((m = re.exec(tex))) {
		let depth = 1, i = re.lastIndex;
		for (; i < tex.length && depth; i++) depth += tex[i] === "{" ? 1 : tex[i] === "}" ? -1 : 0;
		const raw = tex.slice(re.lastIndex, i - 1);
		out[m[1]] = raw.replace(/\{,\}/g, ",").replace(/\\,\\%/g, "%").replace(/\\%/g, "%").replace(/\\,/g, " ");
	}
	return out;
}
const N = readNumbers(path.join(DOCS, "report", "numbers.tex"));
const R = JSON.parse(fs.readFileSync(path.join(DOCS, "evidence", "results.json"), "utf8"));
const nDataTests = fs.readFileSync(path.join(DOCS, "data_tests.md"), "utf8").split("\n").filter((l) => /^\|\s*\d+\s*\|/.test(l)).length;
for (const k of ["nProteins", "nLoaded", "nEntered", "nQuarantined", "nFamilies", "nFamMin", "cbPairs", "rcsbFiles",
	"mmcifFiles", "pdbeRecords", "httpRequests", "rawMB", "nUnitTests", "fullRunMin", "medExpC", "medExpO", "meanConsC",
	"meanConsO", "partC", "partO", "nMoreCons", "nLessExp", "pctUnassigned", "nModified", "nMultiDomain", "pdbeNotFound"]) {
	if (!N[k]) throw new Error(`numbers.tex has no \\${k}: run scripts/make_report_numbers.py`);
}
const bands = R.exposure_bands;
const fam = R.families.table;
const nFam = fam.length;
const title3 = (s) => s.charAt(0) + s.slice(1).toLowerCase(); // TRP -> Trp
const change = (r) => Math.round(100 * (r.ratio - 1)) / 100; // share ratio as a change, rounded once
const pct = (x) => `${x >= 0 ? "+" : "−"}${Math.abs(Math.round(100 * x))}%`;

// ---------------------------------------------------------------- theme and layouts
const THEME = {
	name: "Cryptic Sites",
	headFontFace: "Cambria",
	bodyFontFace: "Calibri",
	colors: {
		dk1: "1B1F23", lt1: "FFFFFF", dk2: "0E2A38", lt2: "EDF2F5",
		accent1: "257DE0", // cryptic residues (same blue as the dashboard)
		accent2: "F47230", // other residues (same orange as the dashboard)
		accent3: "2370CD", accent4: "EC4647", accent5: "3D6B80",
		accent6: "5E6B74", // muted text
		hlink: "257DE0", folHlink: "5E6B74",
	},
};
const HEX = THEME.colors; // for the options that take hex only (charts, grid lines)
const W = 13.333, H = 7.5, M = 0.6, CW = W - 2 * M;
const CHART_FONT = { catAxisLabelFontFace: "+mn-lt", valAxisLabelFontFace: "+mn-lt", legendFontFace: "+mn-lt",
	titleFontFace: "+mn-lt", dataLabelFontFace: "+mn-lt", catAxisTitleFontFace: "+mn-lt", valAxisTitleFontFace: "+mn-lt" };

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE";
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
pres.title = "A Residue-Level Data Pipeline for Cryptic Binding Sites";
pres.subject = "DSC 620 Data Engineering, final project";
pres.author = "Peter Saba";
const C = pres.SchemeColor;

pres.defineSlideMaster({
	title: "Title dark",
	background: { color: C.text2 },
	objects: [
		{ placeholder: { options: { name: "title", type: "title", x: M, y: 1.7, w: 10.5, h: 1.9, fontSize: 44, bold: true,
			color: C.background1, valign: "bottom", align: "left", margin: 0 }, text: "" } },
		{ placeholder: { options: { name: "body", type: "body", x: M, y: 3.8, w: 10.5, h: 1.0, fontSize: 20,
			color: C.background2, valign: "top", align: "left", margin: 0 }, text: "" } },
	],
});
pres.defineSlideMaster({
	title: "Content",
	background: { color: C.background1 },
	margin: [0.5, M, 0.8, M],
	slideNumber: { x: W - M - 0.6, y: 7.0, w: 0.6, h: 0.3, fontSize: 10, color: C.accent6, align: "right" },
	objects: [
		{ text: { text: "DSC 620 · Cryptic-site residue pipeline", options: { x: M, y: 7.0, w: 6, h: 0.3, fontSize: 10,
			color: C.accent6, margin: 0 } } },
		{ ellipse: { x: M, y: 0.43, w: 0.14, h: 0.14, fill: { color: C.accent1 }, line: { type: "none" } } },
		{ placeholder: { options: { name: "kicker", type: "body", x: M + 0.25, y: 0.32, w: 8, h: 0.36, fontSize: 12,
			bold: true, color: C.accent1, margin: 0, valign: "middle", align: "left" }, text: "" } },
		{ placeholder: { options: { name: "title", type: "title", x: M, y: 0.7, w: CW, h: 0.8, fontSize: 32, bold: true,
			color: C.text2, margin: 0, valign: "middle", align: "left" }, text: "" } },
	],
});

// ---------------------------------------------------------------- helpers
let objCount = 0;
const name = (s) => `${s}-${++objCount}`;
function content(section, kicker, title) {
	const s = pres.addSlide({ masterName: "Content", sectionTitle: section });
	s.addText(kicker.toUpperCase(), { placeholder: "kicker" });
	s.addText(title, { placeholder: "title" });
	return s;
}
function card(s, x, y, w, h, fill = C.background2) {
	s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, fill: { color: fill }, line: { type: "none" },
		rectRadius: 0.08, objectName: name("card") });
}
function stat(s, x, y, w, value, label, color = C.text2, size = 36) {
	s.addText(value, { x, y, w, h: size / 60, fontSize: size, bold: true, fontFace: THEME.headFontFace, color, margin: 0,
		isTextBox: true, objectName: name("stat") });
	s.addText(label, { x, y: y + size / 60 + 0.05, w, h: 0.5, fontSize: 13, color: C.accent6, margin: 0, valign: "top",
		isTextBox: true, objectName: name("stat-label") });
}
function text(s, t, o) {
	s.addText(t, { margin: 0, fontSize: 16, color: C.text1, valign: "top", isTextBox: true, objectName: name("text"), ...o });
}
function bullets(s, items, o) {
	s.addText(items.map((t, i) => ({ text: t, options: { bullet: { indent: 16 }, breakLine: i < items.length - 1,
		paraSpaceAfter: 8 } })), { margin: 0, fontSize: 16, color: C.text1, valign: "top", isTextBox: true,
		objectName: name("bullets"), ...o });
}
function legendDot(s, x, y, color, label) {
	s.addShape(pres.shapes.OVAL, { x, y: y + 0.07, w: 0.16, h: 0.16, fill: { color }, line: { type: "none" },
		objectName: name("dot") });
	text(s, label, { x: x + 0.24, y, w: 2.2, h: 0.3, fontSize: 13, color: C.accent6 });
}
const AXES = {
	...CHART_FONT,
	catAxisLabelColor: HEX.accent6, valAxisLabelColor: HEX.accent6, catAxisLabelFontSize: 11, valAxisLabelFontSize: 11,
	valGridLine: { color: "E1E7EB", size: 0.75 }, catGridLine: { style: "none" },
	catAxisLineShow: true, catAxisLineColor: "B9C3CA", valAxisLineShow: false,
	titleColor: HEX.dk2, titleFontSize: 14, legendFontSize: 12, legendColor: HEX.accent6,
};

// ---------------------------------------------------------------- 1 title
pres.addSection({ title: "Opening" });
{
	const s = pres.addSlide({ masterName: "Title dark", sectionTitle: "Opening" });
	s.addText("A Residue-Level Data Pipeline for Cryptic Binding Sites", { placeholder: "title" });
	s.addText("Which residue properties set cryptic-site residues apart?", { placeholder: "body" });
	// motif: a chain of residues, a few of them cryptic (blue)
	const n = 22, d = 0.32, gap = 0.18, y = 5.55;
	for (let i = 0; i < n; i++) {
		const cryptic = [6, 7, 9, 15].includes(i);
		s.addShape(pres.shapes.OVAL, { x: M + i * (d + gap), y, w: d, h: d, line: { type: "none" },
			fill: { color: cryptic ? C.accent1 : C.accent5 }, objectName: name("residue") });
	}
	text(s, "Peter Saba  ·  DSC 620 Data Engineering, final project  ·  December 2026",
		{ x: M, y: 6.3, w: 10, h: 0.4, fontSize: 14, color: C.background2 });
	s.addNotes("Introduce yourself and the project in one sentence: a pipeline that collects residue data on cryptic "
		+ "binding sites from three public sources, tests it, loads it into a DuckDB star schema and answers one question "
		+ "in a Dash dashboard. The blue beads are the motif: a few cryptic residues in a chain.");
}

// ---------------------------------------------------------------- 2 question (section 1, 2 min with slide 3)
pres.addSection({ title: "1 · Question and sources" });
{
	const s = content("1 · Question and sources", "The question", "Which residues line pockets that open only for a drug?");
	text(s, [
		{ text: "A cryptic site", options: { bold: true } },
		{ text: " is a pocket that is closed in the ligand-free (apo) structure and opens only when a ligand binds. "
			+ "Finding one makes an \"undruggable\" protein a drug target." },
	], { x: M, y: 1.75, w: 6.2, h: 1.2 });
	card(s, M, 3.05, 6.2, 1.85);
	text(s, [
		{ text: "Question", options: { bold: true, color: C.accent1, breakLine: true } },
		{ text: "Do solvent exposure, conservation and residue type distinguish cryptic-site residues from the "
			+ "others, and does the answer change with the protein family?" },
	], { x: M + 0.3, y: 3.25, w: 5.6, h: 1.5 });
	text(s, [
		{ text: "Who asks: ", options: { bold: true } },
		{ text: "a structural biologist choosing which apo structures, and which residues, to screen for hidden pockets." },
	], { x: M, y: 5.15, w: 6.2, h: 1.0 });

	const rows = [["Scope (working alone)", "Delivered"],
		["2 sources of 2 types, 1 API", "3 sources: file, API, API + files"],
		["1 join, 1 business rule", "4 checked joins, 7 business rules"],
		["5 data tests + quarantine", `${nDataTests} tests, 3 severities, quarantine`],
		["1 fact + 2 dimensions", "1 fact + 3 dimensions"],
		["3 unit tests", `${N.nUnitTests} unit tests`],
		["Dash: 2 charts, 1 filter", "4 charts, 3 filters, 2 tables"],
		["Extension for a bonus", "CI on GitHub Actions"]];
	s.addTable(rows.map((r, i) => r.map((c) => ({ text: c, options: i === 0
		? { bold: true, color: C.background1, fill: { color: C.text2 } }
		: { color: C.text1, fill: { color: i % 2 ? C.background2 : C.background1 } } }))),
	{ x: 7.3, y: 1.75, w: W - M - 7.3, colW: [2.65, 2.78], fontSize: 13, rowH: 0.5, margin: [0.04, 0.1, 0.04, 0.1],
		border: { type: "none" }, valign: "middle", objectName: "scope-table" });
	s.addNotes("About 1 minute. Define a cryptic site, then read the question. Point at the table: every scope item "
		+ "is covered, and the extension is continuous integration.");
}

// ---------------------------------------------------------------- 3 sources
{
	const s = content("1 · Question and sources", "Sources", "Three free sources, no API key");
	const cols = [
		["CryptoBench", "File (JSON) from OSF · MIT", N.cbPairs, "apo–holo pairs: the cryptic-site labels"],
		["RCSB PDB", "REST API + mmCIF files · CC0", N.mmcifFiles, `structures; plus ${N.rcsbFiles} API documents with CATH domains`],
		["PDBe", "REST API · EMBL-EBI terms", N.pdbeRecords, `conservation scores (${N.pdbeNotFound} entities missing: 404)`],
	];
	const cw = (CW - 2 * 0.3) / 3;
	cols.forEach(([t, kind, big, label], i) => {
		const x = M + i * (cw + 0.3);
		card(s, x, 1.75, cw, 2.75);
		text(s, t, { x: x + 0.3, y: 1.95, w: cw - 0.6, h: 0.45, fontSize: 22, bold: true, fontFace: THEME.headFontFace,
			color: C.text2 });
		text(s, kind, { x: x + 0.3, y: 2.42, w: cw - 0.6, h: 0.35, fontSize: 13, color: C.accent6 });
		stat(s, x + 0.3, 2.95, cw - 0.6, big, label, C.accent1, 34);
	});
	text(s, [
		{ text: "The hard part: three numbering systems. ", options: { bold: true, color: C.text2 } },
		{ text: "CryptoBench uses author residue numbers with insertion codes (B_60A); PDBe and CATH use sequence "
			+ "positions. The mmCIF file gives every residue both, so it is the join key." },
	], { x: M, y: 4.85, w: CW, h: 0.9 });
	text(s, `One polite HTTP client for all sources: per-host rate limits, retries with back-off, 404s recorded. `
		+ `Final run: ${N.httpRequests} requests, 0 failures, ${N.rawMB} MB raw.`,
	{ x: M, y: 5.85, w: CW, h: 0.7, fontSize: 14, color: C.accent6 });
	s.addNotes("About 1 minute. Three sources of two types, including APIs. The real difficulty is that each source "
		+ "numbers residues differently; the structure file maps author numbers to sequence positions.");
}

// ---------------------------------------------------------------- 4 architecture (section 2)
pres.addSection({ title: "2 · Architecture" });
{
	const s = content("2 · Architecture", "Architecture", "Raw → staging → warehouse → dashboard");
	const h = 5.15, w = h * 1.991;
	s.addImage({ path: path.join(DOCS, "diagrams", "architecture.png"), x: (W - w) / 2, y: 1.65, w, h,
		altText: "Architecture: sources, raw layer with manifest, staging Parquet, integration and tests, DuckDB star schema, Dash dashboard",
		objectName: "architecture" });
	s.addNotes("About 1 minute. Raw layer: files exactly as downloaded, with a manifest; a re-run replaces, never "
		+ "duplicates. Staging: one Parquet table per source. Integration: checked joins and business rules. Data tests "
		+ "with quarantine, then one transaction into DuckDB. The dashboard only reads the warehouse.");
}

// ---------------------------------------------------------------- 5 star schema
{
	const s = content("2 · Architecture", "Data model", "Star schema: one row per modelled residue");
	const w = 6.9, h = w / 2.08;
	s.addImage({ path: path.join(DOCS, "diagrams", "star_schema.png"), x: M, y: 1.75, w, h,
		altText: "Star schema: fact_residue with dim_protein, dim_family and dim_residue_type", objectName: "star-schema" });
	bullets(s, [
		"Family is a property of the residue (CATH domain ranges), not of the chain",
		"Rebuilt in one transaction with deterministic keys",
	], { x: M, y: 5.6, w, h: 1.0, fontSize: 15 });
	const x0 = 7.85, cw = (W - M - x0 - 0.3) / 2;
	[[N.nLoaded, "fact rows (residues)"], [N.nProteins, "proteins (apo chains)"],
		[N.nFamilies, "CATH superfamilies"], ["20", "residue types"]].forEach(([v, l], i) => {
		const x = x0 + (i % 2) * (cw + 0.3), y = 1.75 + Math.floor(i / 2) * 2.15;
		card(s, x, y, cw, 1.85);
		stat(s, x + 0.25, y + 0.3, cw - 0.5, v, l, C.text2, 28);
	});
	s.addNotes("About 1 minute. The grain is one modelled residue of an apo chain. The instructor asked for the family "
		+ "per residue: a chain can have several CATH domains, so the family comes from the domain range that contains "
		+ `the residue (${N.nMultiDomain} chains have more than one). ${N.pctUnassigned}% of residues fall outside any domain.`);
}

// ---------------------------------------------------------------- 6 live run (section 3)
pres.addSection({ title: "3 · Live run" });
{
	const s = content("3 · Live run", "Live run", "One command, tested before anything is loaded");
	s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: M, y: 1.7, w: CW, h: 1.75, fill: { color: C.text2 },
		line: { type: "none" }, rectRadius: 0.08, objectName: "terminal" });
	s.addText([
		{ text: "$ python run_pipeline.py --skip-extract", options: { breakLine: true } },
		{ text: "$ python scripts/check_idempotency.py", options: { breakLine: true } },
		{ text: "$ python dashboard/app.py" },
	], { x: M + 0.35, y: 1.85, w: CW - 0.7, h: 1.45, fontFace: "Courier New", fontSize: 18, color: C.background1,
		margin: 0, valign: "middle", paraSpaceAfter: 4, isTextBox: true, objectName: "commands" });

	// row reconciliation: entered = loaded + quarantined
	const y = 3.75, bw = 3.45, ow = (CW - 3 * bw) / 2;
	[[N.nEntered, "residues entered", C.text2], [N.nLoaded, "loaded into the star schema", C.accent1],
		[N.nQuarantined, "quarantined, with a reason", C.accent2]].forEach(([v, l, col], i) => {
		const x = M + i * (bw + ow);
		card(s, x, y, bw, 1.45);
		stat(s, x + 0.25, y + 0.22, bw - 0.5, v, l, col, 32);
		if (i < 2) text(s, i === 0 ? "=" : "+", { x: x + bw, y: y + 0.3, w: ow, h: 0.8, fontSize: 36, bold: true,
			align: "center", color: C.accent6 });
	});
	text(s, [
		{ text: `${nDataTests} data tests`, options: { bold: true } },
		{ text: " (stop / quarantine / warn)   ·   " },
		{ text: `${N.nUnitTests} unit tests`, options: { bold: true } },
		{ text: " + CI on every push   ·   " },
		{ text: "re-run → identical table fingerprints", options: { bold: true } },
	], { x: M, y: 5.55, w: CW, h: 0.5, fontSize: 16 });
	text(s, `The full run with extraction takes about ${N.fullRunMin} minutes; the live run starts from the raw layer.`,
		{ x: M, y: 6.15, w: CW, h: 0.4, fontSize: 13, color: C.accent6 });
	s.addNotes("About 2 minutes, live. Run the first command in the terminal (about 1 minute from the raw layer). "
		+ "While it runs, point out the five steps in the log, the join row counts and the data tests. At the end the "
		+ "log prints entered = loaded + quarantined. Then run check_idempotency: identical fingerprints, so the re-run "
		+ "changed nothing. Start the dashboard for the next slide.");
}

// ---------------------------------------------------------------- 7 dashboard (section 4)
pres.addSection({ title: "4 · Dashboard and answer" });
{
	const s = content("4 · Dashboard and answer", "Dashboard", "The dashboard answers the question");
	const w = 9.3, h = w / 1.943;
	s.addImage({ path: path.join(DOCS, "figures", "dashboard_top.png"), x: M, y: 1.7, w, h,
		altText: "Dashboard: filters, KPI tiles, exposure and conservation distributions", objectName: "dashboard" });
	s.addShape(pres.shapes.RECTANGLE, { x: M, y: 1.7, w, h, fill: { type: "none" }, line: { color: "D5DDE2", width: 1 },
		objectName: "dashboard-frame" });
	const x = M + w + 0.4, tw = W - M - x;
	[["3 filters", "CATH class, superfamilies, minimum proteins per family"],
		["4 charts, 2 tables", "exposure, conservation, residue types, per family; quarantine"],
		["Reads only DuckDB", "the warehouse is the single source"]].forEach(([t, d], i) => {
		const y = 1.7 + i * 1.6;
		text(s, t, { x, y, w: tw, h: 0.4, fontSize: 17, bold: true, color: C.text2 });
		text(s, d, { x, y: y + 0.42, w: tw, h: 1.0, fontSize: 14, color: C.accent6 });
	});
	s.addNotes("Live, about 1 minute: open http://127.0.0.1:8050. Change the CATH class filter and show that every "
		+ "chart and the KPI tiles update; switch the per-family chart between exposure and conservation; show the "
		+ "quarantine table at the bottom.");
}

// ---------------------------------------------------------------- 8 conservation and exposure
{
	const s = content("4 · Dashboard and answer", "Answer", "Cryptic residues are conserved and partly buried");
	const cw = (CW - 0.4) / 2, ch = 3.55, y = 1.7;
	legendDot(s, M, y, C.accent1, "Cryptic-site residues");
	legendDot(s, M + 2.6, y, C.accent2, "Other residues");
	const common = { ...AXES, barGrouping: "clustered", barGapWidthPct: 40, chartColors: [HEX.accent1, HEX.accent2],
		showLegend: false, showTitle: true, valAxisLabelFormatCode: "0\"%\"", valAxisMinVal: 0 };
	const cd = R.conservation_dist;
	s.addChart(pres.charts.BAR, [
		{ name: "Cryptic", labels: cd.labels, values: cd.cryptic },
		{ name: "Other", labels: cd.labels, values: cd.other }],
	{ ...common, x: M, y: y + 0.4, w: cw, h: ch, barDir: "col", title: "Conservation score (% of residues)",
		showCatAxisTitle: true, catAxisTitle: "PDBe score: 0 variable … 9 conserved", catAxisTitleColor: HEX.accent6,
		catAxisTitleFontSize: 11, objectName: "chart-conservation" });
	const eh = R.exposure_hist;
	s.addChart(pres.charts.BAR, [
		{ name: "Cryptic", labels: eh.labels, values: eh.cryptic },
		{ name: "Other", labels: eh.labels, values: eh.other }],
	{ ...common, x: M + cw + 0.4, y: y + 0.4, w: cw, h: ch, barDir: "col", title: "Relative solvent exposure (% of residues)",
		catAxisLabelFrequency: 2, showCatAxisTitle: true, catAxisTitle: "relative exposure (0 buried … 1 fully exposed)",
		catAxisTitleColor: HEX.accent6, catAxisTitleFontSize: 11, objectName: "chart-exposure" });
	const yb = y + 0.4 + ch + 0.25;
	stat(s, M, yb, cw, `${N.meanConsC} vs ${N.meanConsO}`, "mean conservation score: the clearest difference", C.accent1, 30);
	stat(s, M + cw + 0.4, yb, cw, `${N.partC}% vs ${N.partO}%`,
		`partly buried (0.05–0.30); medians alike (${N.medExpC} vs ${N.medExpO})`, C.accent1, 30);
	s.addNotes(`Conservation: cryptic residues score ${N.meanConsC} on average against ${N.meanConsO}; most other residues `
		+ `score 0. Exposure: the medians are almost equal, but the shape differs: cryptic residues sit in the shell `
		+ `between core and surface (${N.partC}% vs ${N.partO}% between 0.05 and 0.30), and are rarer fully buried `
		+ `(${bands["core_lt_0.05"].cryptic}% vs ${bands["core_lt_0.05"].other}%) and fully exposed `
		+ `(${bands["exposed_ge_0.40"].cryptic}% vs ${bands["exposed_ge_0.40"].other}%). That fits a pocket that opens by `
		+ "small side-chain or loop movements.");
}

// ---------------------------------------------------------------- 9 residue types
{
	const s = content("4 · Dashboard and answer", "Answer", "Aromatic residues are enriched in cryptic sites");
	const e = R.enrichment; // ascending ratio: the largest ends up on top of a horizontal bar chart
	s.addChart(pres.charts.BAR, [{ name: "Change in share", labels: e.map((r) => title3(r.code3)), values: e.map(change) }], {
		...AXES, x: M, y: 1.65, w: 7.2, h: 5.15, barDir: "bar", barGapWidthPct: 35, chartColors: [HEX.accent3],
		invertedColors: [HEX.accent4], showLegend: false, showValue: true, dataLabelPosition: "outEnd",
		dataLabelFormatCode: "+0%;−0%", dataLabelFontSize: 10, dataLabelColor: HEX.accent6,
		valAxisLabelFormatCode: "+0%;−0%", catAxisLabelFontSize: 11, catAxisLabelPos: "low", valAxisMinVal: -0.5, valAxisMaxVal: 1.25,
		showTitle: true, title: "Share among cryptic residues vs. among the others", objectName: "chart-enrichment" });
	const top = e.slice(-4).reverse(), low = e.slice(0, 4);
	const x = 8.3, tw = W - M - x;
	card(s, x, 1.75, tw, 2.25);
	text(s, "Enriched", { x: x + 0.3, y: 1.9, w: tw - 0.6, h: 0.4, fontSize: 17, bold: true, color: C.accent3 });
	text(s, top.map((r) => `${title3(r.code3)}\u00A0${pct(change(r))}`).join("   ·   "),
		{ x: x + 0.3, y: 2.35, w: tw - 0.6, h: 0.5, fontSize: 15 });
	text(s, "aromatic rings line pockets that bind drug-like molecules", { x: x + 0.3, y: 2.95, w: tw - 0.6, h: 0.8,
		fontSize: 13, color: C.accent6 });
	card(s, x, 4.25, tw, 2.25);
	text(s, "Depleted", { x: x + 0.3, y: 4.4, w: tw - 0.6, h: 0.4, fontSize: 17, bold: true, color: C.accent4 });
	text(s, low.map((r) => `${title3(r.code3)}\u00A0${pct(change(r))}`).join("   ·   "),
		{ x: x + 0.3, y: 4.85, w: tw - 0.6, h: 0.5, fontSize: 15 });
	text(s, "charged, proline and small aliphatic residues", { x: x + 0.3, y: 5.45, w: tw - 0.6, h: 0.8,
		fontSize: 13, color: C.accent6 });
	s.addNotes("Each bar compares a residue type's share among cryptic residues with its share among the others: "
		+ `tryptophan is about twice as common in cryptic sites (${pct(change(top[0]))}). Aromatic residues and `
		+ "methionine are enriched, glutamate, proline and small aliphatic residues are depleted.");
}

// ---------------------------------------------------------------- 10 families
{
	const s = content("4 · Dashboard and answer", "Answer", "Conservation holds across families; exposure does not");
	s.addChart(pres.charts.SCATTER, [
		{ name: "Δ exposure", values: fam.map((f) => f.d_exposure) },
		{ name: "Superfamily", values: fam.map((f) => f.d_conservation) }], {
		...AXES, x: M, y: 1.65, w: 7.4, h: 5.15, chartColors: [HEX.accent1], lineSize: 0, lineDataSymbol: "circle",
		lineDataSymbolSize: 9, lineDataSymbolLineColor: "FFFFFF", lineDataSymbolLineSize: 1, showLegend: false,
		showTitle: true, title: `${nFam} superfamilies with at least 5 proteins (one point each)`,
		valGridLine: { color: "E1E7EB", size: 0.75 }, catGridLine: { color: "E1E7EB", size: 0.75 },
		showValAxisTitle: true, valAxisTitle: "Δ mean conservation (cryptic − other)", valAxisTitleColor: HEX.accent6,
		valAxisTitleFontSize: 11, showCatAxisTitle: true, catAxisTitle: "Δ median relative exposure (cryptic − other)",
		catAxisTitleColor: HEX.accent6, catAxisTitleFontSize: 11, valAxisLabelFormatCode: "0.0",
		catAxisLabelFormatCode: "0.00", valAxisLabelPos: "low", catAxisLabelPos: "low",
		objectName: "chart-families" });
	const x = 8.5, tw = W - M - x;
	stat(s, x, 1.8, tw, `${N.nMoreCons} of ${nFam}`, "families: conservation higher for cryptic residues", C.accent1, 40);
	stat(s, x, 3.35, tw, `${N.nLessExp} vs ${nFam - Number(N.nLessExp)}`, "families: exposure lower vs higher, so the sign flips", C.accent2, 40);
	card(s, x, 4.95, tw, 1.6);
	text(s, [
		{ text: "For a screening user: ", options: { bold: true, color: C.text2 } },
		{ text: "rank residues by conservation; judge exposure within the protein's family." },
	], { x: x + 0.25, y: 5.12, w: tw - 0.5, h: 1.3, fontSize: 15 });
	s.addNotes(`Business rule BR6: only families with at least 5 proteins are compared (${nFam} of ${N.nFamilies}). `
		+ "Almost every point lies above zero: conservation is a consistent signal. Points fall on both sides of zero "
		+ "horizontally: whether cryptic residues are more or less exposed depends on the family.");
}

// ---------------------------------------------------------------- 11 one problem (section 5)
pres.addSection({ title: "5 · One problem" });
{
	const s = content("5 · One problem", "One problem in the data", "The first full run was stopped by a data test");
	const steps = [
		["Symptom", "Test label_union_rule (severity stop): 42 residues had more holo partners than their chain. "
			+ "Nothing was loaded; the warehouse kept its previous version."],
		["Cause", "My key for a CryptoBench pair ignored the chains. Of 376 repeated keys, 80 were real pairs on "
			+ "another apo chain of a dimer, merged away as duplicates."],
		["Fix", "Chains added to the key; a flag conflict keeps is_main_holo = true; a regression unit test. "
			+ "The re-run passes every stop test."],
	];
	const cw = (CW - 2 * 0.45) / 3;
	steps.forEach(([t, d], i) => {
		const x = M + i * (cw + 0.45);
		card(s, x, 1.75, cw, 3.3);
		s.addShape(pres.shapes.OVAL, { x: x + 0.3, y: 1.98, w: 0.5, h: 0.5, fill: { color: i === 2 ? C.accent1 : C.accent2 },
			line: { type: "none" }, objectName: name("step") });
		text(s, String(i + 1), { x: x + 0.3, y: 1.98, w: 0.5, h: 0.5, fontSize: 18, bold: true, align: "center",
			valign: "middle", color: C.background1 });
		text(s, t, { x: x + 0.95, y: 2.02, w: cw - 1.2, h: 0.45, fontSize: 20, bold: true, color: C.text2,
			fontFace: THEME.headFontFace, valign: "middle" });
		text(s, d, { x: x + 0.3, y: 2.7, w: cw - 0.6, h: 2.2, fontSize: 15 });
		if (i < 2) text(s, "→", { x: x + cw, y: 3.05, w: 0.45, h: 0.6, fontSize: 26, align: "center", color: C.accent6 });
	});
	text(s, "Also found and handled", { x: M, y: 5.35, w: CW, h: 0.4, fontSize: 16, bold: true, color: C.text2 });
	text(s, `PDBe "length" counts scored positions, not the sequence (1a8d: 19–450)   ·   author vs. label chain ids `
		+ `(2BGC: auth D = label C)   ·   ${N.nModified} modified residues mapped to their parent (MSE → MET)`,
	{ x: M, y: 5.8, w: CW, h: 0.8, fontSize: 14, color: C.accent6 });
	s.addNotes("About 2 minutes. This is the strongest evidence that the data tests work: a stop-severity test caught a "
		+ "bug in my own deduplication before anything reached the warehouse. The log of the stopped run is kept in "
		+ "docs/evidence. Explain the cause with the dimer example, then the fix and the regression test.");
}

// ---------------------------------------------------------------- 12 limitations, questions
pres.addSection({ title: "Closing" });
{
	const s = pres.addSlide({ masterName: "Title dark", sectionTitle: "Closing" });
	s.addText("Questions?", { placeholder: "title" });
	s.addText("github.com/Peter650-bot/Data_engineering_project", { placeholder: "body" });
	text(s, "Limitations and next steps", { x: M, y: 5.0, w: CW, h: 0.4, fontSize: 16, bold: true, color: C.background1 });
	text(s, "Union label rule (a stricter rule is one column away)   ·   exposure from the deposited chains, not the "
		+ `biological assembly   ·   only ${N.nFamMin} families reach 5 proteins   ·   incremental extraction instead of a `
		+ `full ${N.fullRunMin}-minute download`, { x: M, y: 5.45, w: CW, h: 0.9, fontSize: 15, color: C.background2 });
	s.addNotes("Close with the answer in one sentence: conservation is the clearest marker of cryptic-site residues; "
		+ "they are partly buried rather than buried, and aromatic residues are enriched; the exposure effect depends on "
		+ "the family. Then the limitations, and take questions.");
}

// ---------------------------------------------------------------- write, then theme colors
async function finish() {
	await pres.writeFile({ fileName: OUT });
	const zip = await JSZip.loadAsync(fs.readFileSync(OUT));
	const part = "ppt/theme/theme1.xml";
	const slots = ["dk1", "lt1", "dk2", "lt2", "accent1", "accent2", "accent3", "accent4", "accent5", "accent6", "hlink", "folHlink"];
	const scheme = `<a:clrScheme name="${THEME.name}">` + slots.map((k) => `<a:${k}><a:srgbClr val="${THEME.colors[k]}"/></a:${k}>`).join("") + "</a:clrScheme>";
	let theme = await zip.file(part).async("string");
	theme = theme.replace(/<a:clrScheme\b[\s\S]*?<\/a:clrScheme>/, () => scheme)
		.replace(/(<a:(?:theme|fontScheme)\b[^>]*?\bname=")[^"]*"/g, (_, head) => `${head}${THEME.name}"`);
	if (!theme.includes(scheme)) throw new Error("theme color scheme not found");
	zip.file(part, theme);
	for (const n of Object.keys(zip.files)) {
		if (zip.files[n].dir) { delete zip.files[n]; continue; } // folder entries are not parts
		if (!n.endsWith(".xml")) continue;
		let xml = await zip.file(n).async("string");
		// pptxgenjs ignores the label position on scatter axes: put the tick labels at the plot edges,
		// so the zero lines stay visible without labels running through the points
		if (xml.includes("<c:scatterChart>")) {
			xml = xml.replace(/<c:tickLblPos val="nextTo"\/>/g, '<c:tickLblPos val="low"/>');
			zip.file(n, xml);
		}
		const bad = xml.match(/<a:srgbClr val="((?![0-9A-Fa-f]{6}")[^"]*)"/);
		if (bad) throw new Error(`${n}: color "${bad[1]}" is not hex (a scheme color in a hex-only option)`);
		// pptxgenjs writes <c:crossesAt val="autoZero"/>; the keyword belongs in <c:crosses>
		if (xml.includes('<c:crossesAt val="autoZero"/>')) zip.file(n, xml.replaceAll('<c:crossesAt val="autoZero"/>', '<c:crosses val="autoZero"/>'));
	}
	fs.writeFileSync(OUT, await zip.generateAsync({ type: "nodebuffer", compression: "DEFLATE" }));
	console.log(`wrote ${path.relative(ROOT, OUT)} (${pres.slides.length} slides)`);
}
finish().catch((e) => { console.error(e); process.exit(1); });
