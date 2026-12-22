(() => {
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];

  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;

  // Header and menu
  const top = $(".top"), button = $(".menu-button");
  if (top.classList.contains("over")) {
    const paint = () => top.classList.toggle("solid", scrollY > innerHeight * 0.55);
    addEventListener("scroll", paint, { passive: true });
    paint();
  }
  const setMenu = open => {
    top.classList.toggle("open", open);
    button.setAttribute("aria-expanded", open);
    button.textContent = open ? "Close" : "Menu";
    document.documentElement.style.overflow = open ? "hidden" : "";
  };
  button.addEventListener("click", () => setMenu(!top.classList.contains("open")));
  addEventListener("keydown", e => { if (e.key === "Escape") setMenu(false); });

  // Back returns to the previous page on this site, or to the section if the visitor arrived from elsewhere.
  const back = $(".back");
  if (back) back.addEventListener("click", e => {
    let same = false;
    try { same = new URL(document.referrer).origin === location.origin; } catch {}
    if (same && history.length > 1 && !e.metaKey && !e.ctrlKey) { e.preventDefault(); history.back(); }
  });

  // Homepage: each island name brings up its photograph
  const hero = $("[data-hero]");
  if (hero) {
    const names = $$(".names a", hero), pics = $$(".hero-pics > div", hero), line = $(".hero-line", hero);
    let now = 0, held = false;
    const show = i => {
      now = i;
      names.forEach((n, k) => n.classList.toggle("on", k === i));
      pics.forEach((p, k) => p.classList.toggle("on", k === i));
      line.textContent = names[i].dataset.line;
    };
    // The other photographs load once the page is up, so the first one is not slowed down.
    addEventListener("load", () => $$("img", hero).forEach(p => { p.loading = "eager"; }));
    names.forEach((n, i) => {
      // Hover is for a mouse only. On a phone it would swallow the first tap.
      n.addEventListener("pointerenter", e => { if (e.pointerType === "mouse") { held = true; show(i); } });
      n.addEventListener("focus", () => { if (n.matches(":focus-visible")) { held = true; show(i); } });
      // One tap: the photograph comes forward, then the page opens on the same photograph.
      n.addEventListener("click", e => {
        if (still || e.detail === 0 || e.metaKey || e.ctrlKey || !matchMedia("(hover: none)").matches) return;
        e.preventDefault();
        if (hero.classList.contains("going")) return;
        held = true;
        show(i);
        hero.classList.add("going");
        fetch(n.href).catch(() => {});
        setTimeout(() => { location.href = n.href; }, 750);
      });
    });
    // Coming back with the Back button starts the homepage fresh.
    addEventListener("pageshow", () => { hero.classList.remove("going"); held = false; });
    $(".names", hero).addEventListener("pointerleave", () => { held = false; });
    if (!still) setInterval(() => { if (!held && !document.hidden && scrollY < innerHeight) show((now + 1) % names.length); }, 5000);
  }

  // Homepage map: a pin brings up its card
  const cards = $$("[data-card]");
  if (cards.length) {
    const pins = $$("[data-pin]");
    const pick = id => {
      cards.forEach(c => c.classList.toggle("on", c.dataset.card === id));
      pins.forEach(p => p.classList.toggle("on", p.dataset.pin === id));
    };
    pins.forEach(p => {
      ["pointerenter", "focus"].forEach(t => p.addEventListener(t, () => pick(p.dataset.pin)));
      // On a phone the first tap shows the card and the card opens the guide.
      p.addEventListener("click", e => { if (matchMedia("(hover: none)").matches) { e.preventDefault(); pick(p.dataset.pin); } });
    });
  }

  // Counting. Open any page with ?count=off to leave yourself out on this device, ?count=on to undo.
  const code = document.body.dataset.count;
  const store = { get(k) { try { return localStorage.getItem(k); } catch { return null; } }, set(k, v) { try { localStorage.setItem(k, v); } catch {} } };
  const wish = new URLSearchParams(location.search).get("count");
  if (wish) store.set("count", wish);
  const local = /^(localhost|127\.|192\.168\.|10\.)/.test(location.hostname);
  const active = code && store.get("count") !== "off" && !location.pathname.startsWith("/reports") && (!local || window.TEST_COUNT);
  const queue = [];
  let timer = null;
  const send = (path, title, event) => {
    const q = new URLSearchParams({ p: path, t: title, e: event ? "true" : "false", r: event ? "" : document.referrer,
      s: screen.width, b: navigator.webdriver && !window.TEST_COUNT ? 151 : 0, q: event ? "" : location.search, rnd: Math.random().toString(36).slice(2, 8) });
    const url = (window.TEST_COUNT || `https://${code}.goatcounter.com/count`) + "?" + q;
    if (!(navigator.sendBeacon && navigator.sendBeacon(url))) new Image().src = url;
  };
  // The counter accepts four calls a second, so views wait in line. Clicks go straight away.
  const drain = () => {
    const next = queue.shift();
    if (!next) { timer = null; return; }
    send(...next);
    timer = setTimeout(drain, 400);
  };
  const later = (...args) => { queue.push(args); if (!timer) timer = setTimeout(drain, 400); };

  if (active) {
    const canonical = $('link[rel="canonical"]');
    send(canonical ? new URL(canonical.href).pathname : location.pathname, document.title, false);
    const name = el => (el.closest(".listing") ? $("h2", el.closest(".listing")) : $("h1,h2,h3", el) || $("h1"))?.textContent.trim() || document.title;
    const watcher = new IntersectionObserver(entries => entries.forEach(e => {
      if (!e.isIntersecting) { clearTimeout(e.target.seenTimer); return; }
      // Seen means on screen for one second.
      e.target.seenTimer = setTimeout(() => { watcher.unobserve(e.target); later("seen/" + e.target.dataset.seen, name(e.target), true); }, 1000);
    }), { rootMargin: "-25% 0px -25% 0px" });
    $$("[data-seen]").forEach(el => watcher.observe(el));
    const click = e => {
      const a = e.target.closest("[data-click]");
      if (a && (e.type !== "auxclick" || e.button === 1)) send("click/" + a.dataset.click, a.textContent.trim() || a.getAttribute("aria-label") || "", true);
    };
    document.addEventListener("click", click, true);
    document.addEventListener("auxclick", click, true);
  }

  // Banners stop showing the day after they end, even before the next rebuild.
  const today = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Manila" }).format(new Date());
  $$("[data-until]").forEach(b => { if (b.dataset.until < today) b.remove(); });

  // Photo viewer
  if ($("[data-zoom]") && window.HTMLDialogElement) {
    const box = document.createElement("dialog");
    box.className = "zoom";
    box.innerHTML = '<img alt=""><form method="dialog"><p></p><button class="button">Close</button></form>';
    document.body.append(box);
    box.addEventListener("click", e => { if (e.target === box) box.close(); });
    $$("[data-zoom]").forEach(a => a.addEventListener("click", e => {
      if (e.metaKey || e.ctrlKey) return;
      e.preventDefault();
      const alt = $("img", a).alt;
      $("img", box).src = a.href;
      $("img", box).alt = alt;
      $("p", box).textContent = alt;
      box.showModal();
    }));
  }

  // Search
  const input = $("#q");
  if (input) {
    const out = $("#results"), count = $("#count");
    let index;
    const run = async () => {
      const words = input.value.toLowerCase().split(/\s+/).filter(w => w.length > 1);
      out.replaceChildren();
      count.textContent = "";
      if (!words.length) return;
      index ||= await (await fetch("/search.json")).json();
      const hits = index.map(x => {
        const t = x.t.toLowerCase(), rest = (x.d + " " + x.k).toLowerCase();
        return { x, score: words.every(w => t.includes(w) || rest.includes(w)) ? words.reduce((s, w) => s + (t.includes(w) ? 5 : 1), 0) : 0 };
      }).filter(h => h.score).sort((a, b) => b.score - a.score).slice(0, 25);
      count.textContent = hits.length ? `${hits.length} ${hits.length === 1 ? "result" : "results"}` : "Nothing matches. Try fewer words, or a place name.";
      out.append(...hits.map(({ x }) => {
        const li = document.createElement("li"), a = document.createElement("a"), p = document.createElement("p");
        a.href = x.u; a.textContent = x.t; p.textContent = x.d; li.append(a, p);
        return li;
      }));
    };
    input.value = new URLSearchParams(location.search).get("q") || "";
    input.addEventListener("input", run);
    $("form[role=search]").addEventListener("submit", e => { e.preventDefault(); history.replaceState(null, "", "?q=" + encodeURIComponent(input.value)); run(); });
    run();
  }
})();
