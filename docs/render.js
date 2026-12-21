"use strict";
// Live preview renderer: mirrors server_templates.py (600 units -> 384 px,
// elements in z-order, fields override content by index or element id).
// QR/barcode have no JS encoder here — they render as labelled boxes.
const PREVIEW_SCALE = 384 / 600;
const imageCache = new Map();

async function loadPreviewImage(url) {
  if (imageCache.has(url)) return imageCache.get(url);
  const img = new Image();
  img.crossOrigin = "anonymous"; // CDN sends Access-Control-Allow-Origin: *
  img.referrerPolicy = "no-referrer";
  const loaded = new Promise((resolve, reject) => {
    img.onload = () => resolve(img);
    img.onerror = reject;
  });
  img.src = url;
  const result = await loaded;
  imageCache.set(url, result);
  return result;
}

function wrapLines(ctx, text, maxW) {
  const lines = [];
  for (const paragraph of String(text).split("\n")) {
    let current = "";
    for (const word of paragraph.split(" ")) {
      const candidate = `${current} ${word}`.trim();
      if (ctx.measureText(candidate).width <= maxW || !current) current = candidate;
      else { lines.push(current); current = word; }
    }
    lines.push(current);
  }
  return lines;
}

function drawText(ctx, el, content, sx, sy, sw, sh, scale) {
  const size = Math.max(8, Math.round(Number(el.fontSize || 32) * scale));
  ctx.font = `${el.isBold ? "bold " : ""}${size}px system-ui, sans-serif`;
  ctx.fillStyle = "#000";
  ctx.textBaseline = "alphabetic";
  const lines = wrapLines(ctx, content, sw);
  const align = el.textAlign ?? 1;
  const lineHeight = (m) => m.actualBoundingBoxAscent + m.actualBoundingBoxDescent;
  const drawLine = (line, x, y) => {
    const m = ctx.measureText(line);
    const lx = align === 0 ? x : align === 2 ? x + sw - m.width : x + (sw - m.width) / 2;
    ctx.fillText(line, lx, y + m.actualBoundingBoxAscent);
    return lineHeight(m);
  };
  if (el.rotation) {
    // Draw into a patch, then rotate the block once (canvas rotate is
    // clockwise for positive angles, matching PIL rotate(-deg)).
    const patch = document.createElement("canvas");
    patch.width = Math.ceil(sw) + 8;
    patch.height = Math.ceil(sh) + 8;
    const pctx = patch.getContext("2d");
    pctx.font = ctx.font;
    pctx.fillStyle = "#000";
    pctx.textBaseline = "alphabetic";
    let py = 4;
    for (const line of lines) {
      const m = pctx.measureText(line);
      const px = align === 0 ? 4 : align === 2 ? 4 + sw - m.width : 4 + (sw - m.width) / 2;
      pctx.fillText(line, px, py + m.actualBoundingBoxAscent);
      py += lineHeight(m) + Math.max(2, 4 * scale);
    }
    ctx.save();
    ctx.translate(sx + sw / 2, sy + sh / 2);
    ctx.rotate(Number(el.rotation) * Math.PI / 180);
    ctx.drawImage(patch, -patch.width / 2, -patch.height / 2);
    ctx.restore();
    return;
  }
  let y = sy;
  for (const line of lines) y += drawLine(line, sx, y) + Math.max(2, 4 * scale);
}

function drawShape(ctx, el, sx, sy, sw, sh, scale) {
  const width = Math.max(1, Math.round(Number(el.strokeWidth ?? 2) * scale));
  ctx.lineWidth = width;
  ctx.strokeStyle = "#000";
  ctx.fillStyle = "#000";
  const kind = el.shapeType || "rect";
  if (kind === "ellipse") {
    ctx.beginPath();
    ctx.ellipse(sx + sw / 2, sy + sh / 2, sw / 2, sh / 2, 0, 0, Math.PI * 2);
    if (el.fillMode === "fill") ctx.fill();
    ctx.stroke();
  } else if (kind === "line") {
    ctx.beginPath();
    ctx.moveTo(sx, sy + sh / 2);
    ctx.lineTo(sx + sw, sy + sh / 2);
    ctx.stroke();
  } else {
    const radius = Number(el.cornerRadius || 0) * scale;
    ctx.beginPath();
    if (radius > 0 && typeof ctx.roundRect === "function") ctx.roundRect(sx, sy, sw, sh, radius);
    else ctx.rect(sx, sy, sw, sh);
    if (el.fillMode === "fill") ctx.fill();
    ctx.stroke();
  }
}

