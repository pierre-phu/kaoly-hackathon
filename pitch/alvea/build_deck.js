// Deck Alvéa - finale du hackathon Kaoly (Brévane 2.0). Charte « Ciel de nuit » (nuit, miel, ivoire), d'îlot en îlot.
//   cd pitch/alvea && npm install && node build_deck.js      -> Alvea_Brevane.pptx
// Déroulé (3 min) : 40 s problèmes (partie 1 -> tour de contrôle /ceo, partie 2 -> démo) · 1 min 30 démo sans slide ·
// 30 s KPIs (partie 3) · 20 s vente (partie 4).
// Chiffres : export du 1er décembre 2026 (analyses/pitch_kpis.py, brain) et replay des tournées de Paris (src/van/replay.py,
// web/replay.json). Le prix est une proposition commerciale : il se règle dans PRICE.
const pptxgen = require("pptxgenjs");
const path = require("path");

const A = (f) => path.join(__dirname, "assets", f);
const NUIT = "202C38", MIEL = "F5A900", IVOIRE = "F8F5EE";
const HEAD = "Sora SemiBold", BODY = "Inter"; // Sora n'existe qu'en Regular et SemiBold : jamais bold sur HEAD

const PRICE = { setup: 9500, brainPerEmployee: 15, employees: 150, agentMonthly: 1500, successPct: 5 };
const INVOICES = 318000, RENEWALS = 306000, CONTRACTS = 120000, WARRANTIES = 28000; // € par an (renouvellements : 223 contrats échus)
const PROCESSES = 12, CASH_UNPAID = 1100000, LEAK_CHECKS = 507000, VISION = CASH_UNPAID + LEAK_CHECKS;
const GAIN_YEAR = INVOICES + RENEWALS + CONTRACTS + WARRANTIES;
const brainMonthly = PRICE.brainPerEmployee * PRICE.employees;
const monthly = brainMonthly + PRICE.agentMonthly;
const year1 = PRICE.setup + monthly * 12 + Math.round(INVOICES * PRICE.successPct / 100);
const payback = Math.ceil(year1 / (GAIN_YEAR / 12));
const eur = (n) => "€" + Math.round(n).toLocaleString("en-US");
const k = (n) => "€" + Math.round(n / 1000) + "k";
const m = (n) => "€" + (Math.round(n / 100000) / 10).toFixed(1) + "M";

// Replay des tournées de Paris, sept.-nov. 2026 (web/replay.json, bloc « study ») : historique contre optimisé.
const ROUTE = { histMin: 348346, optMin: 244307, histKm: 99131, optKm: 63794, p1Hist2h: 81, p1Opt2h: 98, visits: 5215 };
const routePct = Math.round(100 * (ROUTE.histMin - ROUTE.optMin) / ROUTE.histMin);
const kmPct = Math.round(100 * (ROUTE.histKm - ROUTE.optKm) / ROUTE.histKm);
const histH = Math.round(ROUTE.histMin / 60);

const pres = new pptxgen();
pres.layout = "LAYOUT_16x9"; // 10 x 5.625 in
pres.title = "Alvéa · Brévane 2.0";
pres.author = "Alvéa";
pres.theme = { headFontFace: HEAD, bodyFontFace: BODY };
pres.defineSlideMaster({ title: "NIGHT", background: { path: A("bg.png") } });
// Slides des parties : le petit logo vit dans la mise en page (une seule image dans le fichier, au lieu d'une par slide).
pres.defineSlideMaster({ title: "PART", background: { path: A("bg.png") },
  objects: [{ image: { path: A("logo-alvea-ivoire.png"), x: 0.3, y: 0.18, w: 0.9, h: 0.51 } }] });

const T = (o) => Object.assign({ isTextBox: true, margin: 0, fontFace: BODY, color: IVOIRE }, o);
const PARTS = 4;

