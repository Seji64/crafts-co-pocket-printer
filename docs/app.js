"use strict";

const API = "https://api.fichero.luckjingle.com/api/apis";
const PER_PAGE = 24;
const state = { page: 1, total: 0, category: "", search: "", mode: "templates", size: "50x15", current: null, elements: [] };

const $ = (id) => document.getElementById(id);

async function apiJson(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data = await res.json();
  if (data.code && data.code !== 200) throw new Error(data.msg || data.message || `API ${data.code}`);
  return data;
}

function fillCategorySelect(groups) {
  const select = $("category");
  select.innerHTML = '<option value="">Alle Kategorien</option>';
  for (const group of groups) {
    for (const child of group.children || []) {
      const opt = document.createElement("option");
      opt.value = String(child.id);
      opt.textContent = `${group.name} / ${child.name}`;
      select.appendChild(opt);
    }
  }
}

async function loadCategories() {
  try {
    if (state.mode === "materials") {
      const data = await apiJson(`${API}/public/material`);
      fillCategorySelect(data.data || []);
    } else {
      const data = await apiJson(`${API}/public/template_categories?labelKind=0`);
      fillCategorySelect(data.data?.categories || []);
    }
  } catch (err) {
    console.warn("Kategorien nicht geladen:", err);
  }
}

function makeCard(imageUrl, meta, onClick) {
  const card = document.createElement("div");
  card.className = "card";
  const img = document.createElement("img");
  img.loading = "lazy";
  img.referrerPolicy = "no-referrer"; // CDN blocks foreign referers (403)
  img.src = imageUrl;
  img.alt = "";
  card.appendChild(img);
  const m = document.createElement("div");
  m.className = "meta";
  m.textContent = meta;
  card.appendChild(m);
  card.addEventListener("click", onClick);
  return card;
}

async function loadList() {
  $("status").textContent = "Lade …";
  try {
    if (state.mode === "materials") {
      const params = new URLSearchParams({ page: String(state.page), per_page: String(PER_PAGE) });
      if (state.category) params.set("materialId", state.category);
      const data = await apiJson(`${API}/public/v1/material_list?${params}`);
      state.total = data.total || 0;
      const grid = $("grid");
      grid.innerHTML = "";
      for (const item of data.data || []) {
        grid.appendChild(makeCard(item.media?.cover || item.image, `${item.id}`, () => openMaterial(item)));
      }
    } else {
      const params = new URLSearchParams({
        page: String(state.page), per_page: String(PER_PAGE), labelKind: "0",
      });
      if (state.mode === "labels") {
        const [w, h] = state.size.split("x");
        params.set("width", w);
        params.set("height", h);
      }
      if (state.category) params.set("template_id", state.category);
      const data = await apiJson(`${API}/app/flutter/public/template_list?${params}`);
      state.total = data.total || 0;
      const grid = $("grid");
      grid.innerHTML = "";
      for (const item of data.data || []) {
        grid.appendChild(makeCard(item.preview_url, `${item.id} · ${item.width}×${item.height} mm`, () => openDetail(item.id)));
      }
    }
    $("pageInfo").textContent = `Seite ${state.page} · ${state.total} Treffer`;
    $("prevPage").disabled = state.page <= 1;
    $("nextPage").disabled = state.page * PER_PAGE >= state.total;
    $("status").textContent = "";
  } catch (err) {
    $("status").textContent = `Fehler: ${err.message}`;
  }
}

async function openDetail(id) {
  try {
    const data = await apiJson(`${API}/app/flutter/public/template/${encodeURIComponent(id)}`);
    state.current = { kind: "template", ...data.data };
    state.elements = state.current.payload?.elements || [];
    $("detailTitle").textContent = `Vorlage ${id}`;
    $("detailMeta").textContent =
      `${state.current.width}×${state.current.height} mm · Papier: ${state.current.payload?.paper || "?"}`;
    $("detailPreview").src = state.current.preview_url || "";
    $("labelMode").checked = false; // "gap" paper in the payload does not imply label mode on a continuous roll
    $("previewMode").checked = false;
    buildFieldForm();
    showDetail();
  } catch (err) {
    $("status").textContent = `Fehler: ${err.message}`;
  }
}

