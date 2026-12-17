// Pitch deck generator (rehearsal: Nordelec, fictional).
//   cd pitch/deck && npm install && node build_deck.js   -> pitch_deck.pptx
// On the day: edit the DATA block below with the real company's numbers (from
// reports/<company>_opportunities.json) and rebuild, or edit the .pptx directly.

const path = require("path");
const pptxgen = require("pptxgenjs");
const { applyTheme } = require("./apply_theme.js");

// --------------------------------------------------------------------------- //
// DATA: everything company-specific lives here
// --------------------------------------------------------------------------- //
const DATA = {
  company: "Nordelec",
  team: "Thomas Phu · Pierre Phu",
  event: "Kaoly hackathon · 19 December 2026",
  footer: "REHEARSAL · fictional company, synthetic data",
  headline: "€434k a year freed up, starting Monday",
  quote: "We're growing, but admin is growing faster than sales. The order desk spends its days " +
         "re-typing orders that arrive by email. Cash is tight; some customers pay very late. " +
         "And every Monday we spend hours rebuilding the same Excel sheets.",
  quoteBy: "CEO, Nordelec",
  stats: [
    { value: "3,822", label: "orders a year arrive by email and are re-typed by hand", source: "ERP orders, 2024–2025" },
    { value: "€286k", label: "overdue and unpaid at year end; 30% of invoices paid late", source: "Accounting export" },
    { value: "€437k", label: "of orders a year wait on backorder; 77% on just 15 products", source: "ERP order lines" },
    { value: "2,952 h", label: "a year spent rebuilding Excel reports across 3 teams", source: "Timesheets 2025" },
  ],
  // net € per year, base scenario
  opportunities: [
    ["Support copilot", 121486],
    ["KPI dashboard + ask-your-data", 101560],
    ["Quote drafting assistant", 72688],
    ["Stock forecasting + reorder alerts", 58073],
    ["Payment risk + automated dunning", 47974],
    ["Email order agent", 31803],
  ],
  hoursFreed: "9,038 h",
  fte: "5.6",
  scenarios: [
    { name: "Conservative", value: "€257k", note: "60% of base effect" },
    { name: "Base", value: "€434k", note: "Measured hours × stated rates" },
    { name: "Ambitious", value: "€565k", note: "130% of base effect" },
  ],
  build: "€82k",
  payback: "under 6 months",
  cash: "€69k",
  safety: { wrong: "1", of: "150", reviewed: "36%" },
  plan: [
    { when: "Month 1", what: "Email order agent\nSupport copilot", why: "What the CEO named first; visible in week 2" },
    { when: "Month 2", what: "Cash collection\nLive KPI dashboard", why: "Cash and the Monday Excel, gone" },
    { when: "Month 3", what: "Stock forecasting\nQuote pilot", why: "Needs 2 months of clean data first" },
  ],
  people: [
    { who: "Order desk", before: "Re-types every emailed order (18 min each)", after: "Validates drafts in 2 min, handles exceptions" },
    { who: "Support", before: "Copies invoices, answers \"where is my order\"", after: "Spends time on defects and technical questions" },
    { who: "CEO", before: "Waits for Monday's Excel", after: "Asks the data, any time" },
  ],
  close: "Pick one. We start on email orders on Monday.",
};

// --------------------------------------------------------------------------- //
// Theme: night slate + electric amber (electrical distributor)
// --------------------------------------------------------------------------- //
const THEME = {
  name: "Hackathon Amber",
  headFontFace: "Arial",
  bodyFontFace: "Calibri",
  colors: {
    dk1: "1B2430", lt1: "FFFFFF", dk2: "4A5868", lt2: "F2F4F7",
    accent1: "F2A900", accent2: "2E86AB", accent3: "8A97A6", accent4: "D64545",
    accent5: "3BA272", accent6: "6A4CE2", hlink: "2E86AB", folHlink: "6A4CE2",
  },
};
const HEX = THEME.colors;

const pres = new pptxgen();
pres.layout = "LAYOUT_16x9"; // 10 x 5.625 in
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
pres.title = `${DATA.company}: AI-native roadmap`;
pres.author = "Kaoly hackathon team";
const C = pres.SchemeColor;