function hex(s, x, y, size, { fill = false, line = MIEL, lineTr = 0, label = "", labelColor, fontSize = 11 } = {}) {
  s.addShape(pres.shapes.HEXAGON, { x, y, w: size, h: size * 0.9, rotate: 90,
    fill: fill ? { color: MIEL } : { color: NUIT, transparency: 100 }, line: { color: line, transparency: lineTr, width: 1.25 } });
  if (label !== "") s.addText(String(label), T({ x, y, w: size, h: size * 0.9, fontSize, bold: false, fontFace: HEAD,
    align: "center", valign: "middle", color: labelColor || (fill ? NUIT : MIEL) }));
}
// Boutons du bas : une alvéole par partie (en cours : miel plein ; vues : contour miel ; à venir : ivoire 45 %).
function buttons(s, current) {
  const size = 0.26, gap = 0.12, w = PARTS * size + (PARTS - 1) * gap, x0 = (10 - w) / 2;
  for (let i = 1; i <= PARTS; i++) {
    const x = x0 + (i - 1) * (size + gap);
    if (i === current) hex(s, x, 5.2, size, { fill: true, label: i, fontSize: 8 });
    else if (i < current) hex(s, x, 5.2, size, { label: i, fontSize: 8 });
    else hex(s, x, 5.2, size, { line: IVOIRE, lineTr: 55, label: i, labelColor: IVOIRE, fontSize: 8 });
  }
}
// Plaque d'îlot : coins coupés, ivoire 6 %, contour ivoire 14 % (miel pour l'îlot en cours).
function plaque(s, x, y, w, h, current = false) {
  const c = 0.14;
  s.addShape(pres.shapes.CUSTOM_GEOMETRY, { x, y, w, h, fill: { color: IVOIRE, transparency: 94 },
    line: current ? { color: MIEL, width: 1.5 } : { color: IVOIRE, transparency: 86, width: 1 },
    points: [{ x: c, y: 0 }, { x: w - c, y: 0 }, { x: w, y: c }, { x: w, y: h - c }, { x: w - c, y: h }, { x: c, y: h },
      { x: 0, y: h - c }, { x: 0, y: c }, { close: true }] });
}
function header(s, n, thesisTitle, thesis) {
  hex(s, 0.55, 0.85, 0.34, { fill: true, label: n });
  s.addText(`PART ${n}`, T({ x: 1.0, y: 0.85, w: 3, h: 0.31, fontSize: 12, bold: true, charSpacing: 4, transparency: 30, valign: "middle" }));
  s.addText(thesisTitle, T({ x: 0.55, y: 1.25, w: 8.9, h: 0.6, fontSize: 30, bold: false, fontFace: HEAD }));
  if (thesis) s.addText(thesis, T({ x: 0.55, y: 1.85, w: 8.9, h: 0.35, fontSize: 16, transparency: 15 }));
  buttons(s, n);
}
function source(s, text) { s.addText(text, T({ x: 0.55, y: 4.88, w: 8.9, h: 0.22, fontSize: 9, bold: true, color: MIEL })); }
// Constellation discrète : une alvéole en points reliés.
function constellation(s, cx, cy, r) {
  const pts = [...Array(6)].map((_, i) => [cx + r * Math.cos(Math.PI / 6 + i * Math.PI / 3), cy + r * Math.sin(Math.PI / 6 + i * Math.PI / 3) * 0.95]);
  pts.forEach(([x, y], i) => {
    const [x2, y2] = pts[(i + 1) % 6];
    s.addShape(pres.shapes.LINE, { x: Math.min(x, x2), y: Math.min(y, y2), w: Math.abs(x2 - x) || 0.001, h: Math.abs(y2 - y) || 0.001,
      flipH: (x2 < x) !== (y2 < y), line: { color: IVOIRE, transparency: 90, width: 0.75 } });
    s.addShape(pres.shapes.OVAL, { x: x - 0.025, y: y - 0.025, w: 0.05, h: 0.05, fill: { color: IVOIRE, transparency: 78 }, line: { color: IVOIRE, transparency: 100 } });
  });
}

// ------------------------------------------------------------------------------------------------------------ titre
let s = pres.addSlide({ masterName: "NIGHT" });
constellation(s, 1.4, 4.4, 0.35); constellation(s, 8.6, 1.1, 0.3); constellation(s, 9.08, 1.38, 0.3);
s.addImage({ path: A("logo-alvea-ivoire.png"), x: 3.6, y: 0.75, w: 2.8, h: 1.59 });
s.addText("Brévane 2.0", T({ x: 0.5, y: 2.5, w: 9, h: 0.75, fontSize: 40, bold: false, fontFace: HEAD, align: "center" }));
s.addText("A memory for the company, and a tool that rides with every technician",
  T({ x: 0.5, y: 3.35, w: 9, h: 0.4, fontSize: 16, align: "center", transparency: 15 }));
s.addText("Kaoly Hackathon · Paris, 19 December 2026", T({ x: 0.5, y: 4.55, w: 9, h: 0.3, fontSize: 11, bold: true, align: "center", color: MIEL }));
s.addNotes("On enchaîne directement sur la partie 1.");

