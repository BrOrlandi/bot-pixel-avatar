import { generateAvatarOnline, PROVIDER_DEFAULTS } from "./providers.js";
import { registerWebMCP } from "./webmcp.js";

const STORAGE_PREFIX = "bot_pixel_avatar_key_";

const form = document.getElementById("generator-form");
const providerEl = document.getElementById("provider");
const modelEl = document.getElementById("model");
const apiKeyEl = document.getElementById("api-key");
const toggleKeyBtn = document.getElementById("toggle-key");
const rememberKeyEl = document.getElementById("remember-key");
const keyHelpLink = document.getElementById("key-help-link");
const modeButtons = document.querySelectorAll(".seg-option");
const nameEl = document.getElementById("bot-name");
const detailsEl = document.getElementById("bot-details");
const descEl = document.getElementById("bot-description");
const refFilesEl = document.getElementById("ref-files");
const generateBtn = document.getElementById("generate-btn");

const previewStage = document.getElementById("preview-stage");
const previewPlaceholder = document.getElementById("preview-placeholder");
const previewImg = document.getElementById("preview-img");
const toggleBgBtn = document.getElementById("toggle-bg");
const statusBar = document.getElementById("status-bar");
const downloadBtn = document.getElementById("download-btn");
const copyPromptBtn = document.getElementById("copy-prompt-btn");
const webmcpBadge = document.getElementById("webmcp-badge");
const webmcpSchema = document.getElementById("webmcp-schema");

let currentMode = "robot";
let lastPrompt = "";

function setStatus(text, kind = "") {
  statusBar.textContent = text;
  statusBar.className = "status-bar" + (kind ? ` ${kind}` : "");
}

function setMode(mode) {
  currentMode = mode === "icon" ? "icon" : "robot";
  modeButtons.forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.mode === currentMode);
  });
}

function syncProviderUI() {
  const provider = providerEl.value;
  const info = PROVIDER_DEFAULTS[provider];
  modelEl.innerHTML = "";
  for (const m of info.models) {
    const opt = document.createElement("option");
    opt.value = m;
    opt.textContent = m;
    modelEl.appendChild(opt);
  }
  apiKeyEl.placeholder = info.keyPlaceholder;
  keyHelpLink.href = info.keyHelpUrl;

  const saved = localStorage.getItem(STORAGE_PREFIX + provider);
  if (saved) {
    apiKeyEl.value = saved;
    rememberKeyEl.checked = true;
  } else {
    apiKeyEl.value = "";
    rememberKeyEl.checked = false;
  }
}

function slugify(text) {
  return (text || "bot-avatar").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "bot-avatar";
}

function renderResult(result, { name = "", mode = currentMode } = {}) {
  previewPlaceholder.style.display = "none";
  previewImg.src = result.dataUrl;
  previewImg.style.display = "block";
  downloadBtn.href = result.dataUrl;
  downloadBtn.download = `${slugify(name)}-${mode}.png`;
  downloadBtn.style.display = "inline-flex";
  lastPrompt = result.prompt || "";
  copyPromptBtn.style.display = lastPrompt ? "inline-flex" : "none";
  setStatus(
    `Generated ${result.width}×${result.height} transparent PNG via ${result.provider}/${result.model} (${mode}).`,
    "ok"
  );
}

providerEl.addEventListener("change", syncProviderUI);

toggleKeyBtn.addEventListener("click", () => {
  const hidden = apiKeyEl.type === "password";
  apiKeyEl.type = hidden ? "text" : "password";
  toggleKeyBtn.textContent = hidden ? "Hide" : "Show";
});

rememberKeyEl.addEventListener("change", () => {
  const key = STORAGE_PREFIX + providerEl.value;
  if (rememberKeyEl.checked && apiKeyEl.value.trim()) {
    localStorage.setItem(key, apiKeyEl.value.trim());
  } else {
    localStorage.removeItem(key);
  }
});

modeButtons.forEach((btn) => {
  btn.addEventListener("click", () => setMode(btn.dataset.mode));
});

toggleBgBtn.addEventListener("click", () => {
  previewStage.classList.toggle("light-bg");
});

copyPromptBtn.addEventListener("click", async () => {
  if (!lastPrompt) return;
  await navigator.clipboard.writeText(lastPrompt);
  const old = copyPromptBtn.textContent;
  copyPromptBtn.textContent = "Copied!";
  setTimeout(() => (copyPromptBtn.textContent = old), 1500);
});

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const provider = providerEl.value;
  const apiKey = apiKeyEl.value.trim();

  if (rememberKeyEl.checked && apiKey) {
    localStorage.setItem(STORAGE_PREFIX + provider, apiKey);
  } else {
    localStorage.removeItem(STORAGE_PREFIX + provider);
  }

  const extraReferences = Array.from(refFilesEl.files || []).map((file) => ({
    name: file.name,
    blob: file,
    mimeType: file.type || "image/png",
  }));

  generateBtn.disabled = true;
  generateBtn.textContent = "Generating sprite...";
  setStatus(`Calling ${PROVIDER_DEFAULTS[provider].label} (${modelEl.value}) directly from your browser...`);

  try {
    const result = await generateAvatarOnline({
      provider,
      apiKey,
      model: modelEl.value,
      name: nameEl.value,
      description: descEl.value,
      details: detailsEl.value,
      mode: currentMode,
      extraReferences,
    });
    renderResult(result, { name: nameEl.value || descEl.value, mode: currentMode });
  } catch (err) {
    setStatus(err instanceof Error ? err.message : String(err), "error");
  } finally {
    generateBtn.disabled = false;
    generateBtn.textContent = "Generate Pixel Avatar";
  }
});

syncProviderUI();

// Register WebMCP tools so AI browser agents can call generate_bot_avatar directly
registerWebMCP({
  getUiState: () => ({
    provider: providerEl.value,
    apiKey: apiKeyEl.value.trim(),
    model: modelEl.value,
    mode: currentMode,
    name: nameEl.value,
    description: descEl.value,
    details: detailsEl.value,
  }),
  onStart: (params) => {
    if (params.provider && PROVIDER_DEFAULTS[params.provider]) {
      providerEl.value = params.provider;
      syncProviderUI();
    }
    if (params.mode) setMode(params.mode);
    if (params.name) nameEl.value = params.name;
    if (params.description) descEl.value = params.description;
    if (params.details) detailsEl.value = params.details;
    generateBtn.disabled = true;
    generateBtn.textContent = "Generating via WebMCP...";
    setStatus(`WebMCP agent invoked generate_bot_avatar (${params.provider}, ${params.mode})...`);
  },
  onResult: (result, params) => {
    generateBtn.disabled = false;
    generateBtn.textContent = "Generate Pixel Avatar";
    renderResult(result, { name: params.name || params.subject, mode: params.mode });
  },
  onError: (msg) => {
    generateBtn.disabled = false;
    generateBtn.textContent = "Generate Pixel Avatar";
    setStatus(`WebMCP error: ${msg}`, "error");
  },
}).then((info) => {
  if (info.active) {
    webmcpBadge.textContent = `Active (${info.surface})`;
    webmcpBadge.classList.add("pill-green");
  } else {
    webmcpBadge.textContent = "Ready (WebMCP browser API not detected)";
  }
  webmcpSchema.textContent = JSON.stringify(window.botPixelAvatarWebMCP.tools, null, 2);
});
