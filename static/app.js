const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

async function api(path, opts = {}) {
  const res = await fetch(path, opts);
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const d = body.detail;
    throw new Error(Array.isArray(d) ? d.map((e) => e.error ? `${e.file}: ${e.error}` : e.msg).join("; ") : d || res.statusText);
  }
  return body;
}

// Tabs
document.querySelectorAll(".tab").forEach((btn) =>
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b === btn));
    document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${btn.dataset.view}`));
    if (btn.dataset.view === "closet") loadCloset();
  })
);

// Remember city per-browser
const savedCity = (() => { try { return localStorage.getItem("dressme-city"); } catch { return null; } })();
api("/api/config").then((c) => { $("#city").value = savedCity || c.default_city || ""; });

document.querySelectorAll(".quick button").forEach((b) =>
  b.addEventListener("click", () => { $("#occasion").value = b.dataset.occ; })
);

// Get dressed
$("#dress-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = e.submitter;
  const city = $("#city").value.trim();
  try { localStorage.setItem("dressme-city", city); } catch {}
  btn.disabled = true; btn.textContent = "Picking outfits…";
  $("#outfits").innerHTML = ""; $("#weather").innerHTML = "";
  try {
    const data = await api("/api/outfits", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ occasion: $("#occasion").value, city, notes: $("#notes").value || null }),
    });
    const w = data.weather;
    $("#weather").innerHTML = w
      ? `<p class="weather"><b>${Math.round(w.current)}${w.unit}</b></p>`
      : data.weather_error ? `<p class="weather error">${esc(data.weather_error)}</p>` : "";
    $("#outfits").innerHTML = data.outfits.length
      ? data.outfits.map((o) => `
        <article class="outfit">
          <div class="pieces">${o.items.map((i) => `
            <figure><img src="${i.image_url}" alt="${esc(i.tags.description)}"></figure>`).join("")}
          </div>
        </article>`).join("")
      : `<p class="muted">No outfits came back. Try adding more clothes.</p>`;
  } catch (err) {
    $("#outfits").innerHTML = `<p class="error">${esc(err.message)}</p>`;
  } finally {
    btn.disabled = false; btn.textContent = "Dress me";
  }
});

// Closet
let closet = [];
async function loadCloset() {
  closet = await api("/api/items");
  $("#closet-empty").classList.toggle("hidden", closet.length > 0);
  $("#closet").innerHTML = closet.map((i) => `
    <div class="item">
      <img src="${i.image_url}" alt="${esc(i.tags.description)}" loading="lazy">
      <div class="meta"><b>${esc(i.tags.subcategory)}</b><br>
        <span class="muted">${esc(i.tags.colors.join(", "))} · warmth ${i.tags.warmth} · formality ${i.tags.formality}</span></div>
      <div class="actions">
        <button data-edit="${i.id}">Edit</button>
        <button data-del="${i.id}">Delete</button>
      </div>
    </div>`).join("");
}

$("#closet").addEventListener("click", async (e) => {
  const del = e.target.dataset.del, edit = e.target.dataset.edit;
  if (del && confirm("Delete this item?")) {
    await api(`/api/items/${del}`, { method: "DELETE" });
    loadCloset();
    watchLibrary();
  }
  if (edit) openEdit(closet.find((i) => i.id == edit));
});

const CATEGORIES = ["top", "bottom", "dress", "outerwear", "shoes", "accessory"];
function openEdit(item) {
  const t = item.tags;
  const form = $("#edit-form");
  form.innerHTML = `
    <h3>Edit item</h3>
    <label>Category <select name="category">${CATEGORIES.map((c) => `<option ${c === t.category ? "selected" : ""}>${c}</option>`).join("")}</select></label>
    <label>Type <input name="subcategory" value="${esc(t.subcategory)}"></label>
    <label>Colors (comma separated) <input name="colors" value="${esc(t.colors.join(", "))}"></label>
    <label>Pattern <input name="pattern" value="${esc(t.pattern)}"></label>
    <label>Material <input name="material" value="${esc(t.material)}"></label>
    <label>Warmth (1-5) <input name="warmth" type="number" min="1" max="5" value="${t.warmth}"></label>
    <label>Formality (1-5) <input name="formality" type="number" min="1" max="5" value="${t.formality}"></label>
    <label>Description <input name="description" value="${esc(t.description)}"></label>
    <div class="row"><button value="cancel">Cancel</button><button value="save" class="primary">Save</button></div>`;
  const dlg = $("#edit-dialog");
  dlg.onclose = async () => {
    if (dlg.returnValue !== "save") return;
    const f = new FormData(form);
    const tags = {
      ...t,
      category: f.get("category"), subcategory: f.get("subcategory"),
      colors: f.get("colors").split(",").map((s) => s.trim()).filter(Boolean),
      pattern: f.get("pattern"), material: f.get("material"),
      warmth: +f.get("warmth"), formality: +f.get("formality"), description: f.get("description"),
    };
    try {
      await api(`/api/items/${item.id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(tags) });
    } catch (err) { alert(err.message); }
    loadCloset();
    watchLibrary();
  };
  dlg.showModal();
}

// Upload
$("#upload-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = e.submitter, files = $("#files").files;
  const status = $("#upload-status");
  btn.disabled = true;
  let ok = 0; const errs = [];
  // One request per photo so progress shows and one bad file doesn't block the rest.
  for (let n = 0; n < files.length; n++) {
    btn.textContent = `Tagging ${n + 1} of ${files.length}…`;
    const fd = new FormData(); fd.append("files", files[n]);
    try { ok += (await api("/api/items", { method: "POST", body: fd })).added.length; }
    catch (err) { errs.push(err.message); }
  }
  status.innerHTML = `<p>Added ${ok} item${ok === 1 ? "" : "s"}.</p>` + errs.map((m) => `<p class="error">${esc(m)}</p>`).join("");
  btn.disabled = false; btn.textContent = "Upload & tag";
  $("#upload-form").reset();
  if (ok) {
    // One library rebuild per batch, not per photo.
    await api("/api/library/regenerate", { method: "POST" }).catch(() => {});
    watchLibrary();
  }
});

// Show a small note while saved outfits are being rebuilt.
async function watchLibrary() {
  const note = $("#library-note");
  try {
    const s = await api("/api/library/status");
    if (s.updating) {
      note.textContent = "Updating saved outfits…";
      setTimeout(watchLibrary, 3000);
    } else {
      note.textContent = s.error ? `Couldn't update saved outfits: ${s.error}` : "";
      note.className = s.error ? "error" : "muted";
    }
  } catch { note.textContent = ""; }
}
watchLibrary();
