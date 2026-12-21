const { test } = require("node:test");
const assert = require("node:assert/strict");
const { isTemplateId, yamlValue, yamlLines, formatTemplateTime } = require("../docs/lib.js");

test("isTemplateId accepts real server ids", () => {
  assert.equal(isTemplateId("A90737"), true);
  assert.equal(isTemplateId("B1132"), true);
  assert.equal(isTemplateId("  A90737 "), true);
});

test("isTemplateId rejects free text and short ids", () => {
  assert.equal(isTemplateId("Mood"), false);
  assert.equal(isTemplateId("A12"), false);
  assert.equal(isTemplateId(""), false);
  assert.equal(isTemplateId("A90737 extra"), false);
});

test("yamlValue quotes strings, keeps numbers and booleans", () => {
  assert.equal(yamlValue("Milch"), '"Milch"');
  assert.equal(yamlValue('a "b"'), '"a \\"b\\""');
  assert.equal(yamlValue(2), "2");
  assert.equal(yamlValue(true), "true");
});

test("yamlLines builds a service call with nested fields", () => {
  const out = yamlLines("print_server_template", {
    template: "B1132",
    fields: { "0": "Milch", "1": "2" },
    density: 1,
  });
  assert.equal(out, [
    "service: crafts_co_pocket_printer.print_server_template",
    "data:",
    '  template: "B1132"',
    "  fields:",
    '    "0": "Milch"',
    '    "1": "2"',
    "  density: 1",
  ].join("\n"));
});

test("yamlLines omits the fields block when empty", () => {
  assert.equal(yamlLines("print_image", { url: "https://x/y.png" }),
    'service: crafts_co_pocket_printer.print_image\ndata:\n  url: "https://x/y.png"');
});

test("formatTemplateTime formats date tokens and deltas", () => {
  const now = new Date(2026, 11, 21, 12, 30, 5); // 21.12.2026 12:30:05
  assert.equal(formatTemplateTime({}, now), "2026.12.21");
  assert.equal(formatTemplateTime({ dateFormat: "yyyy-MM-dd HH:mm:ss" }, now), "2026-12-21 12:30:05");
  assert.equal(formatTemplateTime({ dateFormat: "dd.MM.yyyy", dayDelta: 1 }, now), "22.12.2026");
  assert.equal(formatTemplateTime({ dateFormat: "yyyy.MM.dd", monthDelta: 1 }, now), "2027.01.21");
  assert.equal(formatTemplateTime({ dateFormat: "yyyy.MM.dd", yearDelta: -1 }, now), "2025.12.21");
});
