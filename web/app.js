"use strict";
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const icon = (n, cls = "") => `<svg class="i ${cls}"><use href="#i-${n}"/></svg>`;

const PREF_KEY = "cinevault.prefs.v2";
const prefs = Object.assign(
  { group: "mood", sort: "rating", mood: "all", genre: "all", min: 0, unwatched: false, fav: false },
  JSON.parse(localStorage.getItem(PREF_KEY) || "{}")
);
const savePrefs = () => localStorage.setItem(PREF_KEY, JSON.stringify(prefs));

const S = { items: [], moods: [], moodMap: {}, stats: {}, folder: "", missing: 0, hasKeys: false, query: "", closed: new Set(), heroKey: null, filtered: [], loaded: false };

async function api(path, body) {
  const opt = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  const res = await fetch(path, opt);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || res.statusText);
  return data;
}

function toast(msg) {
  const el = document.createElement("div");
  el.className = "toast";
  el.textContent = msg;
  $("#toasts").append(el);
  setTimeout(() => { el.classList.add("out"); setTimeout(() => el.remove(), 300); }, 3200);
}

/* ------------------------------------------------------------- helpers */
const tier = (r) => (r == null ? "gray" : r >= 8 ? "gold" : r >= 7 ? "green" : r >= 6 ? "blue" : "gray");
const mood = (it) => S.moodMap[it.mood] || S.moodMap.other;
const runtimeTxt = (m) => (m ? `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}m` : "");

function ring(rating, big = false) {
  const off = rating == null ? 113.1 : 113.1 * (1 - rating / 10);
  return `<div class="ring ${tier(rating)} ${big ? "big" : ""}" style="--off:${off}" title="IMDb rating"><svg viewBox="0 0 44 44"><circle class="bg" cx="22" cy="22" r="18"/><circle class="fg" cx="22" cy="22" r="18"/></svg><span>${rating == null ? "–" : rating.toFixed(1)}</span></div>`;
}

/* ------------------------------------------------------------- filtering */
function applyFilters() {
  const q = S.query.trim().toLowerCase();
  const list = S.items.filter((it) => {
    if (q) {
      const hay = [it.title, it.plot, it.genres.join(" "), it.director, it.actors, mood(it).label].join(" ").toLowerCase();
      if (!hay.includes(q)) return false;
    }
    if (prefs.mood !== "all" && it.mood !== prefs.mood && !it.moods.includes(prefs.mood)) return false;
    if (prefs.genre !== "all" && !it.genres.includes(prefs.genre)) return false;
    if (prefs.min && (it.rating ?? 0) < prefs.min) return false;
    if (prefs.unwatched && it.watched) return false;
    if (prefs.fav && !it.favorite) return false;
    return true;
  });
  const byRating = (a, b) => (b.rating ?? -1) - (a.rating ?? -1);
  const sorters = {
    rating: byRating,
    newest: (a, b) => (b.year ?? 0) - (a.year ?? 0),
    title: (a, b) => a.title.localeCompare(b.title),
    runtime: (a, b) => (a.runtime || 9999) - (b.runtime || 9999),
  };
  return list.sort(sorters[prefs.sort] || byRating);
}

function genreColor(g) {
  let h = 0;
  for (const c of g) h = (h * 31 + c.charCodeAt(0)) % 360;
  return `hsl(${h} 55% 72%)`;
}

