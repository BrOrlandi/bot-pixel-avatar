/**
 * Pure browser-side prompt builder & Canvas pixel-art post-processing.
 * Mirrors src/bot_pixel_avatar/pixel.py 1:1 with zero backend dependencies.
 */

export const SIDE = 512;

export const STYLE_PROMPT =
  "Pixel art game sprite in exactly the same style as the first {n} reference images (they are style " +
  "examples only: do not copy their subjects, clothing, hats, accessories or props): chunky visible pixels " +
  "(about 48 pixels tall overall), crisp dark 1-pixel outline, flat colors with 2-3 shading tones per color, " +
  "no anti-aliasing, no gradients, no text, no letters, no drop shadow, cute chibi proportions, three-quarter " +
  "view, centered, filling about 80% of the frame. Solid flat magenta background (#FF00FF) everywhere " +
  "outside the sprite, including any gaps and holes inside it; do not use magenta in the sprite. " +
  "Nothing else in the scene. {extra}Subject: ";

export const REFERENCES_HINT =
  "The remaining reference images show what the subject looks like: follow their shapes " +
  "and colors, redrawn as a pixel art sprite. ";

const MODE_WORDS = {
  icon: "icon",
  "ícone": "icon",
  icone: "icon",
  object: "icon",
  objeto: "icon",
  robot: "robot",
  "robô": "robot",
  robo: "robot",
  bot: "robot",
  character: "robot",
  personagem: "robot",
};

export function normalizeMode(value) {
  return MODE_WORDS[String(value || "").trim().toLowerCase()] || null;
}

export function subjectForRole(name, description = "", mode = "icon") {
  const role =
    `an AI assistant called "${name || "bot"}"` +
    (description ? ` whose job is: ${description}` : "");
  if (mode === "robot") {
    return (
      `a small cute robot character that personifies ${role}, wearing or holding the most ` +
      "recognizable tools and props of that job. Do not copy clothing, hats or props " +
      "from the style reference images (no chef hat, apron or backpack unless this job really " +
      "uses one); give it a hat or outfit only if it clearly belongs to this job, otherwise a " +
      "bare robot head. No text, no screens with writing."
    );
  }
  return (
    `one single concrete object (or a tight group of two or three objects) that clearly ` +
    `symbolizes ${role}, like an app icon. An object only: no character, no robot, no ` +
    "person, no face, no eyes, no hands. No text, no screens with writing."
  );
}

export function buildSubject({
  name = "",
  description = "",
  subject = "",
  details = "",
  mode = "icon",
} = {}) {
  const normMode = normalizeMode(mode) || "icon";
  let main;
  if (subject && subject.trim()) {
    main = subject.trim();
    if (normMode === "robot" && !main.toLowerCase().includes("robot")) {
      main = `a small cute robot character: ${main}`;
    } else if (normMode === "icon") {
      main = `${main}. An object only: no character, no robot, no person, no face, no eyes, no hands`;
    }
  } else {
    main = subjectForRole(name.trim() || "bot", description.trim(), normMode);
  }

  if (details && details.trim()) {
    main = `${main}. Extra direction from the user: ${details.trim()}`;
  }
  return main;
}

export function buildPrompt(subject, nStyle, hasExtraRefs) {
  return (
    STYLE_PROMPT.replace("{n}", String(nStyle)).replace(
      "{extra}",
      hasExtraRefs ? REFERENCES_HINT : ""
    ) + subject
  );
}

function isMagenta(r, g, b) {
  return r > 170 && b > 170 && g < 100 && Math.abs(r - b) < 80;
}

/**
 * Remove magenta background (chroma-key, including enclosed holes) or fall back to
 * border flood-fill when the model returns a white background.
 */
