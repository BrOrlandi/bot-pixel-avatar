/**
 * Direct browser-to-API image generation providers (100% client-side, BYOK).
 * Both Google Gemini and OpenAI Images APIs support browser CORS natively.
 * API keys are sent directly from the user's browser to the provider — never to any third-party server.
 */

import { buildPrompt, buildSubject, postprocessSprite, SIDE } from "./pixel.js";

export const PROVIDER_DEFAULTS = {
  gemini: {
    label: "Gemini (Nano Banana)",
    defaultModel: "gemini-2.5-flash-image",
    models: ["gemini-2.5-flash-image", "gemini-3-pro-image-preview"],
    keyPlaceholder: "AIza...",
    keyHelpUrl: "https://aistudio.google.com/apikey",
  },
  openai: {
    label: "OpenAI Images",
    defaultModel: "gpt-image-1",
    models: ["gpt-image-1", "gpt-image-1.5"],
    keyPlaceholder: "sk-...",
    keyHelpUrl: "https://platform.openai.com/api-keys",
  },
};

const STYLE_REF_URLS = [
  "./style-refs/health.png",
  "./style-refs/meal-prep.png",
  "./style-refs/travel.png",
];

let cachedStyleRefs = null;

async function fetchBlobAsBase64(blob) {
  const buffer = await blob.arrayBuffer();
  const bytes = new Uint8Array(buffer);
  let binary = "";
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunk));
  }
  return btoa(binary);
}

function base64ToBlob(b64, mimeType = "image/png") {
  const binary = atob(b64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) {
    bytes[i] = binary.charCodeAt(i);
  }
  return new Blob([bytes], { type: mimeType });
}

export async function loadStyleReferences() {
  if (cachedStyleRefs) return cachedStyleRefs;
  const loaded = await Promise.all(
    STYLE_REF_URLS.map(async (url, i) => {
      const resp = await fetch(url);
      if (!resp.ok) {
        throw new Error(`Failed to load bundled style reference (${url}): HTTP ${resp.status}`);
      }
      const blob = await resp.blob();
      return { name: `style-${i + 1}.png`, blob, mimeType: blob.type || "image/png" };
    })
  );
  cachedStyleRefs = loaded;
  return loaded;
}

async function generateWithGemini({ apiKey, prompt, references, model }) {
  const usedModel = model || PROVIDER_DEFAULTS.gemini.defaultModel;
  const url = `https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(usedModel)}:generateContent`;

  const parts = [];
  for (const ref of references) {
    parts.push({
      inlineData: {
        mimeType: ref.mimeType || "image/png",
        data: await fetchBlobAsBase64(ref.blob),
      },
    });
  }
  parts.push({ text: prompt });

  const resp = await fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "x-goog-api-key": apiKey.trim(),
    },
    body: JSON.stringify({
      contents: [{ role: "user", parts }],
      generationConfig: {
        responseModalities: ["TEXT", "IMAGE"],
        imageConfig: { aspectRatio: "1:1" },
      },
    }),
  });

  if (!resp.ok) {
    const text = await resp.text();
    throw new Error(`Gemini API error (HTTP ${resp.status}): ${text.slice(0, 300)}`);
  }

  const json = await resp.json();
  for (const candidate of json.candidates || []) {
    for (const part of candidate?.content?.parts || []) {
      const inline = part.inlineData || part.inline_data;
      if (inline?.data) {
        const mime = inline.mimeType || inline.mime_type || "image/png";
        if (mime.includes("image")) {
          return { rawBlob: base64ToBlob(inline.data, mime), model: usedModel };
        }
      }
    }
  }
  throw new Error("Gemini API did not return an image in its response.");
}

async function generateWithOpenAI({ apiKey, prompt, references, model }) {
  const usedModel = model || PROVIDER_DEFAULTS.openai.defaultModel;
  const form = new FormData();
  form.append("model", usedModel);
  form.append("prompt", prompt);
  form.append("size", "1024x1024");
  form.append("quality", "medium");
  form.append("output_format", "png");

  for (const ref of references) {
    form.append("image[]", ref.blob, ref.name || "ref.png");
  }

  const resp = await fetch("https://api.openai.com/v1/images/edits", {
    method: "POST",
    headers: {
      Authorization: `Bearer ${apiKey.trim()}`,
    },
    body: form,
  });

  if (!resp.ok) {
    const text = await resp.text();
    throw new Error(`OpenAI API error (HTTP ${resp.status}): ${text.slice(0, 300)}`);
  }

  const json = await resp.json();
  const b64 = json?.data?.[0]?.b64_json;
  if (!b64) {
    throw new Error("OpenAI API did not return base64 image data.");
  }
  return { rawBlob: base64ToBlob(b64, "image/png"), model: usedModel };
}

/**
 * Full client-side generation pipeline:
 * 1. Load bundled style sprites
 * 2. Build prompt from name/description/subject/details/mode
 * 3. Call Gemini or OpenAI directly from the browser
 * 4. Remove background & scale to crisp transparent square PNG
 */
export async function generateAvatarOnline({
  provider = "gemini",
  apiKey,
  model = "",
  name = "",
  description = "",
  subject = "",
  details = "",
  mode = "icon",
  extraReferences = [],
  size = SIDE,
} = {}) {
  if (!apiKey || !apiKey.trim()) {
    throw new Error(`Please provide your ${PROVIDER_DEFAULTS[provider]?.label || provider} API key.`);
  }
  if (!name.trim() && !description.trim() && !subject.trim()) {
    throw new Error("Please enter a bot name, description, or custom subject.");
  }

  const styleRefs = await loadStyleReferences();
  const allRefs = [...styleRefs, ...extraReferences];
  const resolvedSubject = buildSubject({ name, description, subject, details, mode });
  const prompt = buildPrompt(resolvedSubject, styleRefs.length, extraReferences.length > 0);

  let raw;
  if (provider === "gemini") {
    raw = await generateWithGemini({ apiKey, prompt, references: allRefs, model });
  } else if (provider === "openai") {
    raw = await generateWithOpenAI({ apiKey, prompt, references: allRefs, model });
  } else {
    throw new Error(`Unsupported browser provider '${provider}'. Use 'gemini' or 'openai'.`);
  }

  const sprite = await postprocessSprite(raw.rawBlob, { size });
  return {
    ...sprite,
    provider,
    model: raw.model,
    mode,
    prompt,
  };
}