function groupItems(list) {
  if (prefs.group === "none") return [{ key: "all", label: "All movies", color: "var(--primary)", items: list }];
  const buckets = new Map();
  const add = (k, meta, it) => { if (!buckets.has(k)) buckets.set(k, { key: k, ...meta, items: [] }); buckets.get(k).items.push(it); };
  for (const it of list) {
    if (prefs.group === "mood") {
      const m = mood(it);
      add(it.mood, { label: m.label, color: m.color }, it);
    } else if (prefs.group === "genre") {
      const g = it.genres[0] || "Uncategorized";
      add(g, { label: g, color: genreColor(g) }, it);
    } else {
      const r = it.rating;
      const t = r == null ? ["e", "Unrated", "var(--r-gray)"] : r >= 8 ? ["a", "Top picks · 8.0+", "var(--r-amber)"] : r >= 7 ? ["b", "Great · 7.0 – 7.9", "var(--r-green)"] : r >= 6 ? ["c", "Good · 6.0 – 6.9", "var(--r-blue)"] : ["d", "Below 6.0", "var(--r-gray)"];
      add(t[0], { label: t[1], color: t[2], order: t[0] }, it);
    }
  }
  const groups = [...buckets.values()];
  const tail = (g) => (g.key === "other" || g.key === "Uncategorized" ? 1 : 0);
  if (prefs.group === "rating") groups.sort((a, b) => a.order.localeCompare(b.order));
  else groups.sort((a, b) => tail(a) - tail(b) || Math.max(...b.items.map((i) => i.rating ?? 0)) - Math.max(...a.items.map((i) => i.rating ?? 0)));
  return groups;
}

/* ------------------------------------------------------------- rendering */
function cardHTML(it, i) {
  const m = mood(it);
  const sub = [it.year, it.genres[0], it.kind === "series" ? `${it.seasons} season${it.seasons > 1 ? "s" : ""}` : runtimeTxt(it.runtime)].filter(Boolean).join(" · ");
  return `<article class="card ${it.watched ? "watched" : ""}" data-key="${esc(it.key)}" style="--c:${m.color};--i:${Math.min(i, 60)}" tabindex="0">
    ${ring(it.rating)}
    <div class="txt"><h3>${esc(it.title)}</h3><div class="sub">${esc(sub) || "&nbsp;"}</div></div>
    <div class="flags">${it.favorite ? icon("heart") : ""}${it.watched ? icon("check") : ""}</div>
  </article>`;
}

function render(animate = true) {
  const has = S.items.length > 0;
  $("#welcome").hidden = has || !S.loaded || !S.hasKeys;
  $("#toolbar").hidden = !has;
  if (!has) { $("#hero").hidden = true; $("#results").innerHTML = ""; return; }

  renderChips();
  renderControls();
  S.filtered = applyFilters();
  const list = S.filtered;
  const st = S.stats;
  $("#count").textContent = `${list.length} of ${S.items.length} titles` + (st.avg_rating ? ` · avg ★ ${st.avg_rating}` : "") + (st.watched ? ` · ${st.watched} watched` : "");
  renderHero();

  const res = $("#results");
  res.className = animate ? "" : "static";
  if (!list.length) {
    res.innerHTML = `<div class="empty"><h3>Nothing matches these filters</h3><p>Try another mood or lower the minimum rating.</p></div>`;
    return;
  }
  let idx = 0;
  res.innerHTML = groupItems(list).map((g) => {
    const head = prefs.group === "none" ? "" : `<div class="group-head" data-group="${esc(g.key)}"><span class="dot" style="--c:${g.color}"></span><h2>${esc(g.label)}</h2><span class="n">${g.items.length}</span><span class="line"></span>${icon("expand")}</div>`;
    return `<section class="group ${S.closed.has(g.key) ? "closed" : ""}">${head}<div class="grid">${g.items.map((it) => cardHTML(it, idx++)).join("")}</div></section>`;
  }).join("");
}

function renderChips() {
  const counts = {};
  for (const it of S.items) for (const k of new Set([it.mood, ...it.moods])) counts[k] = (counts[k] || 0) + 1;
  const chip = (key, label, n, color) => `<button class="chip ${prefs.mood === key ? "on" : ""}" data-mood="${key}">${color ? `<span class="dot" style="--c:${color}"></span>` : ""}${esc(label)} <small>${n}</small></button>`;
  $("#mood-chips").innerHTML = chip("all", "All moods", S.items.length) + S.moods.filter((m) => counts[m.key]).map((m) => chip(m.key, m.label, counts[m.key], m.color)).join("");
}

