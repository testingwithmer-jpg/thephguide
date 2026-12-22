(() => {
  const $ = s => document.querySelector(s);
  const API = (window.TEST_API || window.COUNTER) + "/api/v0";
  const KEY = "goatcounter-key";
  const nf = new Intl.NumberFormat("en-GB");
  const ACTIONS = { website: "Website", maps: "Map and directions", call: "Phone", email: "Email", whatsapp: "WhatsApp", instagram: "Instagram", article: "Read the article", photo: "Opened a photo", link: "Link in the article" };
  const CONTACT = ["website", "maps", "call", "email", "whatsapp", "instagram", "link"];
  let data = null, csv = [];

  const el = (tag, props = {}, ...kids) => { const n = Object.assign(document.createElement(tag), props); n.append(...kids.filter(k => k != null)); return n; };
  const wait = ms => new Promise(r => setTimeout(r, ms));

  async function api(path, params = {}) {
    const url = `${API}${path}?${new URLSearchParams(params)}`;
    for (let i = 0; i < 4; i++) {
      const res = await fetch(url, { headers: { Authorization: "Bearer " + localStorage.getItem(KEY) } });
      if (res.status === 429) { await wait(1200); continue; }
      if (res.status === 401 || res.status === 403) throw new Error("GoatCounter did not accept this key. Check that it has the \"Read statistics\" permission.");
      if (!res.ok) throw new Error(`GoatCounter answered with an error (${res.status}). Try again in a minute.`);
      return res.json();
    }
    throw new Error("GoatCounter is busy. Try again in a minute.");
  }

  // Dates are Manila days.
  const manila = d => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Manila" }).format(d);
  const shift = (iso, days) => { const d = new Date(iso + "T00:00:00Z"); d.setUTCDate(d.getUTCDate() + days); return d.toISOString().slice(0, 10); };
  const pretty = iso => new Date(iso + "T00:00:00Z").toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
  function range() {
    const today = manila(new Date()), p = $("#period").value;
    if (p === "month") return [today.slice(0, 8) + "01", today];
    if (p === "last") { const end = shift(today.slice(0, 8) + "01", -1); return [end.slice(0, 8) + "01", end]; }
    if (p === "custom") return [$("#from").value || today, $("#to").value || today];
    return [shift(today, 1 - Number(p)), today];
  }

  async function load() {
    const [from, to] = range();
    if (from > to) throw new Error("The first date is after the last date.");
    const when = { start: `${from}T00:00:00+07:00`, end: `${to}T23:00:00+07:00` };
    const hits = [];
    for (let page = 0; page < 20; page++) {
      const q = { ...when, limit: 100, group: "day" };
      if (hits.length) q.exclude_paths = hits.map(h => h.path_id).join(",");
      const r = await api("/stats/hits", q);
      hits.push(...(r.hits || []));
      if (!r.more || !(r.hits || []).length) break;
      await wait(300);
    }
    const refs = await api("/stats/toprefs", { ...when, limit: 25 });
    await wait(300);
    const places = await api("/stats/locations", { ...when, limit: 15 });
    data = { from, to, hits, refs: refs.stats || [], places: places.stats || [] };
  }

  const find = path => data.hits.find(h => h.path === path);
  const count = path => find(path)?.count || 0;
  const taps = id => { const out = {}; for (const h of data.hits) if (h.path.startsWith(`click/${id}/`)) out[h.path.slice(id.length + 7)] = h.count; return out; };
  const contact = t => CONTACT.reduce((s, k) => s + (t[k] || 0), 0);
  const rate = (a, b) => b ? (a / b * 100).toFixed(1) + "%" : "0%";
  const days = () => { const out = []; for (let d = data.from; d <= data.to; d = shift(d, 1)) out.push(d); return out; };
  const daily = hits => { const m = {}; for (const h of hits) for (const s of h.stats || []) m[s.day] = (m[s.day] || 0) + s.daily; return days().map(d => ({ day: d, n: m[d] || 0 })); };

  function table(head, rows, file) {
    if (file) csv.push([file], head, ...rows.map(r => r.map(c => c?.textContent ?? c)), []);
    return el("div", { className: "table-wrap" }, el("table", {},
      el("thead", {}, el("tr", {}, ...head.map((h, i) => el("th", { textContent: h, className: i ? "n" : "" })))),
      el("tbody", {}, ...rows.map(r => el("tr", {}, ...r.map((c, i) => el("td", { className: i ? "n" : "" }, typeof c === "number" ? nf.format(c) : c)))))));
  }
  function totals(items) {
    return el("dl", { className: "totals" }, ...items.map(([k, v]) => el("div", {}, el("dt", { textContent: k }), el("dd", { textContent: typeof v === "number" ? nf.format(v) : v }))));
  }
  function chart(points, unit) {
    const W = 1000, H = 230, L = 44, B = 26, max = Math.max(4, ...points.map(p => p.n)), step = (W - L) / points.length, NS = "http://www.w3.org/2000/svg";
    const s = (t, a, txt) => { const n = document.createElementNS(NS, t); for (const k in a) n.setAttribute(k, a[k]); if (txt != null) n.textContent = txt; return n; };
    const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img", "aria-label": `${unit} per day` });
    const y = v => H - B - (H - B - 12) * v / max;
    for (const v of [0, Math.round(max / 2), max]) { svg.append(s("line", { x1: L, x2: W, y1: y(v), y2: y(v) }), s("text", { x: L - 8, y: y(v) + 4, "text-anchor": "end" }, nf.format(v))); }
    const every = Math.ceil(points.length / 8);
    points.forEach((p, i) => {
      const w = Math.max(2, Math.min(step - 2, 40)), x = L + step * i + (step - w) / 2;
      const r = s("rect", { x, y: y(p.n), width: w, height: Math.max(0, H - B - y(p.n)), class: "bar-v" });
      const hit = s("rect", { x: L + step * i, y: 0, width: step, height: H - B, fill: "transparent" });
      hit.addEventListener("pointermove", e => { tip.hidden = false; tip.textContent = `${pretty(p.day)}: ${nf.format(p.n)} ${unit}`; tip.style.left = Math.min(e.clientX + 12, innerWidth - 230) + "px"; tip.style.top = e.clientY - 38 + "px"; });
      hit.addEventListener("pointerleave", () => { tip.hidden = true; });
      svg.append(r, hit);
      if (i % every === 0) svg.append(s("text", { x: L + step * i + step / 2, y: H - 6, "text-anchor": "middle" }, p.day.slice(8) + "/" + p.day.slice(5, 7)));
    });
    return svg;
  }
  const tip = el("div", { className: "tip", hidden: true });
  document.body.append(tip);

  function heading(title, sub) {
    const logo = el("p", { className: "logo" }); logo.innerHTML = "The PH Guide";
    csv = [[title], [`${data.from} to ${data.to}`], []];
    return el("div", { className: "report-head" }, el("div", {}, el("h2", { textContent: title, style: "margin:0;font-size:1.75rem" }), el("p", { textContent: `${sub}, ${pretty(data.from)} to ${pretty(data.to)}` })), logo);
  }
  const AI = /chatgpt|openai|perplexity|claude\.ai|copilot|gemini/i;

  function whole() {
    const pages = data.hits.filter(h => !h.event);
    const visits = pages.reduce((s, h) => s + h.count, 0);
    const rows = CATALOGUE.map(c => { const t = taps(c.id), seen = count("seen/" + c.id); return { c, t, seen, n: contact(t) }; }).filter(r => r.seen || r.n);
    const ai = data.refs.filter(r => AI.test(r.name)).reduce((s, r) => s + r.count, 0);
    const out = [heading("Website report", "The PH Guide"),
      totals([["Page visits", visits], ["Listing views", rows.reduce((s, r) => s + r.seen, 0)], ["Taps to businesses", rows.reduce((s, r) => s + r.n, 0)], ["Visits from AI assistants", ai]]),
      el("h2", { textContent: "Page visits per day" }), chart(daily(pages), "visits")];
    csv.push(["Page visits", visits], ["Visits from AI assistants", ai], []);
    for (const list of [...new Set(rows.map(r => r.c.list))]) {
      out.push(el("h2", { textContent: list }), table(["Business", "Seen", "Taps", "Tap rate"],
        rows.filter(r => r.c.list === list).sort((a, b) => b.n - a.n || b.seen - a.seen).map(r => [el("button", { textContent: r.c.name, onclick: () => { $("#who").value = r.c.id; show(); scrollTo(0, 0); } }), r.seen, r.n, rate(r.n, r.seen)]), list));
    }
    out.push(el("h2", { textContent: "Most visited pages" }), table(["Page", "Visits"], pages.slice(0, 20).map(h => [(h.title || h.path).replace(/ \| The PH Guide$/, ""), h.count]), "Most visited pages"),
      el("div", { className: "halves" },
        el("div", {}, el("h2", { textContent: "Where visitors came from" }), table(["Source", "Visits"], data.refs.slice(0, 15).map(r => [r.name || "Direct or unknown", r.count]), "Sources")),
        el("div", {}, el("h2", { textContent: "Countries" }), table(["Country", "Visits"], data.places.map(r => [r.name || "Unknown", r.count]), "Countries"))));
    return out;
  }
  function single(id) {
    const c = CATALOGUE.find(x => x.id === id), t = taps(id), seen = count("seen/" + id), n = contact(t);
    const clicks = data.hits.filter(h => h.path.startsWith(`click/${id}/`) && CONTACT.includes(h.path.slice(id.length + 7)));
    const page = c.page ? count(c.page) : 0;
    csv.length = 0;
    const out = [heading(c.name, c.list),
      totals([...(c.page ? [["Visits to the page", page]] : []), ["People who saw it", seen], ["Taps to the business", n], ["Tap rate", rate(n, seen)]]),
      el("h2", { textContent: "People who saw it, per day" }), chart(daily([find("seen/" + id)].filter(Boolean)), "views"),
      el("h2", { textContent: "Taps to the business, per day" }), chart(daily(clicks), "taps"),
      el("h2", { textContent: "What people tapped" })];
    csv.push(["Visits to the page", page], ["People who saw it", seen], ["Taps to the business", n], []);
    const rows = Object.entries(t).sort((a, b) => b[1] - a[1]).map(([k, v]) => [ACTIONS[k] || k, v]);
    out.push(rows.length ? table(["Button", "Taps"], rows, "What people tapped") : el("p", { textContent: "No taps in this period." }));
    out.push(el("p", { className: "note", textContent: "\"Saw it\" means the listing was on screen for at least one second. Each person is counted once per visit." }));
    return out;
  }
  function show() { $("#report").replaceChildren(...($("#who").value ? single($("#who").value) : whole())); }

  async function go() {
    $("#status").textContent = "Loading counts";
    try {
      await load();
      $("#status").textContent = data.hits.length ? "" : "No visits counted in this period yet.";
      show();
    } catch (e) {
      $("#report").replaceChildren();
      $("#status").textContent = e instanceof TypeError ? "Could not reach GoatCounter. Check your connection, and that the account code matches the one in content/site.yml." : e.message;
    }
  }
  function start() {
    const on = !!localStorage.getItem(KEY);
    $("#connect").hidden = on; $("#board").hidden = !on;
    if (on) go();
  }

  for (const list of [...new Set(CATALOGUE.map(c => c.list))]) $("#who").append(el("optgroup", { label: list }, ...CATALOGUE.filter(c => c.list === list).map(c => el("option", { value: c.id, textContent: c.name }))));
  $("#key-form").addEventListener("submit", async e => {
    e.preventDefault(); $("#connect-error").textContent = "";
    localStorage.setItem(KEY, $("#key").value.trim());
    try { await api("/stats/total"); $("#key").value = ""; start(); }
    catch (err) { localStorage.removeItem(KEY); $("#connect-error").textContent = err instanceof TypeError ? "Could not reach GoatCounter. Create the account first, with the code shown in step 1." : err.message; }
  });
  $("#period").addEventListener("change", e => { $("#custom").hidden = e.target.value !== "custom"; });
  $("#range").addEventListener("submit", e => { e.preventDefault(); go(); });
  $("#print").addEventListener("click", () => print());
  $("#forget").addEventListener("click", () => { localStorage.removeItem(KEY); start(); });
  $("#csv").addEventListener("click", () => {
    const text = "\ufeff" + csv.map(r => r.map(c => { let v = String(c ?? ""); if (/^[=+@-]/.test(v)) v = "'" + v; return `"${v.replace(/"/g, '""')}"`; }).join(",")).join("\r\n");
    const a = el("a", { href: URL.createObjectURL(new Blob([text], { type: "text/csv" })), download: `ph-guide-report-${data.from}-to-${data.to}.csv` });
    a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  });
  start();
})();