// ------------------------------------------------------------------------------------------------------------ 1
s = pres.addSlide({ masterName: "PART" });
header(s, 1, "Your data lives in two companies", "Paris and Lyon never merged. We built an ecosystem that structures your data.");
plaque(s, 0.55, 2.4, 4.2, 2.35);
[[k(INVOICES), "a year of visits never invoiced"],
 ["€306k", "a year of contracts that expired, never renewed"],
 ["70%", "of manufacturer warranties never claimed"]].forEach(([v, l], i) => {
  const y = 2.55 + i * 0.7;
  s.addText(v, T({ x: 0.8, y, w: 1.45, h: 0.6, fontSize: 24, bold: false, fontFace: HEAD, color: MIEL, valign: "middle" }));
  s.addText(l, T({ x: 2.3, y, w: 2.3, h: 0.6, fontSize: 11.5, valign: "middle", transparency: 10 }));
});
["Sellsy · Sage", "EBP · paper slips", "Emails · calls · app"].forEach((t, i) => {
  const y = 2.45 + i * 0.78;
  s.addText(t, T({ x: 5.05, y, w: 1.55, h: 0.55, fontSize: 10.5, align: "center", valign: "middle", transparency: 15 }));
  s.addShape(pres.shapes.LINE, { x: 6.65, y: Math.min(y + 0.27, 3.5), w: 0.35, h: Math.abs(3.5 - (y + 0.27)) || 0.001,
    flipV: y + 0.27 > 3.5, line: { color: IVOIRE, transparency: 65, width: 1 } });
});
plaque(s, 7.0, 2.95, 2.45, 1.1, true);
s.addText([{ text: "Company brain", options: { bold: false, fontFace: HEAD, fontSize: 15, breakLine: true } },
  { text: "→ the control tower", options: { fontSize: 11, color: MIEL, bold: true } }],
  T({ x: 7.1, y: 3.0, w: 2.25, h: 1.0, align: "center", valign: "middle" }));
source(s, "Source: Brévane export of 1 Dec 2026 · company brain (interventions, invoices, contracts, warranty claims)");
s.addNotes(`~15 s, puis on bascule sur la tour de contrôle (/ceo) ~10 s.
« Premier problème : vos données vivent dans deux entreprises. Paris et Lyon n'ont jamais été fusionnés, et personne ne voit ce que chaque client doit encore ou devrait payer : 318 k€ par an d'interventions jamais facturées, 306 k€ par an de contrats échus que personne n'a renouvelés, 70 % des garanties fabricant jamais réclamées. Nous avons construit un écosystème qui structure vos données. Le premier résultat, c'est la tour de contrôle : tous vos techniciens, toutes les interventions, en direct. »`);

// ------------------------------------------------------------------------------------------------------------ 2
s = pres.addSlide({ masterName: "PART" });
header(s, 2, "Three leaks, every day, in the van", "Each one starts or ends with the technician.");
[[`${routePct}%`, `of driving time avoidable (${histH.toLocaleString("en-US")} h in one quarter, Paris)`, "replay of Sept-Nov 2026 rounds"],
 ["5,884", "return visits a year, about 10,000 technician hours", "export of 1 Dec 2026, last 12 months"],
 ["16.5", "days to invoice a visit in Lyon (2.5 in Paris)", "export of 1 Dec 2026, last 12 months"]].forEach(([v, l, src], i) => {
  const x = 0.55 + i * 3.02;
  plaque(s, x, 2.4, 2.85, 2.35, i === 2);
  s.addText(v, T({ x: x + 0.15, y: 2.55, w: 2.55, h: 0.95, fontSize: 40, bold: false, fontFace: HEAD, color: MIEL, align: "center", valign: "middle" }));
  s.addText(l, T({ x: x + 0.2, y: 3.5, w: 2.45, h: 0.75, fontSize: 13, align: "center", valign: "top" }));
  s.addText(src, T({ x: x + 0.15, y: 4.3, w: 2.55, h: 0.3, fontSize: 9, bold: true, color: MIEL, align: "center" }));
});
source(s, "So we built the tool that rides with the technician, from the client's email to the invoice.");
s.addNotes(`~15 s, puis démo (1 min 30, sans slide).
« Deuxième problème, fonctionnel. Trois fuites, tous les jours, dans la camionnette : 30 % du temps de route évitable ; 5 884 visites de retour par an, environ 10 000 heures de techniciens ; et 16,5 jours pour facturer une intervention à Lyon, contre 2,5 à Paris. D'où l'outil que nous avons construit : il accompagne le technicien au jour le jour, du mail du client à la facture. »
Pendant la démo, quand la pop-up de renouvellement apparaît : « Le contrat de ce client est échu. Le technicien le propose à voix haute ; si le client dit oui, le renouvellement part tout de suite. 223 contrats échus jamais renouvelés, 306 k€ par an. »`);