function renderControls() {
  const genres = [...new Set(S.items.flatMap((i) => i.genres))].sort();
  if (prefs.genre !== "all" && !genres.includes(prefs.genre)) prefs.genre = "all";
  const sel = $("#genre");
  sel.innerHTML = `<option value="all">All genres</option>` + genres.map((g) => `<option>${esc(g)}</option>`).join("");
  sel.value = prefs.genre;
  $("#sort").value = prefs.sort;
  $("#min-rating").value = prefs.min;
  $("#min-val").textContent = Number(prefs.min).toFixed(1);
  $$("#group button").forEach((b) => b.classList.toggle("on", b.dataset.v === prefs.group));
  $("#t-unwatched").setAttribute("aria-pressed", prefs.unwatched);
  $("#t-fav").setAttribute("aria-pressed", prefs.fav);
}

/* hero: tonight's pick */
function pickHero(shuffle = false) {
  const pool = S.filtered.filter((i) => !i.watched && i.rating != null);
  const list = pool.length ? pool : S.filtered;
  if (!list.length) return null;
  if (shuffle) {
    const top = list.slice(0, Math.max(5, Math.ceil(list.length / 3))).filter((i) => i.key !== S.heroKey);
    return top[Math.floor(Math.random() * top.length)] || list[0];
  }
  return S.filtered.find((i) => i.key === S.heroKey) || list.slice().sort((a, b) => (b.rating ?? 0) - (a.rating ?? 0))[0];
}

function renderHero(shuffle = false) {
  const it = pickHero(shuffle);
  const el = $("#hero");
  if (!it) { el.hidden = true; return; }
  const changed = it.key !== S.heroKey;
  S.heroKey = it.key;
  const m = mood(it);
  el.hidden = false;
  el.style.setProperty("--mood", m.color);
  el.innerHTML = `<div>
      <span class="eyebrow">${prefs.mood === "all" ? "Tonight's pick" : `Pick for a ${esc(m.label.toLowerCase())} night`}</span>
      <h1>${esc(it.title)}</h1>
      <div class="meta"><span class="dot" style="--c:${m.color}"></span><span>${esc(m.label)}</span>${it.year ? `<span>· ${it.year}</span>` : ""}${it.runtime ? `<span>· ${runtimeTxt(it.runtime)}</span>` : ""}${it.genres.length ? `<span>· ${esc(it.genres.slice(0, 3).join(", "))}</span>` : ""}</div>
      <p>${esc(it.plot || "No synopsis available yet.")}</p>
      <div class="btns"><button class="btn filled" data-hero="details">Details</button><button class="btn outlined" data-hero="shuffle">${icon("shuffle")}Another one</button></div>
    </div>${ring(it.rating, true)}`;
  if (changed) { el.classList.remove("swap"); void el.offsetWidth; el.classList.add("swap"); }
}

/* ------------------------------------------------------------- hover synopsis */
const tip = $("#tip");
let tipTimer;
function showTip(card) {
  const it = S.items.find((i) => i.key === card.dataset.key);
  if (!it) return;
  tip.innerHTML = `<h4>${esc(it.title)}</h4><div class="g">${esc(it.genres.join(" · ") || mood(it).label)}</div><p>${esc(it.plot || "No synopsis available.")}</p><small>Click for full details</small>`;
  tip.hidden = false;
  const r = card.getBoundingClientRect(), t = tip.getBoundingClientRect();
  let x = r.left + r.width / 2 - t.width / 2;
  x = Math.max(12, Math.min(x, innerWidth - t.width - 12));
  let y = r.bottom + 8;
  if (y + t.height > innerHeight - 12) y = Math.max(12, r.top - t.height - 8);
  tip.style.left = x + "px";
  tip.style.top = y + "px";
}
const hideTip = () => { clearTimeout(tipTimer); tip.hidden = true; };
document.addEventListener("mouseover", (e) => {
  const c = e.target.closest?.(".card");
  clearTimeout(tipTimer);
  if (c && !c.contains(e.relatedTarget)) tipTimer = setTimeout(() => showTip(c), 220);
  else if (!c) hideTip();
});
document.addEventListener("scroll", hideTip, true);

