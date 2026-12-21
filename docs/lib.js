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

const DocLib = { isTemplateId, yamlValue, yamlLines };
if (typeof module !== "undefined") module.exports = DocLib;