// Layouts ------------------------------------------------------------------- //
pres.defineSlideMaster({
  title: "DARK",
  background: { color: C.text1 },
  objects: [
    { text: { text: DATA.footer, options: { x: 0.5, y: 5.2, w: 6, h: 0.25, fontSize: 9, color: C.accent3, margin: 0 } } },
  ],
  slideNumber: { x: 9.0, y: 5.2, w: 0.5, h: 0.25, fontSize: 9, color: C.accent3, align: "right" },
  placeholders: [],
});
pres.defineSlideMaster({
  title: "LIGHT",
  background: { color: C.background1 },
  objects: [
    { text: { text: DATA.footer, options: { x: 0.5, y: 5.2, w: 6, h: 0.25, fontSize: 9, color: C.accent3, margin: 0 } } },
  ],
  slideNumber: { x: 9.0, y: 5.2, w: 0.5, h: 0.25, fontSize: 9, color: C.accent3, align: "right" },
  placeholders: [
    { placeholder: { options: { name: "title", type: "title", x: 0.5, y: 0.35, w: 9, h: 0.7, fontSize: 28, bold: true,
                                color: C.text1, fontFace: THEME.headFontFace, margin: 0, valign: "top" },
                     text: "Title" } },
  ],
});

// Helpers ------------------------------------------------------------------- //
const box = (o) => Object.assign({ isTextBox: true, margin: 0 }, o);

const TITLE = { x: 0.5, y: 0.4, w: 9, h: 0.7, fontSize: 28, bold: true, fontFace: THEME.headFontFace, margin: 0, valign: "top" };
function title(slide, text) {
  slide.addText(text, Object.assign({ placeholder: "title", color: C.text1 }, TITLE));
}

function kicker(slide, text, dark = false) {
  slide.addText(text.toUpperCase(), box({ x: 0.5, y: 0.12, w: 9, h: 0.22, fontSize: 10, bold: true, charSpacing: 2,
                                          color: dark ? C.accent1 : C.accent2, objectName: "Kicker" }));
}

function badge(slide, x, y, label, size = 0.5) {
  slide.addShape(pres.shapes.OVAL, { x, y, w: size, h: size, fill: { color: C.accent1 }, line: { color: C.accent1 },
                                     objectName: `Badge ${label}` });
  slide.addText(label, box({ x, y, w: size, h: size, align: "center", valign: "middle", fontSize: 14, bold: true,
                              color: C.text1, fontFace: THEME.headFontFace }));
}

function card(slide, x, y, w, h, name, fill = C.background2) {
  slide.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.08, fill: { color: fill },
                                                  line: { color: fill }, objectName: name });
}

// 1. Title ------------------------------------------------------------------ //
pres.addSection({ title: "Opening" });
let s = pres.addSlide({ masterName: "DARK", sectionTitle: "Opening" });
s.addText(`${DATA.company}, AI-native`, box({ x: 0.5, y: 1.85, w: 9, h: 0.9, fontSize: 44, bold: true, color: C.background1,
                                                fontFace: THEME.headFontFace, objectName: "Title" }));
s.addText(DATA.headline, box({ x: 0.5, y: 2.8, w: 9, h: 0.5, fontSize: 22, color: C.accent1, objectName: "Headline" }));
s.addText([{ text: DATA.team, options: { breakLine: true } }, { text: DATA.event }],
          box({ x: 0.5, y: 3.9, w: 9, h: 0.6, fontSize: 14, color: C.accent3, objectName: "Team" }));
s.addNotes("10 seconds. Say the promise in one breath: the company name, the euro number, and 'starting Monday'.");

// 2. CEO quote --------------------------------------------------------------- //
s = pres.addSlide({ masterName: "DARK", sectionTitle: "Opening" });
s.addText("“", box({ x: 0.4, y: 0.3, w: 1.2, h: 1.3, fontSize: 120, bold: true, color: C.accent1,
                          fontFace: "Cambria", objectName: "Quote mark" }));
s.addText(DATA.quote, box({ x: 1.3, y: 1.15, w: 7.9, h: 2.7, fontSize: 24, italic: true, color: C.background1,
                            valign: "top", paraSpaceAfter: 6, objectName: "Quote" }));
s.addText(`— ${DATA.quoteBy}`, box({ x: 1.3, y: 4.05, w: 7.9, h: 0.35, fontSize: 14, color: C.accent3, objectName: "Quote by" }));
s.addNotes("20 seconds. Read the quote slowly, then: 'We spent the morning checking every sentence of this against your data.' " +
           "On the day, use the CEO's exact words from the interview.");