/* ------------------------------------------------------------- detail dialog */
let currentKey = null;
function openDetail(key) {
  const it = S.items.find((i) => i.key === key);
  if (!it) return;
  hideTip();
  currentKey = key;
  const m = mood(it);
  const fact = (l, v) => (v ? `<div class="fact"><small>${l}</small><div>${esc(v)}</div></div>` : "");
  $("#detail-body").innerHTML = `
    <div class="d-head">${ring(it.rating, true)}<div><h2 id="d-title">${esc(it.title)}</h2>
      <div class="d-sub"><span class="dot" style="--c:${m.color}"></span><span>${esc(m.label)}</span>${it.year ? `<span>· ${it.year}</span>` : ""}${it.runtime ? `<span>· ${runtimeTxt(it.runtime)}</span>` : ""}${it.kind === "series" ? `<span>· ${it.seasons} season(s), ${it.episode_count} episodes</span>` : ""}${it.votes ? `<span>· ${Number(it.votes).toLocaleString()} votes</span>` : ""}</div></div></div>
    <div class="tags">${it.genres.map((g) => `<span class="tag">${esc(g)}</span>`).join("")}</div>
    <p class="d-plot">${esc(it.plot || "No synopsis available.")}</p>
    <div class="facts">${fact("Director", it.director)}${fact("Cast", it.actors)}${fact("Quality", it.resolution)}${fact("File", it.path)}</div>
    <div class="d-actions">
      <button class="btn filled" data-d="open">${icon("folder")}Open folder</button>
      <button class="btn ${it.watched ? "on" : "outlined"}" data-d="watched">${icon("eye")}${it.watched ? "Watched" : "Mark as watched"}</button>
      <button class="btn ${it.favorite ? "on" : "outlined"}" data-d="fav">${icon("heart")}${it.favorite ? "Favourite" : "Add to favourites"}</button>
    </div>
    <p class="hint">Watched titles are dimmed and skipped by “Tonight's pick” (or hide them with “Unwatched only”). Favourites get a heart and can be filtered with the “Favourites” chip.</p>`;
  showModal("#detail");
}

function showModal(sel) { const m = $(sel); m.hidden = false; m.classList.remove("out"); document.body.style.overflow = "hidden"; }
function closeModals() {
  $$(".modal:not([hidden]):not(#setup)").forEach((m) => { m.classList.add("out"); setTimeout(() => { m.hidden = true; m.classList.remove("out"); }, 180); });
  if ($("#setup").hidden) document.body.style.overflow = "";
  currentKey = null;
}

/* ------------------------------------------------------------- mutations */
async function setState(it, patch) {
  Object.assign(it, patch);
  S.stats.watched = S.items.filter((i) => i.watched).length;
  S.stats.favorites = S.items.filter((i) => i.favorite).length;
  render(false);
  if (currentKey === it.key) openDetail(it.key);
  if ("watched" in patch) toast(patch.watched ? "Marked as watched" : "Marked as not watched");
  if ("favorite" in patch) toast(patch.favorite ? "Added to favourites" : "Removed from favourites");
  try { await api("/api/state", { ids: it.ids, ...patch }); } catch (e) { toast("Could not save: " + e.message); }
}

async function openFolder(it) {
  try { await api("/api/open", { id: it.ids[0] }); } catch (e) { toast(e.message); }
}

