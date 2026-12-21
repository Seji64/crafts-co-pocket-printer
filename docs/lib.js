// Pure helpers for the template browser — no DOM, unit-tested in test_lib.cjs.
function isTemplateId(id) {
  return /^[A-Za-z]?\d{3,}$/.test(String(id).trim());
}

function yamlValue(value) {
  if (typeof value === "string") return JSON.stringify(value);
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  return JSON.stringify(value);
}

function yamlLines(service, payload) {
  const lines = [`service: crafts_co_pocket_printer.${service}`, "data:"];
  for (const [key, value] of Object.entries(payload)) {
    if (key === "fields" && Object.keys(value).length) {
      lines.push("  fields:");
      for (const [fk, fv] of Object.entries(value)) lines.push(`    ${JSON.stringify(fk)}: ${yamlValue(fv)}`);
    } else {
      lines.push(`  ${key}: ${yamlValue(value)}`);
    }
  }
  return lines.join("\n");
}

// Mirror of server_templates._format_time: yyyy.MM.dd / HH:mm / ss tokens,
// delta fields shift the date (year/month handled manually, like Python).
function formatTemplateTime(el, now = new Date()) {
  const fmt = String(el.dateFormat || "yyyy.MM.dd")
    .replaceAll("yyyy", "%Y").replaceAll("MM", "%m").replaceAll("dd", "%d")
    .replaceAll("HH", "%H").replaceAll("mm", "%M").replaceAll("ss", "%S");
  const when = new Date(now.getTime() +
    (Number(el.dayDelta) || 0) * 86400000 +
    (Number(el.hourDelta) || 0) * 3600000 +
    (Number(el.minuteDelta) || 0) * 60000 +
    (Number(el.secondDelta) || 0) * 1000);
  if (el.yearDelta || el.monthDelta) {
    const monthIndex = when.getMonth() + (Number(el.monthDelta) || 0);
    when.setMonth(monthIndex);
    when.setFullYear(when.getFullYear() + (Number(el.yearDelta) || 0));
  }
  const pad = (n) => String(n).padStart(2, "0");
  const values = { "%Y": String(when.getFullYear()), "%m": pad(when.getMonth() + 1),
    "%d": pad(when.getDate()), "%H": pad(when.getHours()), "%M": pad(when.getMinutes()),
    "%S": pad(when.getSeconds()) };
  return Object.entries(values).reduce((s, [k, v]) => s.replaceAll(k, v), fmt);
}

const DocLib = { isTemplateId, yamlValue, yamlLines, formatTemplateTime };
if (typeof module !== "undefined") module.exports = DocLib;