function openMaterial(item) {
  state.current = { kind: "material", id: String(item.id), image: item.media?.cover || item.image };
  state.elements = [];
  $("detailTitle").textContent = `Material ${item.id}`;
  $("detailMeta").textContent = "Sticker-Bild — wird als Bild gedruckt";
  $("detailPreview").src = state.current.image;
  $("labelMode").checked = false;
  $("previewMode").checked = false;
  $("fieldForm").innerHTML = '<p class="hint">Materialien sind fertige Bilder ohne Felder.</p>';
  showDetail();
}

function showDetail() {
  $("previewMode").disabled = state.current.kind !== "template";
  $("detail").hidden = false;
  $("gridWrap").hidden = true;
  $("detail").scrollIntoView();
}

function buildFieldForm() {
  const form = $("fieldForm");
  form.innerHTML = "";
  state.elements.forEach((el, index) => {
    if (!["text", "time", "qrcode", "barcode"].includes(el.type)) return;
    const label = document.createElement("label");
    const value = el.type === "time" && !el.content ? "" : (el.content || "");
    label.innerHTML = `${el.type} #${index} <input type="text" data-index="${index}" value="">`;
    label.querySelector("input").value = value;
    label.querySelector("input").placeholder = el.type === "time" ? "(aktuelles Datum)" : "(unverändert)";
    form.appendChild(label);
  });
  if (!form.children.length) {
    form.innerHTML = '<p class="hint">Keine bearbeitbaren Elemente (nur Bilder/Formen).</p>';
  }
}

function collectFields() {
  const fields = {};
  $("fieldForm").querySelectorAll("input[data-index]").forEach((input) => {
    if (input.value.trim()) fields[input.dataset.index] = input.value;
  });
  return fields;
}

function haConfig() {
  try {
    return JSON.parse(localStorage.getItem("ha-config") || "null");
  } catch {
    return null;
  }
}

function buildPayload() {
  const density = $("density").value;
  if (state.current.kind === "material") {
    const payload = { url: state.current.image };
    if (density) payload.density = Number(density);
    if ($("labelMode").checked) payload.label = true;
    return { service: "print_image", payload };
  }
  const payload = { template: state.current.id, fields: collectFields() };
  if (density) payload.density = Number(density);
  payload.copies = Number($("copies").value) || 1;
  if ($("labelMode").checked) payload.label = true;
  if ($("previewMode").checked) payload.preview = true;
  return { service: "print_server_template", payload };
}

