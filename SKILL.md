---
name: bot-pixel-avatar
description: Generate consistent, transparent pixel art avatars for bots, AI agents, or apps using the bot-pixel-avatar CLI. Use whenever the user asks to create, draw, or update a bot/agent avatar in pixel art style (icon or robot mode).
---

# bot-pixel-avatar

Generate transparent `512×512` pixel art avatars in a consistent game-sprite style using the `bot-pixel-avatar` CLI (supports ChatGPT OAuth subscription, Gemini Nano Banana, and OpenAI API).

## Workflow

1. **Verify CLI & authentication:**
   Run `bot-pixel-avatar auth status --json` (or `uv run bot-pixel-avatar auth status --json` inside the repo).
   - If no provider is configured, guide the user to run `bot-pixel-avatar auth login` (for their ChatGPT subscription) or configure `GEMINI_API_KEY` / `OPENAI_API_KEY`.

2. **Ask the user before generating (if not already answered):**
   - Do they want a **`robot`** avatar (a cute little pixel-art robot character holding props for the bot's job) or an **`icon`** avatar (a single pixel-art object, app-icon style, no character/face)?
   - What is the bot's name and role (if not obvious from the current repo)?
   - Any extra visual details (`--details`) or reference images (`--ref`)?

3. **Generate the avatar:**
   ```bash
   bot-pixel-avatar generate \
     --name "<Bot Name>" \
     --description "<Short English description of what the bot does>" \
     --mode <icon|robot> \
     --output "<output-path.png>" \
     --json
   ```
   Optional flags:
   - `--subject "<explicit English subject>"` — overrides the auto-generated role subject.
   - `--details "<extra visual direction>"` — appends extra instructions (e.g., `"wearing glasses, holding a piggy bank"`).
   - `--ref <path>` — attach one or more reference images (mascot, logo, photo) to redraw in pixel art.
   - `--provider auto|chatgpt|gemini|openai` — force a specific backend.
   - `--model <model-id>` — override the default model.
   - `--size <px>` — square output size (default `512`).
   - `--dry-run` — inspect the resolved prompt without calling an API.

4. **Review with the user:**
   Show or link the generated PNG and offer to iterate on `--mode`, `--details`, or `--subject` if they want adjustments.

## Optional GIF export

Use `generate --gif` for a floating loop. For a preview-first workflow, generate
the PNG, show it, then run `bot-pixel-avatar animate avatar.png -o avatar.gif --json`
locally after approval. For blinking on a plain visor, measure two eye rectangles
as described in the README and pass `--eyes x,y,w,h:x,y,w,h`.
