const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const icon = (name) => `<i data-lucide="${name}"></i>`;
const icons = () => window.lucide?.createIcons();
const store = {
  get: (k) => { try { return localStorage.getItem(k); } catch { return null; } },
  set: (k, v) => { try { localStorage.setItem(k, v); } catch {} },
};
const TINTS = ["sage", "sand", "peach", "blue"];
const tint = (id) => TINTS[id % TINTS.length];
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);

async function api(path, opts = {}) {
  const res = await fetch(path, opts);
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const d = body.detail;
    throw new Error(Array.isArray(d) ? d.map((e) => e.error || e.msg).join("; ") : d || res.statusText);
  }
  return body;
}

let toastTimer;
function toast(msg, isError = false) {
  const t = $("#toast");
  t.innerHTML = `${icon(isError ? "circle-alert" : "check")}<span>${esc(msg)}</span>`;
  t.className = `toast show${isError ? " error" : ""}`;
  icons();
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.className = "toast"), 3200);
}

/* ---------- navigation ---------- */
function go(view) {
  $$(".tab").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
  $$(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${view}`));
  if (view === "closet" || view === "extras") loadCloset();
  window.scrollTo({ top: 0, behavior: "smooth" });
}
$$(".tab").forEach((b) => b.addEventListener("click", () => go(b.dataset.view)));
document.addEventListener("click", (e) => {
  const link = e.target.closest("[data-go]");
  if (link) { e.preventDefault(); go(link.dataset.go); }
});

/* ---------- greeting ---------- */
const now = new Date();
const hour = now.getHours();
$("#greeting").textContent = hour < 5 ? "Up late?" : hour < 12 ? "Good morning." : hour < 17 ? "Good afternoon." : "Good evening.";
$("#date-line").textContent = now.toLocaleDateString(undefined, { weekday: "long", month: "short", day: "numeric" });

/* ---------- weather (store-hero) ---------- */
const WX = [
  ["thunder", "cloud-lightning"], ["snow", "cloud-snow"], ["rain", "cloud-rain"], ["shower", "cloud-rain"],
  ["drizzle", "cloud-drizzle"], ["fog", "cloud-fog"], ["overcast", "cloud"], ["partly", "cloud-sun"],
  ["mostly clear", "cloud-sun"], ["clear", "sun"],
];
const wxIcon = (summary) => (WX.find(([k]) => summary.includes(k)) || [, "thermometer"])[1];
const toF = (w, t) => (w.unit === "°F" ? t : t * 9 / 5 + 32);
function feel(w) {
  const f = toF(w, w.feels_like);
  if (f < 40) return ["cold", "Bundle up. It's coat weather."];
  if (f < 55) return ["crisp", "A jacket will do nicely today."];
  if (f < 70) return ["mild", "Light layers. Easy does it."];
  if (f < 85) return ["warm", "Short sleeves kind of day."];
  return ["hot", "Keep it light and breezy."];
}

let city = "";
function showWeather(w) {
  const place = w.city.split(",")[0];
  const [adj, tip] = feel(w);
  const wet = w.rain_chance >= 50;
  $("#wx-text").innerHTML = `<b>${Math.round(w.current)}°</b><span class="place">${esc(place)}</span>`;
  $("#wx-mono").textContent = `${Math.round(w.current)}°`;
  $("#wx-place").textContent = `TODAY IN ${place.toUpperCase()}`;
  $("#wx-title").innerHTML = `${esc(cap(w.summary))} and <em>${adj}.</em>`;
  $("#wx-tip").textContent = wet ? "Rain's likely. We'll pick pieces that can handle it." : tip;
  $("#wx-details").innerHTML = `
    <span>${icon("thermometer")} Feels like ${Math.round(w.feels_like)}°</span>
    <span>${icon("arrow-up")} ${Math.round(w.high)}° ${icon("arrow-down")} ${Math.round(w.low)}°</span>
    <span>${icon("droplets")} ${w.rain_chance}% rain</span>
    <span>${icon("wind")} ${Math.round(w.wind)} ${w.unit === "°F" ? "mph" : "km/h"}</span>`;
  $("#wx-flower").innerHTML = icon(wxIcon(w.summary));
  icons();
}
function showCityForm(show) {
  $("#city-form").classList.toggle("hidden", !show);
  $("#city-edit").classList.toggle("hidden", show);
  if (show) { $("#city").value = city; $("#city").focus(); }
}
async function refreshWeather() {
  if (!city) return showCityForm(true);
  try { showWeather(await api(`/api/weather?city=${encodeURIComponent(city)}`)); showCityForm(false); }
  catch (e) {
    $("#wx-title").innerHTML = "Hmm, where's <em>that?</em>";
    $("#wx-tip").textContent = e.message;
    $("#wx-details").innerHTML = "";
    showCityForm(true);
  }
}
$("#weather-chip").addEventListener("click", () => { go("today"); setTimeout(() => showCityForm(true), 250); });
$("#city-edit").addEventListener("click", () => showCityForm(true));
$("#city-cancel").addEventListener("click", () => showCityForm(!city));
$("#city-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const next = $("#city").value.trim();
  if (next.length < 2) return $("#city").focus();
  city = next;
  store.set("dressme-city", city);
  refreshWeather();
});
api("/api/config").then((c) => {
  city = store.get("dressme-city") || c.default_city || "";
  refreshWeather();
}).catch(() => showCityForm(true));

/* ---------- getting dressed ---------- */
const CAT_ORDER = ["outerwear", "top", "dress", "bottom", "shoes", "accessory"];
const byCategory = (a, b) => CAT_ORDER.indexOf(a.tags.category) - CAT_ORDER.indexOf(b.tags.category);

$$("#occasions .store-chip").forEach((b) => b.addEventListener("click", () => {
  $$("#occasions .store-chip").forEach((o) => o.classList.toggle("active", o === b));
  toggleCustom(b.dataset.occ === "custom");
  if (b.dataset.occ !== "custom") dress(b.dataset.occ);
}));
function toggleCustom(show) {
  $("#custom-form").classList.toggle("hidden", !show);
  $('[data-occ="custom"]').classList.toggle("hidden", show);
  if (show) $("#occasion").focus();
}
$("#custom-cancel").addEventListener("click", () => {
  toggleCustom(false);
  $('[data-occ="custom"]').classList.remove("active");
});
$("#custom-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const occ = $("#occasion").value.trim();
  if (!occ) return $("#occasion").focus();
  dress(occ, $("#notes").value.trim());
});

const skeleton = () => `<article class="look skeleton"><div class="product-image">
  <div class="collage n3">${'<div class="item-art"></div>'.repeat(3)}</div></div>
  <div class="product-meta"><span>Look</span><span>pieces</span></div><h2>Putting a look together</h2></article>`;

let dressing = 0;
let lastOutfits = [];
async function dress(occasion, notes = "", refresh = false) {
  const run = ++dressing;
  const looks = $("#looks"), status = $("#dress-status");
  $(".dots")?.remove();
  status.innerHTML = `<div class="loading-banner" role="status">${icon("loader-2")}<span>Putting looks together from your closet…</span></div>`;
  icons();
  $(".loading-banner svg", status)?.classList.add("spin");
  looks.innerHTML = skeleton().repeat(3);
  status.scrollIntoView({ behavior: "smooth", block: "nearest" });
  try {
    const data = await api("/api/outfits", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ occasion, city, notes: notes || null, refresh }),
    });
    if (run !== dressing) return;
    if (data.weather) showWeather(data.weather);
    lastOutfits = data.outfits;
    data.outfits.forEach((o) => o.items.forEach((it) => {
      const idx = closet.findIndex((c) => c.id === it.id);
      if (idx >= 0) closet[idx] = it; else closet.push(it);
    }));
    status.innerHTML = data.outfits.length
      ? `<div class="review-note">${icon("sparkles")}<span>${data.source === "saved" ? "Saved looks, styled ahead of time from your closet." : "Styled by Claude, only from pieces you own."} You always have the final say.</span>
          <button class="text-link" id="shuffle-looks" type="button">${icon("refresh-cw")} Fresh looks</button></div>`
      : "";
    $("#shuffle-looks")?.addEventListener("click", () => dress(occasion, notes, true));
    renderLooks(data.outfits, occasion);
  } catch (err) {
    if (run !== dressing) return;
    status.innerHTML = "";
    looks.innerHTML = /closet|couple/i.test(err.message)
      ? emptyState("shirt", "Your closet is waiting.", "Add a few pieces and we'll start putting looks together.", "add", "Add clothes")
      : `<div class="error" role="alert" style="grid-column:1/-1">${esc(err.message)}</div>`;
  }
  icons();
}

function emptyState(ic, title, text, goTo, cta) {
  return `<div class="no-results"><span class="round-icon">${icon(ic)}</span><h2>${title}</h2><p>${text}</p>
    ${goTo ? `<button class="button primary" data-go="${goTo}">${cta} ${icon("arrow-right")}</button>` : ""}</div>`;
}

const photo = (i, label = "") => `<figure class="item-art photo ${tint(i.id)}" data-inspect="${i.id}">
  <img src="${i.image_url}" alt="${esc(i.tags.description)}" loading="lazy">${label ? `<span>${label}</span>` : ""}</figure>`;

function renderLooks(outfits, occasion = "") {
  const looks = $("#looks");
  if (!outfits.length) {
    looks.innerHTML = emptyState("search", "Nothing quite fits.", "Try another occasion, or add a few more pieces.", "add", "Add clothes");
    return icons();
  }
  looks.innerHTML = outfits.map((o, n) => {
    const items = [...o.items].sort(byCategory);
    const warm = Math.round(items.reduce((s, i) => s + i.tags.warmth, 0) / items.length);
    return `<article class="look" data-look-idx="${n}">
      <div class="product-image">
        <span class="product-badge">Look 0${n + 1}</span>
        <div class="collage n${Math.min(items.length, 6)}">${items.map((i) => photo(i)).join("")}</div>
      </div>
      <div class="product-meta"><span>${plural(items.length, "piece")}</span>${dial(warm, "Warmth")}</div>
      <h2>${items.slice(0, 3).map((i) => esc(i.tags.subcategory)).join(", ")}${items.length > 3 ? " …" : ""}</h2>
      ${o.note ? `<p>${esc(o.note)}</p>` : ""}
      <div class="look-actions">
        <button class="add-button" data-wear="${n}" type="button">${icon("check")} Wear today</button>
        <button class="add-button" data-fav="${n}" data-occ="${esc(occasion)}" type="button">${icon("heart")} Save</button>
      </div>
    </article>`;
  }).join("");

  const dots = document.createElement("div");
  dots.className = "dots";
  dots.innerHTML = outfits.map((_, n) => `<i class="${n ? "" : "on"}"></i>`).join("");
  looks.after(dots);
  looks.onscroll = () => {
    const i = Math.round(looks.scrollLeft / (looks.firstElementChild.offsetWidth + 14));
    $$("i", dots).forEach((dot, n) => dot.classList.toggle("on", n === i));
  };
  icons();
}

async function loadFavorites() {
  try {
    const favs = await api("/api/favorites");
    const sec = $("#favorites-section"), box = $("#favorites");
    sec.classList.toggle("hidden", !favs.length);
    if (!favs.length) { box.innerHTML = ""; return; }
    box.innerHTML = favs.map((f) => {
      const items = [...f.items].sort(byCategory);
      const warm = Math.round(items.reduce((s, i) => s + i.tags.warmth, 0) / items.length);
      return `<article class="look">
        <div class="product-image">
          ${f.occasion ? `<span class="product-badge">${esc(f.occasion)}</span>` : ""}
          <div class="collage n${Math.min(items.length, 6)}">${items.map((i) => photo(i)).join("")}</div>
        </div>
        <div class="product-meta"><span>${plural(items.length, "piece")}</span>${dial(warm, "Warmth")}</div>
        <h2>${items.slice(0, 3).map((i) => esc(i.tags.subcategory)).join(", ")}${items.length > 3 ? " …" : ""}</h2>
        ${f.note ? `<p>${esc(f.note)}</p>` : ""}
        <div class="look-actions">
          <button class="add-button" data-unfav="${f.id}" type="button">${icon("trash-2")} Remove</button>
        </div>
      </article>`;
    }).join("");
    icons();
  } catch {}
}

document.addEventListener("click", async (e) => {
  const wearBtn = e.target.closest("[data-wear]");
  if (wearBtn) {
    const o = lastOutfits[+wearBtn.dataset.wear];
    if (!o) return;
    try {
      await api("/api/wear", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ item_ids: o.items.map((i) => i.id) }),
      });
      toast("Logged for today. We'll mix things up next time.");
    } catch (err) { toast(err.message, true); }
    return;
  }
  const favBtn = e.target.closest("[data-fav]");
  if (favBtn) {
    const o = lastOutfits[+favBtn.dataset.fav];
    if (!o) return;
    try {
      await api("/api/favorites", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ item_ids: o.items.map((i) => i.id), occasion: favBtn.dataset.occ || "", note: o.note || "" }),
      });
      toast("Saved to favorites.");
      loadFavorites();
    } catch (err) { toast(err.message, true); }
    return;
  }
  const unfavBtn = e.target.closest("[data-unfav]");
  if (unfavBtn) {
    try {
      await api(`/api/favorites/${unfavBtn.dataset.unfav}`, { method: "DELETE" });
      toast("Removed from favorites.");
      loadFavorites();
    } catch (err) { toast(err.message, true); }
    return;
  }
  const inspect = e.target.closest(".look [data-inspect]");
  if (inspect) {
    const item = closet.find((i) => i.id == inspect.dataset.inspect);
    if (item) openDrawer(item);
  }
});

/* ---------- closet ---------- */
let closet = [];
let filter = "all";
let query = "";

// Fashion color names -> realistic shades (CSS's own "brown", "khaki", "indigo" look wrong on clothes).
const FABRIC = {
  brown: "#6b4430", tan: "#c4a27a", camel: "#c19a6b", khaki: "#c3b091", beige: "#e3d5bd", cream: "#f3ead8",
  navy: "#1f2a4d", indigo: "#2f3c68", denim: "#46608a", charcoal: "#3b3d42", olive: "#6b6b3a",
  burgundy: "#6d1f2c", maroon: "#5c1a24", rust: "#a4502c", mustard: "#d0a23a", "off-white": "#f4f1ea",
  ivory: "#f6f0df", taupe: "#8b7d6b", sage: "#9caf88", forest: "#2f4f3a", "forest green": "#2f4f3a",
  "light blue": "#a9c6e3", "light wash": "#9db6d3", "dark wash": "#2c3a5c", grey: "#9a9a9a", gray: "#9a9a9a",
};
const swatch = (c) => {
  const key = c.toLowerCase().trim();
  const css = FABRIC[key] || key.replace(/\s+/g, "");
  return CSS.supports("color", css) ? `<i style="background:${css}" title="${esc(c)}"></i>` : "";
};
const swatches = (colors) => `<span class="swatches">${colors.slice(0, 4).map(swatch).join("")}</span>`;
const dial = (n, label) => `<span class="dial" title="${label} ${n} of 5" aria-label="${label} ${n} of 5">${[1, 2, 3, 4, 5].map((k) => `<i class="${k <= n ? "on" : ""}"></i>`).join("")}</span>`;

function setCounts() {
  $("#nav-count").textContent = closet.length || "";
  const extrasCount = closet.filter((i) => i.tags.category === "shoes" || i.tags.category === "accessory").length;
  $("#nav-extras-count").textContent = extrasCount || "";
  $("#stat-pieces").innerHTML = `${closet.length}<small> ${closet.length === 1 ? "piece" : "pieces"}</small>`;
  const warm = closet.filter((i) => i.tags.warmth >= 4).length;
  $("#stat-warm").innerHTML = `${warm}<small> ${warm === 1 ? "layer" : "layers"}</small>`;
}
async function refreshLookCount() {
  try {
    const s = await api("/api/library/status");
    $("#stat-looks").innerHTML = `${s.saved_outfits}<small> outfits</small>`;
  } catch {}
}

async function loadCloset() {
  try { closet = await api("/api/items"); } catch (e) { return toast(e.message, true); }
  renderCloset();
  renderExtras();
  refreshLookCount();
}

const renderProductCard = (i) => `
  <article class="product-card${i.in_laundry ? " laundry" : ""}">
    <div class="product-image">
      <span class="product-badge">${esc(i.tags.category)}${i.in_laundry ? " · laundry" : ""}</span>
      ${photo(i)}
    </div>
    <div class="product-meta"><span>${esc(i.tags.material)} · ${esc(i.tags.pattern)}</span>${dial(i.tags.warmth, "Warmth")}</div>
    <h2>${esc(i.tags.subcategory)}</h2>
    <p>${esc(i.tags.description)}</p>
    <div class="product-buy">${swatches(i.tags.colors)}
      <button class="add-button" data-edit="${i.id}">${icon("pencil")} Refine</button></div>
  </article>`;

function matches(i, activeFilter = filter, activeQuery = query) {
  if (activeFilter === "laundry") { if (!i.in_laundry) return false; }
  else if (activeFilter !== "all" && i.tags.category !== activeFilter) return false;
  if (!activeQuery) return true;
  const t = i.tags;
  return [t.subcategory, t.category, t.material, t.pattern, t.description, ...t.colors].join(" ").toLowerCase().includes(activeQuery);
}

function renderCloset() {
  setCounts();
  const counts = closet.reduce((m, i) => ((m[i.tags.category] = (m[i.tags.category] || 0) + 1), m), {});
  const laundryCount = closet.filter((i) => i.in_laundry).length;
  const cats = ["all", ...CAT_ORDER.filter((c) => counts[c]), ...(laundryCount ? ["laundry"] : [])];
  if (!cats.includes(filter)) filter = "all";
  $("#filters").innerHTML = cats.map((c) => {
    const label = c === "all" ? "Everything" : c === "laundry" ? "In laundry" : c;
    const count = c === "all" ? closet.length : c === "laundry" ? laundryCount : counts[c];
    return `<button class="${c === filter ? "selected" : ""}" data-filter="${c}">${label}<span>${count}</span></button>`;
  }).join("");
  $(".shop-tools", $("#view-closet")).classList.toggle("hidden", !closet.length);
  $("#stats").classList.toggle("hidden", !closet.length);

  const shown = closet.filter((i) => matches(i, filter, query));
  $("#showing").textContent = closet.length ? `Showing ${plural(shown.length, "piece")}` : "";
  $("#closet").innerHTML = !closet.length
    ? emptyState("shirt", "Nothing here yet.", "A new wardrobe starts with a single photo.", "add", "Add clothes")
    : !shown.length
      ? emptyState("search", "No pieces match.", "Try another color, fabric or category.")
      : shown.map(renderProductCard).join("");
  icons();
}

let extrasFilter = "all";
let extrasQuery = "";

function renderExtras() {
  const extras = closet.filter((i) => i.tags.category === "shoes" || i.tags.category === "accessory");
  const shoesCount = extras.filter((i) => i.tags.category === "shoes").length;
  const accCount = extras.filter((i) => i.tags.category === "accessory").length;
  const laundryCount = extras.filter((i) => i.in_laundry).length;

  $("#stat-shoes").innerHTML = `${shoesCount}<small> ${shoesCount === 1 ? "pair" : "pairs"}</small>`;
  $("#stat-acc").innerHTML = `${accCount}<small> ${accCount === 1 ? "piece" : "pieces"}</small>`;
  $("#stat-extras-laundry").innerHTML = `${laundryCount}<small> ${laundryCount === 1 ? "item" : "items"}</small>`;

  const cats = ["all", ...(shoesCount ? ["shoes"] : []), ...(accCount ? ["accessory"] : []), ...(laundryCount ? ["laundry"] : [])];
  if (!cats.includes(extrasFilter)) extrasFilter = "all";
  $("#extras-filters").innerHTML = cats.map((c) => {
    const label = c === "all" ? "Everything" : c === "shoes" ? "Shoes" : c === "accessory" ? "Accessories" : "In laundry";
    const count = c === "all" ? extras.length : c === "shoes" ? shoesCount : c === "accessory" ? accCount : laundryCount;
    return `<button class="${c === extrasFilter ? "selected" : ""}" data-extras-filter="${c}">${label}<span>${count}</span></button>`;
  }).join("");
  $("#extras-tools").classList.toggle("hidden", !extras.length);
  $("#extras-stats").classList.toggle("hidden", !extras.length);

  const shown = extras.filter((i) => matches(i, extrasFilter, extrasQuery));
  $("#extras-showing").textContent = extras.length ? `Showing ${plural(shown.length, "item")}` : "";
  $("#extras-grid").innerHTML = !extras.length
    ? emptyState("watch", "No shoes or accessories yet.", "Add sneakers, boots, bags, belts or jewelry to round out your looks.", "add", "Add pieces")
    : !shown.length
      ? emptyState("search", "Nothing matches.", "Try another color, material or filter.")
      : shown.map(renderProductCard).join("");
  icons();
}

$("#extras-filters").addEventListener("click", (e) => {
  const c = e.target.closest("[data-extras-filter]");
  if (c) { extrasFilter = c.dataset.extrasFilter; renderExtras(); }
});
$("#extras-search").addEventListener("input", (e) => { extrasQuery = e.target.value.trim().toLowerCase(); renderExtras(); });

$("#filters").addEventListener("click", (e) => {
  const c = e.target.closest("[data-filter]");
  if (c) { filter = c.dataset.filter; renderCloset(); }
});
$("#search").addEventListener("input", (e) => { query = e.target.value.trim().toLowerCase(); renderCloset(); });
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-edit]");
  if (b) openDrawer(closet.find((i) => i.id == b.dataset.edit));
});

/* ---------- refine drawer (cart-panel) ---------- */
const WARMTH = ["", "Very light", "Light", "Medium", "Warm", "Heavy"];
const FORMALITY = ["", "Lounge", "Casual", "Smart casual", "Dressy", "Black tie"];
const SEASONS = ["spring", "summer", "fall", "winter"];
let lastFocus = null;

function openDrawer(item) {
  if (!item) return;
  const t = item.tags;
  lastFocus = document.activeElement;
  const d = $("#drawer");
  d.innerHTML = `
    <div class="section-heading">
      <div><span class="eyebrow">A LITTLE HUMAN TOUCH</span><h2 id="drawer-title">Refine this piece.</h2></div>
      <button class="icon-button" data-close aria-label="Close">${icon("x")}</button>
    </div>
    ${photo(item, "From your photo")}
    <div class="photo-actions">
      <button class="add-button" id="replace-photo-btn" type="button">${icon("camera")} Replace photo</button>
      <input id="replace-photo-input" type="file" accept="image/*" hidden>
      ${item.has_original ? `<button class="add-button" id="revert-bg-btn" type="button">${icon("undo-2")} Undo background removal</button>` : ""}
      <button class="add-button${item.in_laundry ? " active" : ""}" id="laundry-btn" type="button">${icon("shirt")} ${item.in_laundry ? "In laundry" : "Mark in laundry"}</button>
    </div>
    <div class="review-note">${icon("sparkles")}<span>Tagged by Claude. Fix anything that looks off.</span></div>
    <form class="login-form" id="edit-form">
      <div class="field-grid">
        <label>Category <select name="category">${CAT_ORDER.map((c) => `<option ${c === t.category ? "selected" : ""}>${c}</option>`).join("")}</select></label>
        <label>Type <input name="subcategory" value="${esc(t.subcategory)}" maxlength="60" required></label>
      </div>
      <label>Colors <input name="colors" value="${esc(t.colors.join(", "))}" maxlength="120"></label>
      <div class="field-grid">
        <label>Pattern <input name="pattern" value="${esc(t.pattern)}" maxlength="40"></label>
        <label>Material <input name="material" value="${esc(t.material)}" maxlength="40"></label>
      </div>
      <label>Description <input name="description" value="${esc(t.description)}" maxlength="200"></label>
      <div class="season-field">
        <span>Seasons</span>
        <div class="season-pills">
          ${SEASONS.map((s) => `<label class="season-pill"><input type="checkbox" name="seasons" value="${s}" ${t.seasons.includes(s) ? "checked" : ""}><span>${cap(s)}</span></label>`).join("")}
        </div>
      </div>
      <label><span>Warmth · <b data-out="warmth">${WARMTH[t.warmth]}</b></span><input name="warmth" type="range" min="1" max="5" value="${t.warmth}"></label>
      <label><span>Formality · <b data-out="formality">${FORMALITY[t.formality]}</b></span><input name="formality" type="range" min="1" max="5" value="${t.formality}"></label>
      <button class="button primary wide">Save changes ${icon("arrow-right")}</button>
    </form>
    <section class="danger-zone" aria-labelledby="remove-title">
      <div><h3 id="remove-title">Remove this piece</h3>
        <p>Takes it out of your closet, along with any saved look that uses it.</p></div>
      <button class="button danger" data-remove>${icon("trash-2")} Remove</button>
    </section>`;
  const form = $("#edit-form", d);
  form.oninput = (e) => {
    const out = $(`[data-out="${e.target.name}"]`, form);
    if (out) out.textContent = (e.target.name === "warmth" ? WARMTH : FORMALITY)[e.target.value];
  };
  form.onsubmit = async (e) => {
    e.preventDefault();
    const f = new FormData(form);
    const seasons = f.getAll("seasons");
    try {
      await api(`/api/items/${item.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ...t,
          category: f.get("category"), subcategory: f.get("subcategory").trim(),
          colors: f.get("colors").split(",").map((s) => s.trim()).filter(Boolean),
          pattern: f.get("pattern").trim(), material: f.get("material").trim(),
          description: f.get("description").trim() || t.description,
          seasons: seasons.length ? seasons : t.seasons,
          warmth: +f.get("warmth"), formality: +f.get("formality"),
        }),
      });
      closeDrawer();
      toast("Saved. Your looks will catch up in a moment.");
      loadCloset();
      watchLibrary();
    } catch (err) { toast(err.message, true); }
  };
  $("#laundry-btn", d).onclick = async () => {
    try {
      const updated = await api(`/api/items/${item.id}/laundry`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ in_laundry: !item.in_laundry }),
      });
      closet = closet.map((c) => (c.id === updated.id ? updated : c));
      toast(updated.in_laundry ? "Marked in laundry." : "Back in rotation.");
      openDrawer(updated);
      renderCloset();
      renderExtras();
    } catch (err) { toast(err.message, true); }
  };
  $("#replace-photo-btn", d).onclick = () => $("#replace-photo-input", d).click();
  $("#replace-photo-input", d).onchange = async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    try {
      const updated = await api(`/api/items/${item.id}/photo`, { method: "POST", body: fd });
      closet = closet.map((c) => (c.id === updated.id ? updated : c));
      toast("Photo updated.");
      openDrawer(updated);
      renderCloset();
      renderExtras();
    } catch (err) { toast(err.message, true); }
  };
  $("#revert-bg-btn", d)?.addEventListener("click", async () => {
    try {
      const updated = await api(`/api/items/${item.id}/revert-bg`, { method: "POST" });
      closet = closet.map((c) => (c.id === updated.id ? updated : c));
      toast("Restored original photo.");
      openDrawer(updated);
      renderCloset();
      renderExtras();
    } catch (err) { toast(err.message, true); }
  });
  $("[data-remove]", d).onclick = async () => {
    if (!confirm(`Remove ${t.subcategory} from your closet?`)) return;
    try {
      await api(`/api/items/${item.id}`, { method: "DELETE" });
      closeDrawer();
      toast("Removed from your closet.");
      $(`[data-draft="${item.id}"]`)?.remove();
      loadCloset();
      watchLibrary();
    } catch (err) { toast(err.message, true); }
  };
  $("#drawer-backdrop").classList.remove("hidden");
  document.body.style.overflow = "hidden";
  icons();
  $("[data-close]", d).focus();
}
function closeDrawer() {
  $("#drawer-backdrop").classList.add("hidden");
  document.body.style.overflow = "";
  lastFocus?.focus?.();
}
$("#drawer-backdrop").addEventListener("click", (e) => {
  if (e.target === e.currentTarget || e.target.closest("[data-close]")) closeDrawer();
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !$("#drawer-backdrop").classList.contains("hidden")) closeDrawer();
});