// 3. What the data says ------------------------------------------------------ //
pres.addSection({ title: "Diagnosis" });
s = pres.addSlide({ masterName: "LIGHT", sectionTitle: "Diagnosis" });
kicker(s, "What your data says");
title(s, "The numbers behind every sentence");
DATA.stats.forEach((st, i) => {
  const x = 0.5 + i * 2.3, y = 1.35, w = 2.1, h = 3.4;
  card(s, x, y, w, h, `Stat card ${i + 1}`);
  s.addText(st.value, box({ x: x + 0.2, y: y + 0.3, w: w - 0.4, h: 0.8, fontSize: 32, bold: true, color: C.text1,
                             fontFace: THEME.headFontFace, objectName: `Stat ${i + 1}` }));
  s.addShape(pres.shapes.OVAL, { x: x + 0.2, y: y + 1.2, w: 0.14, h: 0.14, fill: { color: C.accent1 }, line: { color: C.accent1 } });
  s.addText(st.label, box({ x: x + 0.2, y: y + 1.45, w: w - 0.4, h: 1.3, fontSize: 14, color: C.text1, valign: "top" }));
  s.addText(st.source, box({ x: x + 0.2, y: y + h - 0.45, w: w - 0.4, h: 0.3, fontSize: 10, color: C.text2 }));
});
s.addNotes("40 seconds. One sentence per card, and link each to the quote: re-typing, late payers, stock-outs, Excel. " +
           "Sources are on the cards; the full report is open in a tab if the jury asks.");

// 4. The map ---------------------------------------------------------------- //
s = pres.addSlide({ masterName: "LIGHT", sectionTitle: "Diagnosis" });
kicker(s, "The map");
title(s, "Six AI projects, €434k a year net");
s.addChart(pres.charts.BAR, [{ name: "Net € per year", labels: DATA.opportunities.map((o) => o[0]),
                               values: DATA.opportunities.map((o) => o[1]) }], {
  x: 0.4, y: 1.2, w: 6.0, h: 3.8, barDir: "bar", catAxisOrientation: "maxMin",
  chartColors: [HEX.accent1], barGapWidthPct: 45,
  showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: "€#,##0", dataLabelColor: HEX.dk1, dataLabelFontSize: 11,
  dataLabelFontFace: "+mn-lt",
  catAxisLabelColor: HEX.dk1, catAxisLabelFontSize: 12, catAxisLabelFontFace: "+mn-lt", catAxisLineShow: false,
  valAxisHidden: true, valGridLine: { style: "none" }, catGridLine: { style: "none" }, valAxisMaxVal: 150000,
  showLegend: false, showTitle: false, objectName: "Opportunity chart",
});
card(s, 6.7, 1.35, 2.8, 3.4, "Map commentary");
s.addText([
  { text: DATA.hoursFreed, options: { fontSize: 28, bold: true, color: C.text1, fontFace: THEME.headFontFace, breakLine: true } },
  { text: `freed a year, ${DATA.fte} full-time people`, options: { fontSize: 14, color: C.text1, breakLine: true } },
  { text: " ", options: { fontSize: 10, breakLine: true } },
  { text: "Every number comes from your own files. Every assumption is written down and can be challenged.",
    options: { fontSize: 14, color: C.text2 } },
], box({ x: 6.95, y: 1.6, w: 2.3, h: 2.9, valign: "top", objectName: "Map text" }));
s.addNotes("30 seconds. 'We mapped every process in your data. Here is what AI is worth, project by project.' " +
           "Don't read the bars. Point at the one the CEO named first, even if it isn't the biggest.");

// 5. Live demo --------------------------------------------------------------- //
pres.addSection({ title: "Demo" });
s = pres.addSlide({ masterName: "DARK", sectionTitle: "Demo" });
kicker(s, "Live demo", true);
s.addText("Email to ERP order, in seconds", box(Object.assign({}, TITLE, { color: C.background1 })));
const steps = [["1", "Email arrives", "Free text, product names, no codes"],
               ["2", "AI drafts it", "Customer, products, quantities matched to your catalogue"],
               ["3", "Human validates", "One click, or fixes the flagged line"]];