function drawTable(ctx, el, sx, sy, sw, sh, scale) {
  const cols = Math.max(1, Number(el.tableCols || 1));
  const rows = Math.max(1, Number(el.tableRows || 1));
  const cw = sw / cols;
  const ch = sh / rows;
  ctx.lineWidth = Math.max(1, Math.round(Number(el.tableBorderWidth ?? 2) * scale));
  ctx.strokeStyle = "#000";
  for (let r = 0; r <= rows; r++) {
    ctx.beginPath(); ctx.moveTo(sx, sy + r * ch); ctx.lineTo(sx + sw, sy + r * ch); ctx.stroke();
  }
  for (let c = 0; c <= cols; c++) {
    ctx.beginPath(); ctx.moveTo(sx + c * cw, sy); ctx.lineTo(sx + c * cw, sy + sh); ctx.stroke();
  }
  ctx.fillStyle = "#000";
  ctx.font = `${Math.max(8, Math.round(Number(el.fontSize || 24) * scale))}px system-ui, sans-serif`;
  const contents = el.tableCellContents || [];
  for (let r = 0; r < Math.min(rows, contents.length); r++) {
    for (let c = 0; c < Math.min(cols, (contents[r] || []).length); c++) {
      if (contents[r][c]) ctx.fillText(String(contents[r][c]), sx + c * cw + 4, sy + r * ch + 2 + ctx.measureText(String(contents[r][c])).actualBoundingBoxAscent);
    }
  }
}

function drawPlaceholder(ctx, sx, sy, sw, sh, label) {
  ctx.save();
  ctx.strokeStyle = "#888";
  ctx.lineWidth = 1;
  ctx.setLineDash([4, 3]);
  ctx.strokeRect(sx, sy, sw, sh);
  ctx.setLineDash([]);
  ctx.fillStyle = "#888";
  ctx.font = `${Math.max(8, Math.min(16, Math.round(sh / 3)))}px system-ui, sans-serif`;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(label, sx + sw / 2, sy + sh / 2);
  ctx.restore();
}

async function renderLivePreview(canvas, template, fields) {
  const elements = [...((template.payload || {}).elements || [])]
    .sort((a, b) => (a.zIndex || 0) - (b.zIndex || 0));
  if (!elements.length) throw new Error("Vorlage ohne Elemente");
  // Editor canvas (600 units) is only a viewport: fit the bounding box
  // of all elements, so nothing is clipped at x=0 / width 384.
  const minX = Math.min(...elements.map((e) => Number(e.x || 0)));
  const minY = Math.min(...elements.map((e) => Number(e.y || 0)));
  const maxX = Math.max(...elements.map((e) => Number(e.x || 0) + Number(e.width || 0)));
  const maxY = Math.max(...elements.map((e) => Number(e.y || 0) + Number(e.height || 0)));
  // Like prepare_image(): never wider than the 384 px print width.
  const scale = Math.min(PREVIEW_SCALE, 384 / Math.max(1, maxX - minX));
  canvas.width = Math.max(1, Math.ceil((maxX - minX) * scale) + 8);
  canvas.height = Math.max(1, Math.ceil((maxY - minY) * scale) + 8);
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#fff";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  const override = (el, index) =>
    fields && (fields[String(index)] ?? fields[el.id]) !== undefined
      ? String(fields[String(index)] ?? fields[el.id]) : null;
  for (let index = 0; index < elements.length; index++) {
    const el = elements[index];
    const sx = (Number(el.x || 0) - minX) * scale;
    const sy = (Number(el.y || 0) - minY) * scale;
    const sw = Math.max(1, Number(el.width || 0) * scale);
    const sh = Math.max(1, Number(el.height || 0) * scale);
    const ov = override(el, index);
    switch (el.type) {
      case "text":
        drawText(ctx, el, ov ?? String(el.content || ""), sx, sy, sw, sh, scale);
        break;
      case "time": {
        const content = String(el.content || "");
        drawText(ctx, el, ov ?? (content || DocLib.formatTemplateTime(el)), sx, sy, sw, sh, scale);
        break;
      }
      case "image": {
        if (!el.imagePath) break;
        try {
          const tile = await loadPreviewImage(el.imagePath);
          if (el.keepAspectRatio) {
            const scale = Math.min(sw / tile.width, sh / tile.height);
            ctx.drawImage(tile, sx + (sw - tile.width * scale) / 2, sy + (sh - tile.height * scale) / 2,
              tile.width * scale, tile.height * scale);
          } else ctx.drawImage(tile, sx, sy, sw, sh);
        } catch { /* broken template image: skip, like the Python renderer */ }
        break;
      }
      case "shape": drawShape(ctx, el, sx, sy, sw, sh, scale); break;
      case "qrcode": if (ov ?? el.content) drawPlaceholder(ctx, sx, sy, sw, sh, "QR"); break;
      case "barcode": if (ov ?? el.content) drawPlaceholder(ctx, sx, sy, sw, sh, "Barcode"); break;
      case "table": drawTable(ctx, el, sx, sy, sw, sh, scale); break;
    }
  }
  return true;
}
