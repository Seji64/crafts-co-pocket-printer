"use strict";

const API = "https://api.fichero.luckjingle.com/api/apis";
const PER_PAGE = 24;
const state = { page: 1, total: 0, category: "", search: "", current: null, elements: [] };

const $ = (id) => document.getElementById(id);

async function apiJson(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data = await res.json();
  if (data.code && data.code !== 200) throw new Error(data.msg || data.message || `API ${data.code}`);
  return data;
}

async function loadCategories() {
  try {
    const data = await apiJson(`${API}/public/template_categories?labelKind=1`);
    const select = $("category");
    for (const cat of data.data?.categories || []) {
      for (const child of cat.children || []) {
        const opt = document.createElement("option");
        opt.value = String(child.id);
        opt.textContent = `${cat.name} / ${child.name}`;
        select.appendChild(opt);
      }
    }
  } catch (err) {
    console.warn("Kategorien nicht geladen:", err);
  }
}

async function loadList() {
  $("status").textContent = "Lade …";
  const params = new URLSearchParams({
    page: String(state.page), per_page: String(PER_PAGE), labelKind: "1",
  });
  if (state.category) params.set("template_id", state.category);
  if (state.search) params.set("name", state.search);
  try {
    const data = await apiJson(`${API}/app/flutter/public/template_list?${params}`);
    state.total = data.total || 0;
    const grid = $("grid");
    grid.innerHTML = "";
    for (const item of data.data || []) {
      const card = document.createElement("div");
      card.className = "card";
      card.innerHTML = `<img loading="lazy" src="${item.preview_url}" alt="">
        <div class="meta">${item.id} · ${item.width}×${item.height} mm</div>`;
      card.addEventListener("click", () => openDetail(item.id));
      grid.appendChild(card);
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
    state.current = data.data;
    state.elements = state.current.payload?.elements || [];
    $("detailTitle").textContent = `Vorlage ${id}`;
    $("detailMeta").textContent =
      `${state.current.width}×${state.current.height} mm · Papier: ${state.current.payload?.paper || "?"}`;
    const preview = $("detailPreview");
    preview.src = state.current.preview_url || "";
    $("labelMode").checked = state.current.payload?.paper === "gap";
    $("previewMode").checked = false;
    buildFieldForm();
    $("detail").hidden = false;
    $("gridWrap").hidden = true;
    $("detail").scrollIntoView();
  } catch (err) {
    $("status").textContent = `Fehler: ${err.message}`;
  }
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

async function printTemplate() {
  if (!state.current) return;
  const payload = {
    template: state.current.id,
    fields: collectFields(),
  };
  const density = $("density").value;
  if (density) payload.density = Number(density);
  payload.copies = Number($("copies").value) || 1;
  if ($("labelMode").checked) payload.label = true;
  if ($("previewMode").checked) payload.preview = true;
  const cfg = haConfig();
  if (!cfg?.url || !cfg?.token) {
    copyYaml(payload);
    $("printStatus").textContent = "Kein HA verbunden — YAML in Zwischenablage kopiert.";
    return;
  }
  const address = $("haAddress").value.trim() || cfg.address || "";
  if (address) payload.address = address;
  $("printStatus").textContent = "Drucke …";
  try {
    const res = await fetch(`${cfg.url.replace(/\/$/, "")}/api/services/crafts_co_pocket_printer/print_server_template`, {
      method: "POST",
      headers: {
        "Authorization": `Bearer ${cfg.token}`,
        "Content-Type": "application/json",
      },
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

function copyYaml(payload) {
  const lines = ["service: crafts_co_pocket_printer.print_server_template", "data:"];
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

$("category").addEventListener("change", (e) => { state.category = e.target.value; state.page = 1; loadList(); });
let searchTimer;
$("search").addEventListener("input", (e) => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => { state.search = e.target.value.trim(); state.page = 1; loadList(); }, 400);
});
$("prevPage").addEventListener("click", () => { if (state.page > 1) { state.page--; loadList(); } });
$("nextPage").addEventListener("click", () => { state.page++; loadList(); });
$("back").addEventListener("click", () => { $("detail").hidden = true; $("gridWrap").hidden = false; });
$("printBtn").addEventListener("click", printTemplate);
$("copyYaml").addEventListener("click", () => {
  if (state.current) copyYaml({ template: state.current.id, fields: collectFields() });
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