steps.forEach(([n, head, sub], i) => {
  const x = 0.5 + i * 3.1;
  card(s, x, 1.6, 2.7, 2.2, `Demo step ${n}`, C.text2);
  badge(s, x + 0.25, 1.85, n);
  s.addText(head, box({ x: x + 0.25, y: 2.5, w: 2.2, h: 0.4, fontSize: 18, bold: true, color: C.background1 }));
  s.addText(sub, box({ x: x + 0.25, y: 2.95, w: 2.2, h: 0.75, fontSize: 14, color: C.background2, valign: "top" }));
  if (i < 2) s.addShape(pres.shapes.RIGHT_ARROW, { x: x + 2.75, y: 2.55, w: 0.3, h: 0.3, fill: { color: C.accent1 },
                                                   line: { color: C.accent1 }, objectName: `Arrow ${i + 1}` });
});
s.addText("Switch to the demo app: tab “Order agent”, then “Ask your data” with the CEO's own question",
          box({ x: 0.5, y: 4.2, w: 9, h: 0.4, fontSize: 14, color: C.accent1 }));
s.addNotes("90 seconds, data teammate. Pre-run every example with paid calls on, then turn them off (⚡ = free replay). " +
           "If anything fails, play the 60-90 s screen recording instead. End with one ask-your-data question the CEO asked in the interview.");

// 6. Why it's safe ----------------------------------------------------------- //
s = pres.addSlide({ masterName: "LIGHT", sectionTitle: "Demo" });
kicker(s, "Why it's safe");
title(s, "AI reads, rules decide, people validate");
const safe = [["1", "AI reads", "The model only reads the email or ticket and pulls out what was asked."],
              ["2", "Rules decide", "Products and customers are matched to your catalogue and history by code, not guessed."],
              ["3", "People validate", "Anything uncertain goes to a person. Invoice and delivery answers come straight from the ERP."]];
safe.forEach(([n, head, body], i) => {
  const y = 1.3 + i * 1.15;
  badge(s, 0.5, y, n);
  s.addText(head, box({ x: 1.2, y: y - 0.02, w: 4.3, h: 0.35, fontSize: 18, bold: true, color: C.text1 }));
  s.addText(body, box({ x: 1.2, y: y + 0.36, w: 4.3, h: 0.65, fontSize: 14, color: C.text2, valign: "top" }));
});
card(s, 6.0, 1.3, 3.5, 3.4, "Safety stat");
s.addText([
  { text: `${DATA.safety.wrong} in ${DATA.safety.of}`, options: { fontSize: 48, bold: true, color: C.text1, fontFace: THEME.headFontFace, breakLine: true } },
  { text: "orders wrong and not flagged, on the test inbox", options: { fontSize: 14, color: C.text1, breakLine: true } },
  { text: " ", options: { fontSize: 10, breakLine: true } },
  { text: `${DATA.safety.reviewed} sent to a person for a check. You choose the trade-off.`, options: { fontSize: 14, color: C.text2 } },
], box({ x: 6.3, y: 1.6, w: 2.9, h: 2.9, valign: "top", objectName: "Safety text" }));
s.addNotes("30 seconds. The startup CEOs will ask 'what if it's wrong?'. Answer before they ask: we measure the errors nobody " +
           "would catch, and the review threshold is the CEO's call.");

// 7. The money --------------------------------------------------------------- //
pres.addSection({ title: "Plan" });
s = pres.addSlide({ masterName: "LIGHT", sectionTitle: "Plan" });
kicker(s, "The money");
title(s, `${DATA.scenarios[1].value} a year, paid back in ${DATA.payback}`);
DATA.scenarios.forEach((sc, i) => {
  const x = 0.5 + i * 3.05, base = i === 1;
  card(s, x, 1.35, 2.85, 2.0, `Scenario ${sc.name}`, base ? C.text1 : C.background2);
  s.addText(sc.name, box({ x: x + 0.25, y: 1.55, w: 2.4, h: 0.3, fontSize: 14, bold: true, color: base ? C.accent1 : C.text2 }));
  s.addText(sc.value, box({ x: x + 0.25, y: 1.9, w: 2.4, h: 0.8, fontSize: 40, bold: true, fontFace: THEME.headFontFace,
                            color: base ? C.background1 : C.text1 }));
  s.addText(sc.note, box({ x: x + 0.25, y: 2.8, w: 2.4, h: 0.35, fontSize: 12, color: base ? C.background2 : C.text2 }));
});
const facts = [[DATA.build, "to build, one-off"], [DATA.payback, "payback, each project"], [DATA.cash, "of cash freed once (late payers)"]];
facts.forEach(([v, l], i) => {
  const x = 0.5 + i * 3.05;
  s.addText([{ text: v, options: { fontSize: 22, bold: true, color: C.text1, fontFace: THEME.headFontFace, breakLine: true } },
             { text: l, options: { fontSize: 14, color: C.text2 } }],
            box({ x: x + 0.25, y: 3.65, w: 2.6, h: 0.9, valign: "top", objectName: `Fact ${i + 1}` }));
});
s.addNotes("30 seconds. Lead with the conservative number if the jury looks sceptical. Net = hours measured in their data × " +
           "automation rate × their hourly cost, plus direct gains, minus running costs. The €69k of cash is one-off and not in the yearly figure.");

