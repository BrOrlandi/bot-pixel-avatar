# AGENTS.md — Using `bot-pixel-avatar`

This repository provides the `bot-pixel-avatar` CLI, which generates consistent, transparent `512×512` pixel art avatars for bots, AI agents, and projects.

## When a user asks you to generate a bot avatar

Follow this exact workflow:

### 1. Check how to run the CLI
- If `bot-pixel-avatar` is on `PATH`, run `bot-pixel-avatar ...`.
- Otherwise, from this repo directory, run `uv run bot-pixel-avatar ...` (or `python -m bot_pixel_avatar ...` with the repo's venv).

### 2. Check authentication first
Run:
```bash
bot-pixel-avatar auth status --json
```
Check if at least one provider (`chatgpt`, `gemini`, or `openai`) has `"configured": true`.
- If **none** is configured, ask the user how they want to authenticate:
  - **ChatGPT subscription (no API key):** tell them to run `bot-pixel-avatar auth login` in their terminal (opens browser OAuth).
  - **Gemini / Nano Banana:** set `GEMINI_API_KEY` (or run `bot-pixel-avatar auth set-key gemini`).
  - **OpenAI API:** set `OPENAI_API_KEY` (or run `bot-pixel-avatar auth set-key openai`).

### 3. Always ask the user for the mode before generating (unless already specified)
Before running `generate`, ask the user clearly:
1. **Mode (`icon` vs `robot`):**
   - **`robot`**: a cute little pixel-art robot character personifying the bot, holding props/tools related to its job.
   - **`icon`**: a single concrete pixel-art object (app-icon style), with no character, robot, or face.
2. **Name & role** (if not already clear from the project context): what is the bot called and what does it do?
3. **Optional extras:** any specific prop, color, detail (`--details`), or reference image/logo (`--ref`) they want included.

### 4. Generate the avatar
Run with `--json` so you get the exact output path cleanly:
```bash
bot-pixel-avatar generate \
  --name "<Bot Name>" \
  --description "<What the bot does>" \
  --mode <icon|robot> \
  --details "<optional extra direction>" \
  --output "<target/path/avatar.png>" \
  --json
```
Tips for best results:
- Write `--description`, `--subject`, and `--details` in **English** when possible (the image models follow English prompts more faithfully), even if you talk to the user in another language.
- Describe concrete visual objects/props, avoiding text, letters, or logos with writing.
- If the user wants to use a specific provider, pass `--provider chatgpt|gemini|openai`.
- If the ChatGPT provider rejects its chat model (`model_not_found`), pass another one with `--chat-model <model-id>`.

### 5. Show and iterate
- Present or point the user to the generated PNG file.
- If they want tweaks, re-run with updated `--details`, `--mode`, or `--subject` until they approve.

## Project conventions (for contributors)
- Keep `src/bot_pixel_avatar/pixel.py` pure (Pillow + stdlib only, no network calls).
- Run `uv run pytest` before committing changes.