// ------------------------------------------------------------------------------------------------------------ 3
s = pres.addSlide({ masterName: "PART" });
header(s, 3, "Replayed on Brévane's own data", "What the last months would have looked like with the app.");
plaque(s, 0.55, 2.4, 3.6, 2.35, true);
s.addText(k(GAIN_YEAR), T({ x: 0.7, y: 2.45, w: 3.3, h: 0.95, fontSize: 54, bold: false, fontFace: HEAD, color: MIEL, align: "center", valign: "middle" }));
s.addText("a year recovered", T({ x: 0.7, y: 3.38, w: 3.3, h: 0.35, fontSize: 15, bold: true, align: "center" }));
s.addText(`invoices ${k(INVOICES)} · renewals ${k(RENEWALS)} · new contracts ${k(CONTRACTS)} · warranties ${k(WARRANTIES)}`,
  T({ x: 0.7, y: 3.73, w: 3.3, h: 0.5, fontSize: 10, transparency: 20, align: "center" }));
s.addText("+ invoice sent on site, not 16.5 days later", T({ x: 0.7, y: 4.27, w: 3.3, h: 0.3, fontSize: 10.5, bold: true, color: MIEL, align: "center" }));
[[`−${routePct}%`, `driving time, −${kmPct}% km`, `${ROUTE.visits.toLocaleString("en-US")} real Paris visits, Sept-Nov`],
 [`${ROUTE.p1Hist2h}→${ROUTE.p1Opt2h}%`, "urgent calls reached within 2 h", "same replay, same team"],
 ["~10,000 h", "of return visits a year to avoid", "≈ 6 technicians, without hiring"]].forEach(([v, l, sub], i) => {
  const y = 2.4 + i * 0.8;
  plaque(s, 4.35, y, 5.1, 0.72);
  s.addText(v, T({ x: 4.55, y, w: 1.75, h: 0.72, fontSize: 22, bold: false, fontFace: HEAD, color: MIEL, valign: "middle" }));
  s.addText([{ text: l, options: { bold: true, breakLine: true } }, { text: sub, options: { fontSize: 9.5, transparency: 35 } }],
    T({ x: 6.35, y, w: 3.0, h: 0.72, fontSize: 12, valign: "middle" }));
});
source(s, "Sources: analyses/pitch_kpis.py (export of 1 Dec 2026, Dec 2025-Nov 2026, 100% of losses avoided) · src/van/replay.py");
s.addNotes(`~30 s.
« On a rejoué les derniers mois de Brévane avec notre outil. 772 k€ récupérés par an : 318 k€ de factures, 306 k€ de contrats renouvelés, 120 k€ de nouveaux contrats, 28 k€ de garanties. Plus des trois quarts du million que demande le plan de sauvegarde. Et la facture part depuis chez le client, plus 16,5 jours plus tard. Sur les vraies tournées de Paris de septembre à novembre, 5 215 visites : 30 % de temps de route en moins, 36 % de kilomètres en moins, et les urgences atteintes en moins de 2 heures passent de 81 à 98 %. Et environ 10 000 heures de visites de retour à éviter, l'équivalent de 6 techniciens, sans embaucher. »
Si on demande : hypothèse 100 % des pertes évitées ; à 50 %, ça reste 386 k€ par an. Renouvellements : 223 contrats échus jamais renouvelés (306 k€ par an) ; le technicien le propose à voix haute pendant la visite. Le replay n'utilise que des informations connues à l'heure de chaque demande.`);

