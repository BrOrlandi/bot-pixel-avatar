/**
 * WebMCP integration for bot-pixel-avatar online generator.
 *
 * Registers structured client-side tools via the W3C WebMCP standard
 * (`document.modelContext.registerTool`, with fallback to `navigator.modelContext.registerTool`
 * for earlier browser builds), allowing any WebMCP-capable AI agent or browser extension to
 * pass the user's API key and generate transparent pixel art avatars programmatically.
 */

import { generateAvatarOnline, PROVIDER_DEFAULTS } from "./providers.js";

export function getWebMCPContext() {
  if (typeof document !== "undefined" && document.modelContext?.registerTool) {
    return { ctx: document.modelContext, surface: "document.modelContext" };
  }
  if (typeof navigator !== "undefined" && navigator.modelContext?.registerTool) {
    return { ctx: navigator.modelContext, surface: "navigator.modelContext" };
  }
  return null;
}

export function buildWebMCPTools({ getUiState, onStart, onResult, onError } = {}) {
  const generateTool = {
    name: "generate_bot_avatar",
    title: "Generate Bot Pixel Avatar",
    description:
      "Generate a consistent, transparent 512x512 pixel art avatar PNG for a bot or AI agent. " +
      "Supports 'icon' (single object, app-icon style) or 'robot' (cute pixel-art robot character). " +
      "Runs 100% client-side using the user's Gemini (Nano Banana) or OpenAI API key.",
    inputSchema: {
      type: "object",
      properties: {
        provider: {
          type: "string",
          enum: ["gemini", "openai"],
          description: "Image generation provider ('gemini' for Nano Banana, or 'openai' for gpt-image-1).",
        },
        apiKey: {
          type: "string",
          description:
            "User's API key for the selected provider. Optional if already entered in the page UI.",
        },
        mode: {
          type: "string",
          enum: ["icon", "robot"],
          description:
            "Avatar style: 'icon' (single concrete object, no face/character) or 'robot' (cute robot character holding job props). Ask the user if unspecified.",
        },
        name: {
          type: "string",
          description: "Bot or agent name (e.g. 'Finance Bot').",
        },
        description: {
          type: "string",
          description: "Short English description of what the bot does.",
        },
        subject: {
          type: "string",
          description: "Optional explicit English subject to draw (overrides name/description).",
        },
        details: {
          type: "string",
          description: "Optional extra visual direction (e.g. 'holding a piggy bank').",
        },
        model: {
          type: "string",
          description: "Optional model override (defaults: gemini-2.5-flash-image or gpt-image-1).",
        },
        size: {
          type: "integer",
          description: "Square output size in pixels (default: 512).",
        },
      },
      required: ["provider", "mode"],
    },
    execute: async (args = {}) => {
      try {
        const ui = getUiState ? getUiState() : {};
        const params = {
          provider: args.provider || ui.provider || "gemini",
          apiKey: args.apiKey || ui.apiKey || "",
          mode: args.mode || ui.mode || "icon",
          name: args.name ?? ui.name ?? "",
          description: args.description ?? ui.description ?? "",
          subject: args.subject ?? ui.subject ?? "",
          details: args.details ?? ui.details ?? "",
          model: args.model || ui.model || "",
          size: Number(args.size) || 512,
        };

        onStart?.(params);
        const result = await generateAvatarOnline(params);
        onResult?.(result, params);

        return {
          content: [
            {
              type: "image",
              data: result.base64,
              mimeType: "image/png",
            },
            {
              type: "text",
              text: JSON.stringify({
                success: true,
                provider: result.provider,
                model: result.model,
                mode: result.mode,
                width: result.width,
                height: result.height,
                dataUrl: result.dataUrl,
              }),
            },
          ],
        };
      } catch (err) {
        const message = err instanceof Error ? err.message : String(err);
        onError?.(message);
        return {
          isError: true,
          content: [{ type: "text", text: JSON.stringify({ success: false, error: message }) }],
        };
      }
    },
  };

  const configTool = {
    name: "get_avatar_generator_info",
    title: "Get Bot Pixel Avatar Generator Info",
    description:
      "Return supported providers, default models, avatar modes (icon/robot), and whether an API key is already set in the page.",
    inputSchema: {
      type: "object",
      properties: {},
    },
    execute: async () => {
      const ui = getUiState ? getUiState() : {};
      return {
        content: [
          {
            type: "text",
            text: JSON.stringify({
              providers: PROVIDER_DEFAULTS,
              modes: ["icon", "robot"],
              currentProvider: ui.provider || "gemini",
              hasApiKeyInPage: Boolean(ui.apiKey),
            }),
          },
        ],
      };
    },
  };

  return [generateTool, configTool];
}

export async function registerWebMCP(callbacks = {}) {
  const tools = buildWebMCPTools(callbacks);
  const found = getWebMCPContext();

  // Always expose descriptors on window for debugging & custom browser-agent bridges
  window.botPixelAvatarWebMCP = {
    active: Boolean(found),
    surface: found?.surface || null,
    tools: tools.map(({ name, title, description, inputSchema }) => ({
      name,
      title,
      description,
      inputSchema,
    })),
    executeTool: async (name, args) => {
      const t = tools.find((item) => item.name === name);
      if (!t) throw new Error(`Unknown WebMCP tool: ${name}`);
      return t.execute(args);
    },
  };

  if (!found) {
    return { active: false, surface: null, registered: [] };
  }

  const registered = [];
  for (const tool of tools) {
    try {
      await found.ctx.registerTool(tool);
      registered.push(tool.name);
    } catch (err) {
      console.warn(`[WebMCP] Failed to register ${tool.name}:`, err);
    }
  }
  window.botPixelAvatarWebMCP.registered = registered;
  return { active: registered.length > 0, surface: found.surface, registered };
}