/* ---------- add clothes ---------- */
const dz = $("#dropzone");
$("#pick").addEventListener("click", () => $("#files").click());
["dragenter", "dragover"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add("over"); }));
["dragleave", "drop"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.remove("over"); }));
dz.addEventListener("drop", (e) => upload([...e.dataTransfer.files].filter((f) => f.type.startsWith("image/"))));
$("#files").addEventListener("change", (e) => { upload([...e.target.files]); e.target.value = ""; });

let uploading = false;
async function upload(files) {
  if (!files.length) return;
  if (uploading) return toast("Hang on, still tagging the last batch.", true);
  uploading = true;
  $("#pick").disabled = true;
  const queue = $("#queue"), result = $("#add-result");
  result.innerHTML = `<div class="loading-banner" role="status">${icon("loader-2")}<span>Reading your pieces…</span></div>`;
  icons();
  $(".loading-banner svg", result)?.classList.add("spin");

  const cards = files.map((f, n) => {
    const card = document.createElement("article");
    card.className = "draft-card";
    card.innerHTML = `<figure class="item-art photo ${TINTS[n % 4]}"><img src="${URL.createObjectURL(f)}" alt=""><span>From your photo</span></figure>
      <div class="draft-body"><div class="card-meta"><span>Waiting</span></div>
      <strong>${esc(f.name.replace(/\.[^.]+$/, ""))}</strong><p class="confidence">In line to be tagged</p></div>`;
    queue.prepend(card);
    return card;
  });

  let ok = 0;
  for (let n = 0; n < files.length; n++) {
    const card = cards[n];
    card.classList.add("working");
    $(".card-meta span", card).textContent = "Tagging";
    $(".confidence", card).textContent = "Cleaning up the background and reading colors…";
    const fd = new FormData();
    fd.append("files", files[n]);
    try {
      const item = (await api("/api/items", { method: "POST", body: fd })).added[0];
      closet = [item, ...closet.filter((c) => c.id !== item.id)];
      card.className = "draft-card";
      card.dataset.draft = item.id;
      const preview = $("figure img", card), local = preview.src;
      preview.src = item.image_url; // the cleaned, white-background version
      preview.onload = () => URL.revokeObjectURL(local);
      $("figure span", card).textContent = "Background removed";
      $(".card-meta", card).innerHTML = `<span>${esc(item.tags.category)}</span>
        <button class="icon-button" data-edit="${item.id}" aria-label="Refine ${esc(item.tags.subcategory)}">${icon("pencil")}</button>`;
      $("strong", card).textContent = item.tags.subcategory;
      $(".confidence", card).innerHTML = `${swatches(item.tags.colors)} Ready for your review · ${WARMTH[item.tags.warmth].toLowerCase()} warmth`;
      ok++;
    } catch (err) {
      card.className = "draft-card fail";
      $(".card-meta span", card).textContent = "Not added";
      $(".confidence", card).textContent = err.message;
    }
    icons();
  }
  uploading = false;
  $("#pick").disabled = false;
  setCounts();
  if (ok) {
    result.innerHTML = `<div class="success-card">${icon("circle-check")}<div>
      <h3>Your closet just grew.</h3>
      <p>${plural(ok, "new piece")} added. Fresh looks are being styled now.</p>
      <button class="button primary" data-go="today">See today's looks ${icon("arrow-right")}</button></div></div>`;
    // One library rebuild per batch, not per photo.
    await api("/api/library/regenerate", { method: "POST" }).catch(() => {});
    watchLibrary();
  } else {
    result.innerHTML = `<div class="error" role="alert">None of those photos could be added. Try a clearer photo of one item.</div>`;
  }
  icons();
}

/* ---------- saved-outfit library status ---------- */
let watching = false;
async function watchLibrary() {
  if (watching) return;
  watching = true;
  const note = $("#library-note");
  try {
    while (true) {
      const s = await api("/api/library/status");
      $("#stat-looks").innerHTML = `${s.saved_outfits}<small> outfits</small>`;
      if (!s.updating) {
        note.className = s.error ? "error" : "loading-banner hidden";
        note.textContent = s.error ? `Couldn't refresh your saved looks: ${s.error}` : "";
        break;
      }
      note.className = "loading-banner";
      note.innerHTML = `${icon("loader-2")}<span>Styling fresh looks from your closet. Presets will be instant in a moment.</span>`;
      icons();
      $("svg", note)?.classList.add("spin");
      await new Promise((r) => setTimeout(r, 3000));
    }
  } catch { note.className = "loading-banner hidden"; }
  watching = false;
}

/* ---------- boot ---------- */
icons();
watchLibrary();
loadFavorites();
api("/api/items").then((items) => { closet = items; setCounts(); }).catch(() => {});