// 8. The plan ---------------------------------------------------------------- //
s = pres.addSlide({ masterName: "LIGHT", sectionTitle: "Plan" });
kicker(s, "The plan");
title(s, "90 days, quick wins first");
s.addShape(pres.shapes.LINE, { x: 0.75, y: 1.75, w: 6.1, h: 0, line: { color: C.accent3, width: 2 }, objectName: "Timeline" });
DATA.plan.forEach((p, i) => {
  const x = 0.5 + i * 3.05;
  badge(s, x, 1.5, String(i + 1));
  card(s, x, 2.3, 2.85, 2.4, `Plan ${p.when}`);
  s.addText(p.when.toUpperCase(), box({ x: x + 0.25, y: 2.45, w: 2.4, h: 0.3, fontSize: 12, bold: true, charSpacing: 1, color: C.accent2 }));
  s.addText(p.what, box({ x: x + 0.25, y: 2.8, w: 2.4, h: 0.8, fontSize: 16, bold: true, color: C.text1, valign: "top" }));
  s.addText(p.why, box({ x: x + 0.25, y: 3.75, w: 2.4, h: 0.8, fontSize: 14, color: C.text2, valign: "top" }));
});
s.addNotes("30 seconds. Name an owner at the company for each month if the CEO gave names in the interview.");

// 9. People ------------------------------------------------------------------ //
s = pres.addSlide({ masterName: "LIGHT", sectionTitle: "Plan" });
kicker(s, "What changes for your team");
title(s, `Grow without hiring ${DATA.fte} more people for admin`);
s.addText("Today", box({ x: 2.4, y: 1.25, w: 3.3, h: 0.3, fontSize: 14, bold: true, color: C.text2 }));
s.addText("With AI", box({ x: 6.1, y: 1.25, w: 3.3, h: 0.3, fontSize: 14, bold: true, color: C.accent2 }));
DATA.people.forEach((p, i) => {
  const y = 1.7 + i * 1.05;
  card(s, 0.5, y, 9.0, 0.85, `People row ${i + 1}`);
  s.addText(p.who, box({ x: 0.7, y, w: 1.6, h: 0.85, fontSize: 16, bold: true, color: C.text1, valign: "middle" }));
  s.addText(p.before, box({ x: 2.4, y, w: 3.3, h: 0.85, fontSize: 14, color: C.text2, valign: "middle" }));
  s.addShape(pres.shapes.RIGHT_ARROW, { x: 5.75, y: y + 0.3, w: 0.25, h: 0.25, fill: { color: C.accent1 }, line: { color: C.accent1 } });
  s.addText(p.after, box({ x: 6.1, y, w: 3.2, h: 0.85, fontSize: 14, bold: true, color: C.text1, valign: "middle" }));
});
s.addNotes("15 seconds. No layoffs message, unless the CEO said otherwise: the company is growing, people move from re-typing to customers.");

// 10. Close ------------------------------------------------------------------ //
s = pres.addSlide({ masterName: "DARK", sectionTitle: "Plan" });
s.addText(DATA.close, box({ x: 0.5, y: 1.85, w: 9, h: 1.4, fontSize: 36, bold: true, color: C.background1,
                            fontFace: THEME.headFontFace, valign: "top", objectName: "Close" }));
s.addText(DATA.headline, box({ x: 0.5, y: 3.35, w: 9, h: 0.5, fontSize: 22, color: C.accent1, objectName: "Close headline" }));
s.addText(DATA.team, box({ x: 0.5, y: 4.2, w: 9, h: 0.35, fontSize: 14, color: C.accent3 }));
s.addNotes("10 seconds. Ask for one decision, repeat the headline number, stop talking.");

// --------------------------------------------------------------------------- //
(async () => {
  const out = path.join(__dirname, "pitch_deck.pptx");
  await pres.writeFile({ fileName: out });
  await applyTheme(out, THEME);
  console.log("wrote", out);
})();