async function openLink(url) {
  try { await api("/api/open-url", { url }); } catch { window.open(url, "_blank", "noopener"); }
}

/* ------------------------------------------------------------- events */
document.addEventListener("click", (e) => {
  const t = e.target;
  const b = t.closest(".btn");
  if (b) { // material ripple
    const r = b.getBoundingClientRect(), d = Math.max(r.width, r.height) * 2;
    const s = document.createElement("span");
    s.className = "ripple";
    Object.assign(s.style, { width: d + "px", height: d + "px", left: e.clientX - r.left - d / 2 + "px", top: e.clientY - r.top - d / 2 + "px" });
    b.append(s); setTimeout(() => s.remove(), 600);
  }
  const link = t.closest("a[data-link]");
  if (link) { e.preventDefault(); return openLink(link.href); }

  if (t.closest("[data-close]") || (t.classList.contains("modal") && t.id !== "setup")) return closeModals();

  const chip = t.closest(".chip[data-mood]");
  if (chip) { prefs.mood = chip.dataset.mood; savePrefs(); return render(false); }

  const head = t.closest(".group-head");
  if (head) { const k = head.dataset.group; S.closed.has(k) ? S.closed.delete(k) : S.closed.add(k); head.parentElement.classList.toggle("closed"); return; }

  const hero = t.closest("[data-hero]");
  if (hero) {
    if (hero.dataset.hero === "shuffle") return renderHero(true);
    return openDetail(S.heroKey);
  }

  const card = t.closest(".card");
  if (card) return openDetail(card.dataset.key);

  const d = t.closest("[data-d]")?.dataset.d;
  if (currentKey && d) {
    const it = S.items.find((i) => i.key === currentKey);
    if (d === "watched") return setState(it, { watched: !it.watched });
    if (d === "fav") return setState(it, { favorite: !it.favorite });
    if (d === "open") return openFolder(it);
  }
});

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closeModals();
  if (e.key === "/" && !/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName)) { e.preventDefault(); $("#search").focus(); }
  if (e.key === "Enter" && document.activeElement.classList.contains("card")) openDetail(document.activeElement.dataset.key);
});

let searchTimer;
$("#search").addEventListener("input", (e) => { clearTimeout(searchTimer); searchTimer = setTimeout(() => { S.query = e.target.value; render(false); }, 120); });
$("#genre").addEventListener("change", (e) => { prefs.genre = e.target.value; savePrefs(); render(false); });
$("#sort").addEventListener("change", (e) => { prefs.sort = e.target.value; savePrefs(); render(false); });
$("#min-rating").addEventListener("input", (e) => { prefs.min = +e.target.value; savePrefs(); render(false); });
$("#group").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { prefs.group = b.dataset.v; savePrefs(); render(); } });
for (const [id, key] of [["#t-unwatched", "unwatched"], ["#t-fav", "fav"]]) {
  $(id).addEventListener("click", () => { prefs[key] = !prefs[key]; savePrefs(); render(false); });
}
$("#btn-surprise").addEventListener("click", () => { if (!S.filtered.length) return toast("Nothing to pick from yet"); renderHero(true); window.scrollTo({ top: 0, behavior: "smooth" }); });

/* ------------------------------------------------------------- first-run API key setup */
function showSetup() { showModal("#setup"); setTimeout(() => $("#s-omdb").focus(), 50); }
$("#s-save").addEventListener("click", async () => {
  const omdb = $("#s-omdb").value.trim(), err = $("#s-error"), btn = $("#s-save");
  err.hidden = true;
  if (!omdb && !S.hasKeys) { err.textContent = "Enter your OMDb key to continue. It's free — use the “Get free key” button."; err.hidden = false; return; }
  btn.disabled = true; btn.textContent = "Checking key…";
  try {
    await api("/api/settings", { omdb, tmdb: $("#s-tmdb").value });
    S.hasKeys = true;
    $("#setup").hidden = true; document.body.style.overflow = "";
    toast("Keys saved");
    await load();
    if (!S.items.length) openLibrary();
  } catch (e) { err.textContent = e.message; err.hidden = false; }
  btn.disabled = false; btn.textContent = "Save and continue";
});
$("#s-omdb").addEventListener("keydown", (e) => { if (e.key === "Enter") $("#s-save").click(); });