async function printCurrent() {
  if (!state.current) return;
  const { service, payload } = buildPayload();
  const cfg = haConfig();
  if (!cfg?.url || !cfg?.token) {
    copyYaml(service, payload);
    $("printStatus").textContent = "Kein HA verbunden — YAML in Zwischenablage kopiert.";
    return;
  }
  const address = $("haAddress").value.trim() || cfg.address || "";
  if (address) payload.address = address;
  $("printStatus").textContent = "Drucke …";
  try {
    const res = await fetch(`${cfg.url.replace(/\/$/, "")}/api/services/crafts_co_pocket_printer/${service}`, {
      method: "POST",
      headers: { "Authorization": `Bearer ${cfg.token}`, "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    $("printStatus").textContent = "✅ Gedruckt";
  } catch (err) {
    $("printStatus").textContent = `Fehler: ${err.message}`;
  }
}

function yamlValue(value) {
  if (typeof value === "string") return JSON.stringify(value);
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  return JSON.stringify(value);
}

function copyYaml(service, payload) {
  const lines = [`service: crafts_co_pocket_printer.${service}`, "data:"];
  for (const [key, value] of Object.entries(payload)) {
    if (key === "fields" && Object.keys(value).length) {
      lines.push("  fields:");
      for (const [fk, fv] of Object.entries(value)) lines.push(`    ${JSON.stringify(fk)}: ${yamlValue(fv)}`);
    } else {
      lines.push(`  ${key}: ${yamlValue(value)}`);
    }
  }
  navigator.clipboard?.writeText(lines.join("\n"));
}

$("mode").addEventListener("change", (e) => {
  state.mode = e.target.value;
  state.category = "";
  state.search = "";
  state.page = 1;
  $("search").value = "";
  $("size").hidden = state.mode !== "labels";
  $("search").hidden = state.mode === "materials";
  loadCategories();
  loadList();
});
$("size").addEventListener("change", (e) => { state.size = e.target.value; state.page = 1; loadList(); });
$("category").addEventListener("change", (e) => { state.category = e.target.value; state.page = 1; loadList(); });
// Server "names" are just timestamps (2026.08.10 …), so free-text search
// is meaningless. The only stable handle is the template id (A90737, B1132).
async function lookupById(id) {
  id = id.trim();
  if (!/^[A-Za-z]?\d{3,}$/.test(id)) {
    $("status").textContent = "Bitte eine Vorlagen-ID eingeben, z. B. A90737 oder B1132.";
    return;
  }
  $("status").textContent = `Suche ${id} …`;
  try {
    const data = await apiJson(`${API}/app/flutter/public/template/${encodeURIComponent(id)}`);
    if (!data.data) throw new Error("nicht gefunden");
    $("status").textContent = "";
    state.current = { kind: "template", ...data.data };
    state.elements = state.current.payload?.elements || [];
    $("detailTitle").textContent = `Vorlage ${id}`;
    $("detailMeta").textContent =
      `${state.current.width}×${state.current.height} mm · Papier: ${state.current.payload?.paper || "?"}`;
    $("detailPreview").src = state.current.preview_url || "";
    $("labelMode").checked = false;
    $("previewMode").checked = false;
    buildFieldForm();
    showDetail();
  } catch (err) {
    $("status").textContent = `Keine Vorlage mit ID „${id}" gefunden.`;
  }
}

let searchTimer;
$("search").addEventListener("input", (e) => {
  clearTimeout(searchTimer);
  const value = e.target.value;
  if (/^[A-Za-z]?\d{3,}$/.test(value.trim())) {
    searchTimer = setTimeout(() => lookupById(value), 600);
  }
});
$("search").addEventListener("keydown", (e) => {
  if (e.key === "Enter") { clearTimeout(searchTimer); lookupById(e.target.value); }
});
$("prevPage").addEventListener("click", () => { if (state.page > 1) { state.page--; loadList(); } });
$("nextPage").addEventListener("click", () => { state.page++; loadList(); });
$("back").addEventListener("click", () => { $("detail").hidden = true; $("gridWrap").hidden = false; });
$("printBtn").addEventListener("click", printCurrent);
$("copyYaml").addEventListener("click", () => {
  if (state.current) {
    const { service, payload } = buildPayload();
    copyYaml(service, payload);
  }
});
$("haSettings").addEventListener("click", () => {
  const cfg = haConfig();
  if (cfg) { $("haUrl").value = cfg.url || ""; $("haToken").value = cfg.token || ""; $("haAddress").value = cfg.address || ""; }
  $("haPanel").hidden = !$("haPanel").hidden;
});
$("haSave").addEventListener("click", () => {
  localStorage.setItem("ha-config", JSON.stringify({
    url: $("haUrl").value.trim(), token: $("haToken").value.trim(), address: $("haAddress").value.trim(),
  }));
  $("haStatus").textContent = "Gespeichert";
});
$("haTest").addEventListener("click", async () => {
  const url = $("haUrl").value.trim();
  const token = $("haToken").value.trim();
  if (!url || !token) { $("haStatus").textContent = "URL und Token ausfüllen"; return; }
  try {
    const res = await fetch(`${url.replace(/\/$/, "")}/api/`, { headers: { Authorization: `Bearer ${token}` } });
    $("haStatus").textContent = res.ok ? "✅ Verbindung ok" : `HTTP ${res.status}`;
  } catch (err) {
    $("haStatus").textContent = `Fehler: ${err.message}`;
  }
});

loadCategories();
loadList();
