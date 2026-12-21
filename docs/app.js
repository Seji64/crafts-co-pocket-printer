"use strict";

const API = "https://api.fichero.luckjingle.com/api/apis";
const PER_PAGE = 24;
const state = { page: 1, total: 0, category: "", mode: "templates", size: "50x15", current: null, elements: [] };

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
  img.alt = meta;
  card.appendChild(img);
  const m = document.createElement("div");
  m.className = "meta";
  m.textContent = meta;
  card.appendChild(m);
  card.addEventListener("click", onClick);
  return card;
}

let listSeq = 0;

async function loadList() {
  const seq = ++listSeq; // stale responses must not overwrite a newer list
  $("status").textContent = "Lade …";
  try {
    if (state.mode === "materials") {
      const params = new URLSearchParams({ page: String(state.page), per_page: String(PER_PAGE) });
      if (state.category) params.set("materialId", state.category);
      const data = await apiJson(`${API}/public/v1/material_list?${params}`);
      if (seq !== listSeq) return;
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
      if (seq !== listSeq) return;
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
    if (!data.data) throw new Error("nicht gefunden");
    state.current = { kind: "template", ...data.data };
    // z-order, so field indices match the print renderer
    state.elements = [...(state.current.payload?.elements || [])]
      .sort((a, b) => (a.zIndex || 0) - (b.zIndex || 0));
    $("detailTitle").textContent = `Vorlage ${id}`;
    $("detailMeta").textContent =
      `${state.current.width}×${state.current.height} mm · Papier: ${state.current.payload?.paper || "?"}`;
    $("detailPreview").src = state.current.preview_url || "";
    $("livePreview").hidden = true; // server preview until the live render succeeds
    $("detailPreview").hidden = false;
    $("labelMode").checked = false; // "gap" paper in the payload does not imply label mode on a continuous roll
    $("previewMode").checked = false;
    buildFieldForm();
    showDetail();
    updatePreview();
    return true;
  } catch (err) {
    $("status").textContent = `Keine Vorlage mit ID „${id}" gefunden.`;
    return false;
  }
}

function openMaterial(item) {
  state.current = { kind: "material", id: String(item.id), image: item.media?.cover || item.image };
  state.elements = [];
  $("livePreview").hidden = true;
  $("detailPreview").hidden = false;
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
    label.textContent = `${el.type} #${index} `;
    const input = document.createElement("input");
    input.type = "text";
    input.dataset.index = String(index);
    input.value = el.type === "time" && !el.content ? "" : (el.content || "");
    input.placeholder = el.type === "time" ? "(aktuelles Datum)" : "(unverändert)";
    label.appendChild(input);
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

// Re-render the preview from the current field values. Falls back to the
// server preview image when rendering fails.
let previewSeq = 0;
async function updatePreview() {
  if (state.current?.kind !== "template") return;
  const seq = ++previewSeq;
  try {
    const canvas = $("livePreview");
    await renderLivePreview(canvas, state.current, collectFields());
    if (seq !== previewSeq) return;
    canvas.hidden = false;
    $("detailPreview").hidden = true;
  } catch {
    $("livePreview").hidden = true;
    $("detailPreview").hidden = false;
  }
}

let previewTimer;
$("fieldForm").addEventListener("input", () => {
  clearTimeout(previewTimer);
  previewTimer = setTimeout(updatePreview, 200);
});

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
    payload.copies = Number($("copies").value) || 1;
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
  const printBtn = $("printBtn");
  if (!cfg?.url || !cfg?.token) {
    if (await copyYaml(service, payload)) {
      $("printStatus").textContent = "Kein HA verbunden — YAML in Zwischenablage kopiert.";
    } else {
      $("printStatus").textContent = "Kein HA verbunden und Zwischenablage nicht verfügbar.";
    }
    return;
  }
  const address = $("haAddress").value.trim() || cfg.address || "";
  if (address) payload.address = address;
  printBtn.disabled = true;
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
  } finally {
    printBtn.disabled = false;
  }
}

async function copyYaml(service, payload) {
  try {
    await navigator.clipboard.writeText(DocLib.yamlLines(service, payload));
    return true;
  } catch {
    return false;
  }
}

$("mode").addEventListener("change", (e) => {
  state.mode = e.target.value;
  state.category = "";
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
  if (!DocLib.isTemplateId(id)) {
    $("status").textContent = "Bitte eine Vorlagen-ID eingeben, z. B. A90737 oder B1132.";
    return;
  }
  $("status").textContent = `Suche ${id.trim()} …`;
  await openDetail(id.trim());
}

let searchTimer;
$("search").addEventListener("input", (e) => {
  clearTimeout(searchTimer);
  if (DocLib.isTemplateId(e.target.value)) {
    searchTimer = setTimeout(() => lookupById(e.target.value), 600);
  }
});
$("search").addEventListener("keydown", (e) => {
  if (e.key === "Enter") { clearTimeout(searchTimer); lookupById(e.target.value); }
});
$("fieldForm").addEventListener("submit", (e) => e.preventDefault()); // Enter must not reload the page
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