/* ------------------------------------------------------------- library dialog */
async function openLibrary() {
  $("#folder").value = S.folder;
  try {
    const s = await api("/api/settings");
    for (const k of ["omdb", "tmdb"]) { const tag = $(`#${k}-state`); tag.textContent = s[`${k}_set`] ? "saved" : "not set"; tag.className = "badge " + (s[`${k}_set`] ? "ok" : "off"); $(`#${k}`).value = s[k] || ""; $(`#${k}`).type = "password"; }
    $("#btn-show-keys").textContent = "Show keys";
  } catch {}
  const mb = $("#btn-missing");
  mb.hidden = !S.missing;
  mb.textContent = `Fetch missing info (${S.missing})`;
  showModal("#library");
}
$("#btn-library").addEventListener("click", openLibrary);
$("#btn-welcome").addEventListener("click", openLibrary);
$("#btn-browse").addEventListener("click", async () => {
  const b = $("#btn-browse"); b.disabled = true;
  const orig = b.innerHTML;
  b.textContent = "Choosing…";
  try { const r = await api("/api/browse", {}); if (r.folder) $("#folder").value = r.folder; } catch (e) { toast("Could not open the folder dialog: " + e.message + ". Type the path instead."); } finally { b.disabled = false; b.innerHTML = orig; }
});
$("#btn-scan").addEventListener("click", async () => {
  try { await api("/api/scan", { folder: $("#folder").value }); pollScan(); } catch (e) { toast(e.message); }
});
$("#btn-missing").addEventListener("click", async () => {
  try { await api("/api/fetch-missing", {}); pollScan(); } catch (e) { toast(e.message); }
});
$("#btn-keys").addEventListener("click", async () => {
  try {
    await api("/api/settings", { omdb: $("#omdb").value, tmdb: $("#tmdb").value });
    toast("API keys saved"); openLibrary();
  } catch (e) { toast(e.message); }
});

$("#btn-show-keys").addEventListener("click", () => {
  const show = $("#omdb").type === "password";
  for (const k of ["omdb", "tmdb"]) $(`#${k}`).type = show ? "text" : "password";
  $("#btn-show-keys").textContent = show ? "Hide keys" : "Show keys";
});

let polling = false;
async function pollScan() {
  if (polling) return; polling = true;
  $("#progress").hidden = false;
  $("#btn-scan").disabled = true;
  for (;;) {
    const s = await api("/api/scan/status");
    $("#bar").style.width = (s.total ? Math.round((s.done / s.total) * 100) : 4) + "%";
    $("#progress-msg").textContent = `${s.message}${s.total ? ` (${s.done}/${s.total})` : ""}`;
    if (!s.running) { toast(s.message); break; }
    await new Promise((r) => setTimeout(r, 600));
  }
  polling = false;
  $("#btn-scan").disabled = false;
  setTimeout(() => ($("#progress").hidden = true), 1200);
  await load();
  closeModals();
}

/* ------------------------------------------------------------- boot */
async function load() {
  const d = await api("/api/library");
  Object.assign(S, { items: d.items, moods: d.moods, stats: d.stats, folder: d.folder, missing: d.missing, hasKeys: d.has_keys, loaded: true });
  S.moodMap = Object.fromEntries(d.moods.map((m) => [m.key, m]));
  if (prefs.mood !== "all" && !S.moodMap[prefs.mood]) prefs.mood = "all";
  render();
}
load().then(() => { if (!S.hasKeys) showSetup(); }).catch((e) => toast("Failed to load: " + e.message));