export function removeBackground(imageData, tolerance = 40) {
  const { width: w, height: h, data } = imageData;
  const idx = (x, y) => (y * w + x) * 4;

  const tl = idx(0, 0);
  const br = idx(w - 1, h - 1);
  if (
    isMagenta(data[tl], data[tl + 1], data[tl + 2]) &&
    isMagenta(data[br], data[br + 1], data[br + 2])
  ) {
    for (let i = 0; i < data.length; i += 4) {
      if (isMagenta(data[i], data[i + 1], data[i + 2])) {
        data[i] = 0;
        data[i + 1] = 0;
        data[i + 2] = 0;
        data[i + 3] = 0;
      }
    }
    return imageData;
  }

  // White background flood-fill fallback
  const seen = new Uint8Array(w * h);
  const stack = [];
  for (let x = 0; x < w; x++) {
    stack.push(x, 0, x, h - 1);
  }
  for (let y = 0; y < h; y++) {
    stack.push(0, y, w - 1, y);
  }

  const threshold = 255 - tolerance;
  while (stack.length > 0) {
    const y = stack.pop();
    const x = stack.pop();
    const pos = y * w + x;
    if (seen[pos]) continue;
    seen[pos] = 1;

    const p = pos * 4;
    const r = data[p];
    const g = data[p + 1];
    const b = data[p + 2];
    const a = data[p + 3];
    if (a > 0 && Math.min(r, g, b) < threshold) continue;

    data[p] = 0;
    data[p + 1] = 0;
    data[p + 2] = 0;
    data[p + 3] = 0;

    if (x + 1 < w && !seen[pos + 1]) stack.push(x + 1, y);
    if (x - 1 >= 0 && !seen[pos - 1]) stack.push(x - 1, y);
    if (y + 1 < h && !seen[pos + w]) stack.push(x, y + 1);
    if (y - 1 >= 0 && !seen[pos - w]) stack.push(x, y - 1);
  }

  return imageData;
}

/**
 * Decode a raw image Blob/URL, remove its background, tightly crop it, and scale
 * with nearest-neighbor interpolation to a crisp transparent square PNG.
 *
 * Returns { dataUrl, base64, blob, width, height }.
 */
export async function postprocessSprite(imageBlob, { size = SIDE, margin = 0.02 } = {}) {
  const bitmap = await createImageBitmap(imageBlob);
  const srcCanvas = document.createElement("canvas");
  srcCanvas.width = bitmap.width;
  srcCanvas.height = bitmap.height;
  const srcCtx = srcCanvas.getContext("2d", { willReadFrequently: true });
  srcCtx.drawImage(bitmap, 0, 0);
  bitmap.close?.();

  const imgData = srcCtx.getImageData(0, 0, srcCanvas.width, srcCanvas.height);
  removeBackground(imgData);
  srcCtx.putImageData(imgData, 0, 0);

  // Compute tight alpha bounding box
  const { width: w, height: h, data } = imgData;
  let minX = w, minY = h, maxX = -1, maxY = -1;
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      if (data[(y * w + x) * 4 + 3] > 0) {
        if (x < minX) minX = x;
        if (y < minY) minY = y;
        if (x > maxX) maxX = x;
        if (y > maxY) maxY = y;
      }
    }
  }
  if (maxX < minX || maxY < minY) {
    throw new Error("The generated image was empty after removing the background.");
  }

  const cropW = maxX - minX + 1;
  const cropH = maxY - minY + 1;
  const side = Math.max(1, Math.round(Math.max(cropW, cropH) * (1 + 2 * margin)));

  const frameCanvas = document.createElement("canvas");
  frameCanvas.width = side;
  frameCanvas.height = side;
  const frameCtx = frameCanvas.getContext("2d");
  frameCtx.imageSmoothingEnabled = false;
  frameCtx.drawImage(
    srcCanvas,
    minX,
    minY,
    cropW,
    cropH,
    Math.floor((side - cropW) / 2),
    Math.floor((side - cropH) / 2),
    cropW,
    cropH
  );

  const outCanvas = document.createElement("canvas");
  outCanvas.width = size;
  outCanvas.height = size;
  const outCtx = outCanvas.getContext("2d");
  outCtx.imageSmoothingEnabled = false;
  outCtx.drawImage(frameCanvas, 0, 0, side, side, 0, 0, size, size);

  const dataUrl = outCanvas.toDataURL("image/png");
  const base64 = dataUrl.split(",")[1];
  const blob = await new Promise((resolve) => outCanvas.toBlob(resolve, "image/png"));
  return { dataUrl, base64, blob, width: size, height: size };
}