// ------------------------------------------------------------------------------------------------------------ 4
s = pres.addSlide({ masterName: "PART" });
header(s, 4, `Paid back in under ${payback} months`);
plaque(s, 0.55, 2.0, 4.4, 1.95, true);
s.addText("Price, excl. VAT", T({ x: 0.8, y: 2.1, w: 4, h: 0.3, fontSize: 13, bold: false, fontFace: HEAD, color: MIEL }));
s.addText([
  { text: `${eur(PRICE.setup)} setup, once`, options: { bullet: { indent: 12 }, breakLine: true } },
  { text: `Brain: €${PRICE.brainPerEmployee} per employee a month`, options: { bullet: { indent: 12 }, breakLine: true } },
  { text: `Technician agent: ${eur(PRICE.agentMonthly)} a month + ${PRICE.successPct}% of recovered invoices, year 1`, options: { bullet: { indent: 12 } } },
], T({ x: 0.8, y: 2.45, w: 4.0, h: 1.05, fontSize: 12, paraSpaceAfter: 4, valign: "top" }));
s.addText(`Year 1: ${k(year1)} for ${k(GAIN_YEAR)} recovered a year`, T({ x: 0.8, y: 3.5, w: 4.0, h: 0.35, fontSize: 12.5, bold: true }));
plaque(s, 5.15, 2.0, 4.3, 1.95);
s.addText("Why should you sign", T({ x: 5.4, y: 2.1, w: 3.9, h: 0.3, fontSize: 13, bold: false, fontFace: HEAD }));
s.addText([
  { text: "No hiring, no firing: time you can’t hire for", options: { bullet: { indent: 12 }, breakLine: true } },
  { text: "Setup under the €10k court threshold", options: { bullet: { indent: 12 }, breakLine: true } },
  { text: "Our real cost: ~€60 a month of hosting and AI", options: { bullet: { indent: 12 } } },
], T({ x: 5.4, y: 2.45, w: 3.9, h: 1.05, fontSize: 12, paraSpaceAfter: 4, transparency: 5, valign: "top" }));
s.addText("Cash back from the first month", T({ x: 5.4, y: 3.5, w: 3.9, h: 0.35, fontSize: 12.5, bold: true }));
// Vision : le reste des 12 processus repérés, chiffré, pour la prochaine étape (au bureau, sans le technicien).
plaque(s, 0.55, 4.08, 8.9, 0.68);
s.addText("Vision", T({ x: 0.8, y: 4.08, w: 1.1, h: 0.68, fontSize: 15, bold: false, fontFace: HEAD, color: MIEL, valign: "middle" }));
s.addText([
  { text: `${PROCESSES} processes to optimise identified. Next module, at the office: ${m(VISION)} more within reach`, options: { bold: true, fontSize: 12, breakLine: true } },
  { text: `(unpaid-invoice reminders: ${m(CASH_UNPAID)} of cash · leak-check campaign: ${k(LEAK_CHECKS)} · replacement quotes: 650 h a year)`, options: { fontSize: 9.5, transparency: 25 } },
], T({ x: 1.85, y: 4.08, w: 7.45, h: 0.68, valign: "middle" }));
source(s, "Prices: proposal · costs: railway.com/pricing, Claude Haiku 5.5 at $0.10 / $0.50 per million tokens");
s.addNotes(`~20 s.
« Marion : installation à ${eur(PRICE.setup)}, sous le seuil des 10 k€, donc sans l'accord de l'administratrice. Ensuite ${eur(monthly)} par mois, plus ${PRICE.successPct} % des factures qu'on vous fait récupérer la première année. ${k(year1)} la première année pour ${k(GAIN_YEAR)} récupérés par an : remboursé en moins de ${payback} mois. Vous n'embauchez personne, vous ne licenciez personne. Et ce n'est que le début : nous avons repéré 12 processus à optimiser. Le cerveau relie déjà toutes vos données, donc le prochain module, au bureau, vaut encore 1,6 M€ : la relance des impayés, 1,1 M€ de trésorerie sur 1,94 M€ en retard, et 507 k€ de contrôles d'étanchéité à proposer. »
Si on demande la marge : notre coût réel est d'environ 60 € par mois (hébergement et IA) ; le prix paie l'équipe qui supervise les agents et tient les règles à jour.`);

(async () => {
  const out = path.join(__dirname, "Alvea_Brevane.pptx");
  await pres.writeFile({ fileName: out });
  // pptxgenjs écrit des entrées de dossier dans le zip : on les retire (certains services refusent le fichier sinon).
  const { execFileSync } = require("child_process");
  execFileSync("python", ["-c", `import zipfile,shutil,sys
s=sys.argv[1]; t=s+'.tmp'
with zipfile.ZipFile(s) as a, zipfile.ZipFile(t,'w',zipfile.ZIP_DEFLATED) as b:
    [b.writestr(i.filename, a.read(i.filename)) for i in a.infolist() if not i.filename.endswith('/')]
shutil.move(t,s)`, out]);
  console.log("ok", out, { year1, monthly, payback, routePct, kmPct, histH });
})();
