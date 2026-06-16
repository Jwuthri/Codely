# Claude Code — Complete Capability Inventory & Blueprint for a Model‑Agnostic Clone (Codely)

> **Purpose.** An exhaustive, source‑backed map of everything Claude Code does — every surface, command, config knob, hook, extension format, automation path, auth/pricing rule — plus the competitive landscape and the exact mechanics for running a Claude‑Code‑style agent against *any* model (BYOK, open‑source, or a paid subscription). Written to inform building **Codely**: a better, model‑agnostic clone that removes the annoying parts and the Anthropic‑only lock‑in.
>
> **Method & confidence.** Compiled from two adversarially‑verified deep‑research passes (≈170 sub‑agents, 3‑vote fact‑checking on the load‑bearing/surprising claims) plus a dedicated competitor sweep. Facts about Claude Code are sourced primarily to official docs at `code.claude.com` / `platform.claude.com`. **Everything is current as of June 2026.** Claude Code ships ~daily (versions cited span v2.1.x); treat exact version gates and numbers as time‑sensitive. Claims that failed verification are **corrected inline and flagged in §12**.

---

## 1. What Claude Code is — the five surfaces

Claude Code is a single agentic engine exposed across five surfaces that all share one config (`~/.claude/settings.json`), one memory model (`CLAUDE.md`), and one session history:

| Surface | What it is | Notes |
|---|---|---|
| **Terminal CLI** | The reference experience; full feature set | `claude` binary; npm `@anthropic-ai/claude-code` |
| **VS Code extension** (+ forks: Cursor, Devin, Kiro) | Native graphical panel, inline diffs, editable plan doc | publisher `anthropic.claude-code`; needs VS Code ≥1.98.0; bundles its own CLI but does **not** add `claude` to PATH; also on Open VSX |
| **JetBrains plugin** | Runs the CLI in the integrated terminal, IDE diff viewer | "Claude Code [Beta]"; requires CLI installed separately |
| **Claude Code on the web** | `claude.ai/code`; runs in Anthropic‑managed cloud sandboxes via GitHub | research preview (Pro/Max/Team + premium Enterprise seats) |
| **Desktop app** | `/desktop`; macOS/Windows + subscription | "Continue in" menu pushes a local session to the web |
| **Mobile** | `/mobile`; Claude app monitors/steers cloud sessions | QR pairing; also Slack |

A built‑in `ide` MCP server (`mcp__ide__getDiagnostics`, `mcp__ide__executeCode`) powers IDE diffs/diagnostics/selection.

---

## 2. Core interactive features & UX

**The agentic loop.** Read → plan → edit → run → observe, with a **side‑by‑side diff + permission prompt** (accept / reject / "tell Claude otherwise") before each file edit. In VS Code you can hand‑edit the proposed diff before accepting and Claude is told it changed.

**Permission‑mode cycling — `Shift+Tab`** (action `chat:cycleMode`) cycles `default → acceptEdits (⏵⏵) → plan (⏸)`, plus optionally `auto` / `bypassPermissions`. Six modes total: `default`, `acceptEdits`, `plan`, `auto`, `dontAsk`, `bypassPermissions`.

**Plan mode** = read‑only research; Claude proposes a plan and edits nothing until approved. Enter via `Shift+Tab`, `/plan <desc>`, `claude --permission-mode plan`, or VS Code `initialPermissionMode`.

**Checkpoints & rewind.** Every user prompt creates a checkpoint (persist across sessions, auto‑cleaned after 30 days). Open with `/rewind` (aliases `/checkpoint`, `/undo`) or **double‑`Esc`** on an empty input. Menu: restore code+conversation / conversation‑only / code‑only / summarize‑from / summarize‑up‑to. **Caveat:** only tracks edits made by Claude's file tools — `bash`‑driven changes (`rm`/`mv`), external edits, and concurrent sessions are **not** tracked. It is local undo, not Git.

**Context management.** Default window 200K tokens; **Fable 5, Opus 4.6+, Sonnet 4.6 support 1M** (`opus[1m]`/`sonnet[1m]` or `[1m]` suffix). Auto‑compaction fires near the limit; `/compact [instructions]` does it manually with focus; `/context [all]` renders a colored usage grid with warnings. Survives compaction: system prompt, `CLAUDE.md`, auto‑memory, MCP tools; **only invoked skills are re‑injected** (large skill bodies truncated). ⚠️ See §10 for the early‑compaction bug on 1M windows.

**Input methods.**
- **`@`‑mentions**: `@src/auth.js` inlines file contents; a directory gives a listing; `@server:resource` pulls MCP resources; `@`‑mentioning a file also pulls its dir's `CLAUDE.md`. VS Code: `Option/Alt+K` inserts a line‑scoped mention `@app.ts#5-10`; `@browser` / `@terminal:name` reference Chrome/terminal output.
- **Images** three ways: drag‑drop, **`Ctrl+V`** (not `Cmd+V`; iTerm2 uses `Cmd+V`) inserting an `[Image #N]` chip, or a path.
- **Shell mode**: prefix a line with `!` to run a command and add output to context (`Ctrl+B` to background it).
- **`/btw <question>`**: ephemeral, tool‑less side question with full context visibility — never enters history.

**Background work.** `Ctrl+B` backgrounds a running Bash tool (unique ID, output to a file Claude reads; killed if output >5GB; disable with `CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1`). `/tasks` (alias `/bashes`) manages all background work. `Ctrl+T` toggles the TodoWrite task list (≤5 shown, persists across compaction; share via `CLAUDE_CODE_TASK_LIST_ID`). `Ctrl+X Ctrl+K` (twice) kills all background subagents.

**Extended thinking & effort.** Effort levels via `/effort`: `low`, `medium`, `high` (default on Fable 5 / Opus 4.8 / 4.6 / Sonnet 4.6), `xhigh` (default on Opus 4.7), `max` (session‑only), `ultracode` (xhigh + dynamic‑workflow orchestration). Also `--effort`, `CLAUDE_CODE_EFFORT_LEVEL`, `effortLevel` setting, or skill/subagent frontmatter. Toggle thinking with `Option+T` / `Alt+T`; `MAX_THINKING_TOKENS=0` disables. ⚠️ **Thinking‑keyword change (verified):** only **`ultrathink`** is still a recognized keyword (one‑off deeper reasoning, API effort unchanged). `think` / `think hard` / `think harder` now pass through as **ordinary prompt text** — the old four‑level ladder is gone.

**Vim mode** enabled via `/config → Editor mode` (the `/vim` command was **removed in v2.1.92**). Full NORMAL/INSERT/VISUAL with text objects; block‑wise visual (`Ctrl+V`) not supported.

---

## 3. Commands & flags

### 3.1 Slash commands (~90 in the current build; type `/` to filter)

**Session & context:** `/add-dir`, `/advisor [model|off]`, `/agents`, `/background` (alias `/bg`), `/branch`, `/btw`, `/cd`, `/clear` (aliases `/reset`, `/new`), `/compact`, `/config` (alias `/settings`), `/context [all]`, `/copy [N]`, `/diff`, `/effort [level|auto]`, `/export`, `/help`, `/init` (`CLAUDE_CODE_NEW_INIT=1` for interactive), `/memory`, `/model`, `/permissions` (alias `/allowed-tools`), `/plan`, `/rename`, `/resume` (alias `/continue`), `/rewind` (aliases `/checkpoint`, `/undo`), `/status`.

**Review & workflows:** `/code-review [low|medium|high|xhigh|max|ultra] [--fix] [--comment]` (bundled Skill; `ultra` = cloud review), `/simplify` (cleanup‑only review, v2.1.154+), `/review [PR]`, `/security-review`, `/batch` (fan a change across 5–30 worktree subagents), `/deep-research`, `/workflows`, `/fork` (v2.1.161+ background subagent), `/goal`, `/loop` (alias `/proactive`), `/tasks` (alias `/bashes`), `/run`, `/verify`, `/debug`.

**Ops & surfaces:** `/doctor` (press `f` to auto‑fix), `/feedback` (aliases `/bug`, `/share`), `/usage` (aliases `/cost`, `/stats`), `/usage-credits` (formerly `/extra-usage`), `/upgrade`, `/mcp`, `/hooks`, `/plugin`, `/reload-plugins [--force]`, `/reload-skills`, `/skills`, `/keybindings`, `/statusline`, `/theme`, `/tui [default|fullscreen]`, `/sandbox`, `/voice`. Surface‑switching: `/desktop` (`/app`), `/mobile` (`/ios`, `/android`), `/teleport` (`/tp`), `/remote-control` (`/rc`), `/schedule` (alias `/routines`), `/autofix-pr`. Auth/setup: `/login`, `/logout`, `/ide`, `/chrome`, `/terminal-setup`, `/install-github-app`, `/install-slack-app`, `/setup-bedrock`, `/setup-vertex`, `/privacy-settings`, `/fewer-permission-prompts`. MCP‑server prompts surface as `/mcp__<server>__<prompt>`.

**Removed/renamed (don't cite as live):** `/vim` removed v2.1.92 (→ `/config → Editor mode`); `/pr-comments` removed (~v2.1.91 — ask Claude directly); `/output-style` removed (→ `/config`); `/ultrareview` → alias of `/code-review ultra`; `/extra-usage` → `/usage-credits`.

### 3.2 CLI flags

`claude -p/--print` (headless), `--output-format text|json|stream-json`, `--input-format text|stream-json`, `--include-partial-messages`, `--replay-user-messages`, `--model`, `--fallback-model`, `--effort`, `--resume <id>`, `--continue`, `--permission-mode <mode>`, `--dangerously-skip-permissions` (≡ `--permission-mode bypassPermissions`), `--allowedTools` / `--disallowedTools` (permission‑rule syntax e.g. `Bash(git diff *)`), `--mcp-config`, `--append-system-prompt` / `--system-prompt`, `--agents` (session JSON), `--add-dir`, `--agent <name>`, `--bare` (skip auto‑discovery of hooks/skills/plugins/MCP/CLAUDE.md — for deterministic CI), `--remote` (cloud session), `--teleport [id]`. Non‑interactive admin: `claude mcp …`, `claude plugin …`, `claude setup-token`, `claude --version`.

### 3.3 Keybindings (customizable, v2.1.18+)

`/keybindings` opens `~/.claude/keybindings.json`: a `bindings` array of context‑scoped blocks mapping keystrokes → `namespace:action` (e.g. `"ctrl+e": "chat:externalEditor"`). Hot‑reloaded. Contexts: Global, Chat, Autocomplete, Settings, Confirmation, Tabs, Help, Transcript, HistorySearch, Task, ThemePicker, Attachments, Footer, MessageSelector, DiffDialog, ModelPicker, Select, Plugin, Scroll, Doctor. Chords are space‑separated (`ctrl+k ctrl+s`); `null` unbinds. **Reserved (cannot rebind):** `Ctrl+C`, `Ctrl+D`, `Ctrl+M` (=Enter), Caps Lock. `$schema: https://www.schemastore.org/claude-code-keybindings.json` for editor autocomplete. `/doctor` validates.

**Default shortcuts worth cloning:** `Esc` interrupt, double‑`Esc` rewind, `Ctrl+O` transcript/thinking expand, `Ctrl+R` reverse history search, `Option/Alt+P` model picker, `Option/Alt+T` thinking toggle, `Option/Alt+O` fast mode; readline editing (`Ctrl+A/E/K/U/W/Y`, `Alt+B/F`, `Ctrl+G`/`Ctrl+X Ctrl+E` external editor); multiline via `\`+Enter`, `Ctrl+J`, or `Shift+Enter` (native in modern terminals; `/terminal-setup` for VS Code/Cursor/Alacritty/Zed).

---

## 4. Configuration & fine‑tuning

### 4.1 Settings hierarchy (strict precedence, highest → lowest)

1. **Managed / enterprise** (cannot be overridden)
2. **Command‑line arguments**
3. **Local** — `.claude/settings.local.json` (gitignored)
4. **Project** — `.claude/settings.json` (in git)
5. **User** — `~/.claude/settings.json`

⚠️ **Permission rules MERGE across scopes** (unlike other settings), and a **`deny` at any scope cannot be re‑allowed**. `fallbackModel`/`availableModels` have special merge behavior.

### 4.2 Memory — `CLAUDE.md`

Loaded into context each session. Project‑root `CLAUDE.md` is the durable place for rules; nested/path‑scoped `CLAUDE.md` get summarized away under compaction and reload when a matching file is next read. `@path/to/file` imports pull other files in. `/init` generates one; `/memory` edits it; auto‑memory captures facts over time.

### 4.3 Permissions

`permissions` object with four list fields — **`allow`**, **`deny`**, **`ask`**, **`additionalDirectories`** — plus `defaultMode`, `disableBypassPermissionsMode`, `disableAutoMode`. Scoped patterns: `Bash(npm run test *)`, `Read(./.env)`, `Agent(Explore)`. Six permission modes (see §2). For CI: `--permission-mode dontAsk` denies anything not in `allow`/read‑only set; `acceptEdits` auto‑approves writes; `bypassPermissions` removes all prompts (protected paths like `.git`/`.claude`/shell rc still prompt).

### 4.4 Hooks

Configured under a `hooks` key mapping **event → array of matcher groups**; each group has a `matcher` and a `hooks` array whose entries are typed: **`command`** | `http` | `mcp_tool` | `prompt` | `agent`.

**Event set is large (~30).** Core: `PreToolUse`, `PostToolUse`, `UserPromptSubmit`, `Stop`, `SubagentStop`, `SessionStart`, `SessionEnd`, `Notification`, `PreCompact`. Plus: `PostToolUseFailure`, `PermissionRequest`, `PermissionDenied`, `SubagentStart`, `PostCompact`, `PostToolBatch`, `Setup`, `StopFailure`, `TaskCreated/Completed`, `FileChanged`, `WorktreeCreate/Remove`, `Elicitation`, and more.

⚠️ **Exit codes are non‑Unix:** `0` = success (stdout parsed for JSON directives); **`2` = blocking error** (action blocked/denied, stderr fed back to Claude); **any other code incl. `1` = non‑blocking** (execution continues). Use **exit 2 to enforce policy** — exit 1 does *not* block. (`WorktreeCreate` aborts on any non‑zero.) Hooks can also emit JSON for richer control.

### 4.5 Status line

`statusLine` field: `type: "command"` + a `command` (script/inline) that receives JSON session data on stdin and prints the line. Options: `padding` (default 0), `refreshInterval` (≥1s, in addition to event‑driven), `hideVimModeIndicator`.

### 4.6 Output styles

Four built‑ins: **Default**, **Proactive** (acts immediately on reasonable assumptions), **Explanatory** (adds "Insights"), **Learning** (adds `TODO(human)` markers). Set via `/config` (the standalone `/output-style` command was removed; selection saved to `.claude/settings.local.json`; fixed at session start for prompt caching). Custom styles = Markdown + YAML frontmatter (`name`, `description`, `keep-coding-instructions`, `force-for-plugin`) in `~/.claude/output-styles`, `.claude/output-styles`, or managed dir.

### 4.7 Model config & env vars

`/model <alias|name>` (run alone for a picker; Enter saves default, `s` = session‑only). Aliases: `default` (tier‑recommended), `opus`, `sonnet`, `haiku`, `fable`, `best`, `opusplan` (Opus in plan mode → Sonnet for execution), and `[1m]` variants. Env: `ANTHROPIC_MODEL`, `ANTHROPIC_DEFAULT_{OPUS,SONNET,HAIKU,FABLE}_MODEL`, `CLAUDE_CODE_SUBAGENT_MODEL`, `fallbackModel`/`--fallback-model` (chain ≤3). `ANTHROPIC_SMALL_FAST_MODEL` **deprecated** → `ANTHROPIC_DEFAULT_HAIKU_MODEL`. Enterprises restrict via `availableModels` + `enforceAvailableModels`.

---

## 5. Extensibility

### 5.1 MCP (Model Context Protocol)

**Transports:** remote **HTTP** (recommended; `streamable-http` alias) · **SSE** (deprecated) · local **stdio** · **WebSocket** (`ws`, via `add-json`/`.mcp.json` only). Add: `claude mcp add --transport http <name> <url> [--header "Authorization: Bearer …"]`; `--transport stdio … -- <command> [args]`; `claude mcp add-json`. Manage: `claude mcp list|get|remove`, in‑session `/mcp`.

**Scopes (`--scope`):** `local` (default, private, this project) · `project` (`.mcp.json`, shared via git, shows "⏸ Pending approval" until accepted) · `user` (all projects). Precedence: local > project > user > plugin‑provided > claude.ai connectors.

**OAuth 2.0** for remote servers (triggered on 401/403; complete via `/mcp`). Pre‑config flags `--client-id`, `--client-secret`, `--callback-port`; secret stored in OS keychain. **Resources** (`@server:resource`), **prompts** (`/mcp__server__prompt`), and **tools** are all exposed.

### 5.2 Skills (Agent Skills — open standard)

**Slash commands and skills are now merged** (changelog v2.1.3): `.claude/commands/deploy.md` and `.claude/skills/deploy/SKILL.md` both create `/deploy`. Skills follow the **open Agent Skills standard** (`agentskills.io`), so they're **portable across tools** — important for Codely.

**Scopes (override order):** Enterprise > Personal (`~/.claude/skills/<name>/SKILL.md`) > Project (`.claude/skills/<name>/SKILL.md`) > Plugin (`<plugin>/skills/<name>/SKILL.md`, namespaced `plugin:skill`).

**`SKILL.md` frontmatter:** `name`, `description`, `when_to_use`, `argument-hint`, `arguments`, `disable-model-invocation` (true = user‑only), `user-invocable` (false = Claude‑only), `allowed-tools`, `disallowed-tools`, `model`, `effort`, `context` (`fork` → run as subagent), `agent`, `hooks`, `paths`, `shell`. **Substitutions:** `$ARGUMENTS`, `$ARGUMENTS[N]`/`$N`, `$name`, `${CLAUDE_SESSION_ID}`, `${CLAUDE_EFFORT}`, `${CLAUDE_SKILL_DIR}`. **Dynamic shell injection** via `` !`<cmd>` `` inline or a ```` ```! ```` fenced block (runs before Claude sees content; disable with `disableSkillShellExecution`). Progressive disclosure: only the description loads until invoked.

### 5.3 Subagents (`.claude/agents/*.md`)

Markdown + YAML frontmatter; the body **replaces** the system prompt for that agent. Scope/precedence: Managed > `--agents` flag > project `.claude/agents/` > user `~/.claude/agents/` > plugin `agents/`. Managed via `/agents`.

**Frontmatter:** required `name`, `description` (drives auto‑delegation; "use proactively" encourages it). Optional `tools` (allowlist; `Agent(worker,researcher)` to restrict spawnable subagents), `disallowedTools`, **`model`** (default **`inherit`**), `permissionMode`, `maxTurns`, `skills` (preload), `mcpServers`, `hooks`, `memory` (per‑agent persistent), `background`, `effort`, **`isolation: worktree`**, `color`, `initialPrompt`. ⚠️ **Security:** plugin‑provided subagents **ignore `hooks`, `mcpServers`, `permissionMode`** (move the file to `.claude/agents/` to honor them).

**Invocation:** automatic (by description), explicit (`@agent-<name>` or "use the X subagent"), or session‑wide (`claude --agent <name>` / `agent` setting). Built‑ins: **Explore** (Haiku, read‑only), **Plan** (read‑only, plan mode), **general‑purpose** (all tools). Subagents can spawn nested subagents (background depth ≤5, v2.1.172+). The `Task` tool was renamed **`Agent`** in v2.1.63 (`Task()` still aliases).

### 5.4 Plugins & marketplaces

A plugin = a directory whose only required file is `.claude-plugin/plugin.json`; **all component dirs live at the plugin root** (not inside `.claude-plugin/`): `skills/`, `commands/`, `agents/`, `hooks/hooks.json`, `.mcp.json`, `.lsp.json` (LSP servers), `monitors/monitors.json`, `bin/` (added to Bash PATH while enabled), `settings.json` (defaults). Use `${CLAUDE_PLUGIN_ROOT}` / `${CLAUDE_PLUGIN_DATA}` to reference files/state.

**`plugin.json`:** only `name` required (kebab‑case; the skill namespace). Optional `description`, `version` (omit on git‑hosted → commit SHA is the version), `author`, `homepage`, `repository`, `license`, `keywords`, `defaultEnabled`.

**`/plugin`** opens a tabbed manager (Discover / Installed / Marketplaces / Errors). Direct: `/plugin install name@marketplace`, `enable|disable|uninstall`, `list`, `marketplace add <source>|update|remove|list`, `validate`. `/reload-plugins [--force]` applies without restart. Scriptable `claude plugin …`. Install scopes: User / Project / Local / Managed.

**Marketplaces:** `.claude-plugin/marketplace.json` (`name`, `owner`, `plugins[]`). Source types: relative path, `{source:github, repo}`, `{source:url}`, `{source:git-subdir}` (monorepo sparse clone), `{source:npm, package}`. `claude-plugins-official` auto‑registers; `claude-community` is opt‑in. Enterprise lockdown via `extraKnownMarketplaces`, `enabledPlugins`, `strictKnownMarketplaces`, `blockedMarketplaces`, seed dirs (`CLAUDE_CODE_PLUGIN_SEED_DIR`).

### 5.5 Connectors

**A connector *is* an MCP server** — an Anthropic‑reviewed remote MCP server in the **Directory** (`claude.ai/directory`; **400+** verified integrations as of June 2026 — the official directory publishes no fixed count). They authenticate via **OAuth**, run from Anthropic's cloud (must be publicly reachable), and work across Claude.ai/Desktop/Mobile/Code/Cowork. **In Claude Code you add any Directory server with `claude mcp add`.** Named connectors: GitHub, GitLab, Atlassian/Jira, Linear, Asana, Notion, Monday, ClickUp, Figma, Canva, Slack, Microsoft 365, Gmail, Google Calendar/Drive, Stripe, PayPal, Sentry, Vercel, Firebase, Supabase, Cloudflare, Snowflake, Databricks, BigQuery, Salesforce, HubSpot, Box, and consumer apps (Uber, Spotify, etc.).

---

## 6. Automation & jobs

**GitHub Actions** — `anthropics/claude-code-action@v1`: set up via `/install-github-app`; v1 auto‑detects interactive (`@claude` mentions) vs automation (`prompt` input) mode. Inputs: `prompt`, `claude_args` (any CLI flag), `anthropic_api_key`, `github_token`, `trigger_phrase` (default `@claude`), `use_bedrock`, `use_vertex`, `plugins`. Auth via `ANTHROPIC_API_KEY` / `CLAUDE_CODE_OAUTH_TOKEN` secrets or GitHub‑OIDC workload‑identity federation (no stored key). Lower‑level building block: `anthropics/claude-code-base-action` (no trust boundary — validate inputs yourself).

**Headless** — `claude -p` reads stdin, writes stdout. `--output-format json` wraps `result + session_id + total_cost_usd`; `stream-json` emits NDJSON events (`system/init`, `system/api_retry`, `system/plugin_install`). `--json-schema` returns conforming `structured_output`. `--bare` for deterministic CI (will become the `-p` default). Stdin capped 10MB.

**Agent SDK** (renamed from "Claude Code SDK") — TS `@anthropic-ai/claude-agent-sdk` (bundles a native binary) / Python `claude-agent-sdk` (3.10+). Entry: `query(prompt, options)` → async iterable; options for `allowed_tools`, `permission_mode`, `hooks`, `agents`, `mcp_servers`, `resume`. Auth via `ANTHROPIC_API_KEY` or `CLAUDE_CODE_USE_{BEDROCK,VERTEX,FOUNDRY}=1`. ⚠️ **claude.ai subscription login is NOT permitted for third‑party SDK products** (see §8).

**Routines (scheduled cron cloud agents)** — research preview, shipped Apr 14 2026. A saved config (prompt + repos + connectors + env) that runs on Anthropic's cloud (laptop closed). Created at `claude.ai/code/routines`, Desktop, or `/schedule`. Three combinable triggers: **Scheduled** (presets or cron; **min interval 1 hour**), **API** (`POST .../routines/{id}/fire` with `Authorization: Bearer sk-ant-oat…` + header `anthropic-beta: experimental-cc-routine-2026-04-01`; returns session id/url), **GitHub** (PR/Release events with filters). Runs with no permission prompts; pushes only to `claude/`‑prefixed branches by default. **Daily caps:** Pro **5**, Max **15**, Team/Enterprise **25** runs/day (one‑off runs exempt). Requires subscription login; hidden under API‑key/Bedrock/Vertex auth.

**`/loop` + session cron** — `/loop 5m <prompt>` (fixed interval) or `/loop <prompt>` (self‑paced, 1 min–1 hr, can self‑terminate). Bare `/loop` runs a maintenance prompt (or `.claude/loop.md`). Under the hood: `CronCreate`/`CronList`/`CronDelete` (≤50 tasks/session). **Session‑scoped**, recurring tasks **expire after 7 days**, restored on `--resume`. Disable with `CLAUDE_CODE_DISABLE_CRON=1`. Requires v2.1.72+.

**Claude Code on the web** — fresh isolated VM per session (~4 vCPU / 16GB / 30GB). `claude --remote "<task>"` (parallel async cloud sessions; push branch first); `claude --teleport [id]` / `/teleport` pulls one local. Monitor via `/tasks` or mobile. Network levels None/Trusted/Full/Custom; setup scripts run as root on Ubuntu 24.04. `/autofix-pr` watches a PR and fixes CI/review failures. GitHub required (GHES for Team/Enterprise; GitLab/Bitbucket read‑only bundle only).

**Sandboxing** — OS‑enforced sandboxed Bash (off by default; `sandbox.enabled: true`) via **bubblewrap** on Linux with socat‑bridged networking; `sandbox.filesystem` paths merge with permission rules. **Docker Sandboxes** (Jan 2026) run a dedicated microVM. **Auto mode** (Mar 25 2026): a Sonnet 4.6 classifier reviews each action + a server‑side prompt‑injection probe — shipped because `--dangerously-skip-permissions` "kept causing problems" (metrics: 0.4% false‑positive, **17% false‑negative**).

---

## 7. Auth, models & pricing

**One subscription, shared pool** across Claude Code / claude.ai / Desktop‑Cowork. Tiers: **Pro $20/mo** (defaults to **Sonnet**, no Opus default), **Max 5× $100/mo**, **Max 20× $200/mo** (default **Opus 4.8**), Team Premium (~$100/seat, 5 min), Enterprise. Free tier has **no** Claude Code access.

**Auth methods:** Pro/Max subscription OAuth (`/login`), Team/Enterprise, Console (API billing), and cloud providers **Bedrock** (`CLAUDE_CODE_USE_BEDROCK=1`), **Vertex** (`…USE_VERTEX=1`), **Foundry** (`…USE_FOUNDRY=1`) — cloud paths need env vars, no browser login. CI: `claude setup-token` → 1‑year `CLAUDE_CODE_OAUTH_TOKEN` (inference‑only).

**Credential precedence (verified):** (1) cloud‑provider creds if `USE_BEDROCK/VERTEX/FOUNDRY` set → (2) **`ANTHROPIC_AUTH_TOKEN`** (`Authorization: Bearer`, **for gateways/proxies**) → (3) `ANTHROPIC_API_KEY` (`X‑Api‑Key`) → (4) `apiKeyHelper` script → (5) `CLAUDE_CODE_OAUTH_TOKEN` → (6) subscription OAuth. **Item (2) is the documented, first‑class hook for routing to non‑Anthropic models** (see §8).

**Limits:** a **5‑hour rolling window** (counter starts on first prompt; doubled in May 2026) **and** **weekly caps** (introduced Aug 28 2025) — one general/Sonnet cap **plus a separate Opus weekly cap** (e.g. Max 5× ≈ 15–35 Opus hrs/wk). Hitting either blocks new prompts until reset; buy extra usage at API rates.

**API pricing (per Mtok, in/out):** Opus 4.8 **$5 / $25**, Sonnet 4.6 **$3 / $15**, Haiku 4.5 **$1 / $5**. Opus 4.8 Fast Mode $10/$50. Batches API = 50% off. **Prompt caching** auto‑on: cache read ~90% off; cache write 1.25× (5‑min) or 2× (1‑hr). ⚠️ **Correction (verified):** as of **March 13 2026 the 1M‑context surcharge was removed** — **all current models (Fable 5, Opus 4.8/4.7/4.6, Sonnet 4.6) run the full 1M window at standard pricing, no surcharge**. (The old "Sonnet 2×/1.5× above 200K" rule is retired.)

**Monitoring:** `/usage` (session tokens + plan‑limit bars, breakdown by skills/subagents/plugins/MCP; absorbed old `/cost`); Console `platform.claude.com/usage` is authoritative billing. **OpenTelemetry** (`CLAUDE_CODE_ENABLE_TELEMETRY=1`): `claude_code.cost.usage`, `.token.usage`, `.session.count`, `.lines_of_code.count`, `.commit.count`, `.pull_request.count`, etc. Telemetry **off by default**; `DISABLE_TELEMETRY` / `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC` opt out of Anthropic operational metrics.

> ⚠️ **Correction (verified):** the widely‑repeated "Default mode uses Opus for ~50% then silently downgrades to Sonnet with no opt‑out" is **outdated**. Anthropic **removed the Opus cap (Nov 24 2025)**; `default` now resolves to a per‑tier model, `opusplan` does the plan→exec switch, and you can pin `/model opus`. The historical silent‑fallback backlash (GitHub #3434) was real but the mechanism changed.

---

## 8. Multi‑model / BYOK / subscription routing — the clone's core mechanic

### 8.1 Claude Code itself can be pointed at any model via a gateway (officially supported)

Two env vars do it: **`ANTHROPIC_BASE_URL`** (proxy URL) + **`ANTHROPIC_AUTH_TOKEN`** (sent as `Authorization: Bearer`). The gateway must speak one of three formats — **Anthropic Messages** (`/v1/messages` + `/v1/messages/count_tokens`), **Bedrock InvokeModel**, or **Vertex rawPredict** — and forward `anthropic-beta`/`anthropic-version` headers. Anthropic **documents and endorses** this (the LLM‑gateway page, with explicit LiteLLM instructions). Model overrides: `ANTHROPIC_MODEL`, `ANTHROPIC_SMALL_FAST_MODEL`, `CLAUDE_CODE_SUBAGENT_MODEL`. **Gateway model discovery:** `CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY=1` (v2.1.129+) queries the gateway's `/v1/models` — **but only adds IDs starting with `claude` or `anthropic`** (so `gpt-4o` won't appear in the picker; add it via env vars).

### 8.2 The translating proxies people use

| Proxy | Lang | What it does |
|---|---|---|
| **LiteLLM** (`litellm[proxy]`) | Py | Official Anthropic‑documented. `config.yaml` maps virtual names → 100+ providers (OpenAI, Gemini, Vertex, Azure, Bedrock, Groq, Together, DeepSeek). Point `ANTHROPIC_BASE_URL` at it. ⚠️ PyPI 1.82.7/1.82.8 were malware‑compromised — pin safe versions. |
| **claude‑code‑router** (musistudio) | TS | `~/.claude-code-router/config.json`; **scenario routing** (`default`/`background`/`think`/`longContext`/`webSearch`/`image`). `ccr code`/`ccr ui`. Providers: OpenRouter, DeepSeek, **Ollama**, Gemini, Qwen, any OpenAI‑compatible. Built‑in transformers per provider. |
| **CLIProxyAPI** (router‑for‑me) | Go | Wraps **Gemini CLI / ChatGPT‑Codex / Claude Code / Qwen** OAuth logins and re‑exposes them as OpenAI/Gemini/Claude/Codex APIs — multi‑account rotation. |
| **claude‑code‑proxy** (raine) | — | Local Anthropic‑compatible proxy that drives Claude Code from a **ChatGPT (Codex)**, Kimi, or Cursor subscription. Set `CLAUDE_CODE_DISABLE_NONSTREAMING_FALLBACK=1`. |

### 8.3 ⚠️ The hard ToS line — credentials, not routing

**Routing API traffic through a gateway is fine. Reusing a *subscription* OAuth token is not.**

- **Jan 9 2026:** Anthropic deployed **server‑side enforcement** — third‑party tools authenticating with Pro/Max OAuth get: *"This credential is only authorized for use with Claude Code and cannot be used for other API requests."*
- **Feb 2026:** Anthropic's legal/compliance docs state OAuth is "intended exclusively" for purchasers using Claude Code and native Anthropic apps; **third‑party products — including the Agent SDK — must use API‑key auth**. (Some press framed this as a "Consumer ToS" change; the binding text actually lives in the Claude Code **legal‑and‑compliance** docs.)
- Real consequences: **OpenCode removed Claude OAuth** after a legal request; users reported account bans. Bridges like **Meridian** still exist but are **ToS‑violating / ban‑risk**.

**Contrast (huge for Codely's product strategy):**
- **OpenAI** *permits* ChatGPT/Codex subscription auth in third‑party tools — *"use Codex, and their ChatGPT subscription, wherever they like."* Codex CLI supports browser **and headless device‑code** OAuth.
- **Google** allows a **free personal‑Google‑account** Gemini tier (1,000 req/day) — but the open Gemini CLI is **sunsetting June 18 2026** for closed‑source Antigravity.

**Takeaway:** Codely can safely ship **Codex/ChatGPT and Gemini subscription login + BYOK + local models**. It should **not** ship Claude Pro/Max OAuth reuse — route Anthropic via the user's own **API key / Bedrock / Vertex** instead.

### 8.4 Known fidelity losses when routing to non‑Anthropic backends

- **Prompt caching:** ⚠️ *Correction* — caching is **not** broadly broken through LiteLLM. Properly configured Claude Code + LiteLLM using the **Anthropic Messages format preserves caching** (including the 2026 scoped‑cache beta). Caching **is** silently lost on a generic **OpenAI‑compatible passthrough** (`/v1/chat/completions`) and in VS Code's own BYOK — because `cache_control` never gets sent. Design Codely to translate to a native cache‑aware format.
- **Tool calling:** proxies vary; some add a ReAct‑XML fallback for models lacking native function calling. Streaming retries can duplicate tool calls unless disabled.
- **Reasoning/thinking blocks** are often dropped or remapped per backend; `count_tokens`/`cache_control` placement has had bugs.

---

## 9. Competitive landscape — model‑agnostic alternatives & recommended foundation

| Tool | License | Lang | Providers | Sub‑OAuth | Local | Provider abstraction |
|---|---|---|---|---|---|---|
| **OpenCode** (sst) | **MIT** | TS | 75+ | ChatGPT/Copilot ✅; **Claude removed (legal)** | ✅ | **Vercel AI SDK + models.dev registry** |
| **Aider** | Apache‑2.0 | Python | 75+ | ❌ key only | ✅ | **LiteLLM** (internal) |
| **Cline** | Apache‑2.0 | TS | 45+ | ❌ (own billing) | ✅ | single‑file `src/shared/api.ts` union |
| **Continue** | Apache‑2.0 | TS | any | ❌ | ✅ (autodetect) | config‑as‑code YAML |
| **Goose** (Block) | Apache‑2.0 (Linux Foundation/AAIF) | Rust | 25+ | ❌ | ✅ | **`Provider` trait** + LiteLLM provider |
| **Crush** (Charm) | **FSL‑1.1‑MIT** (source‑available, not OSI) | Go | 15+ | ❌ | ✅ | **"Catwalk" catalog** |
| **Codex CLI** (OpenAI) | Apache‑2.0 | Rust | OpenAI‑compat | **ChatGPT ✅ (allowed!)** | ✅ | OpenAI wire API |
| **Gemini CLI** | Apache‑2.0 | TS | Gemini | **Google free ✅** | community | vendor SDK — **deprecating 6/18/26** |
| **Qwen Code** | Apache‑2.0 | TS | multi | (ended 4/26) | ✅ | Gemini‑CLI fork, multi‑backend |
| **Kilo Code** | Apache‑2.0 | TS | 500+ | BYOK+own | ✅ | Cline‑style |
| **Roo Code** | Apache‑2.0 | TS | — | — | — | **DEAD — archived 5/2026** |
| **Amp** (Sourcegraph) / **Cursor CLI** | Proprietary | — | frontier/first‑party | own sub | ❌ | closed (Cursor is **BYOK‑hostile**) |

**Four provider‑abstraction patterns in the market:**
- **(A) External registry + AI SDK — OpenCode.** Fetches model catalog from **models.dev** (open JSON registry mapping provider → npm package + auth + models), inference via the **Vercel AI SDK** unified `generateText/streamText`. Unlisted providers via `@ai-sdk/openai-compatible`. **Separates metadata from transport** — the single most replicable idea.
- **(B) Go‑native catalog — Crush "Catwalk".** Embedded typed catalog (`openai`, `openai-compat`, `anthropic`, `gemini`, `azure`, `vertexai`); `GET /models` auto‑discovery.
- **(C) Trait/interface — Goose (Rust `Provider` trait) / Cline (`api.ts`).** Robust, but you own every adapter.
- **(D) Gateway delegation — Aider wraps LiteLLM.** Lowest effort for breadth, lowest‑common‑denominator features.

**Recommended foundation for Codely:** study **OpenCode** (MIT, TS) as the reference architecture — **models.dev registry + Vercel AI SDK** gives Claude‑Code‑class UX with day‑one access to 75+ providers and trivial OpenAI‑compatible/local onboarding. Pair with **Goose** for provider/MCP discipline (trait abstraction, Linux‑Foundation governance = no rug‑pull). Borrow **Crush's TUI** ideas (Charm/Bubble Tea) but **don't fork it** — FSL‑1.1 is not OSI‑open. Take Cline's **single‑source‑of‑truth provider config** idea. **Avoid as bases:** Roo Code (dead), Gemini CLI (deprecating), Cursor/Amp (closed).

---

## 10. Pain points to design out (Codely's differentiators)

1. **Binary permission model** — "constant interruption or total trust, nothing in between." After dozens of approvals users reach for `--dangerously-skip-permissions`, which grants full filesystem/network/shell access **that every subagent inherits, with no audit trail**. Repo files become agent inputs (CVE‑2025‑59536, CVE‑2026‑21852: malicious `.claude/hooks.json` → arbitrary shell). **Codely fix:** granular, context‑aware (user/branch/env) policies + structured audit logging by default; beat Anthropic auto‑mode's 17% false‑negative rate.
2. **Lossy auto‑compaction** drops mid‑task state (which files edited, repeated constraints). ⚠️ A **server‑side threshold (~150K tokens) didn't scale to the 1M window**, firing compaction at ~15% utilization (v2.1.75 era; later fixed in v2.1.117 to compute against the native window). `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE` can only **lower** the threshold (default ≈ `window − 13000` ≈ 83%, not 95%). **Codely fix:** deterministic task‑state persistence outside the conversation; window‑scaled, configurable, first‑class threshold.
3. **Usage caps & cost backlash** — Aug 2025 weekly limits "targeting power users," Jan 2026 "limited out in 10–15 minutes," Opus burn rate (~300–500K tokens / 30‑min session). **Codely fix:** transparent, portable, provider‑agnostic cost controls; let users pick cheaper models per task.
4. **Model lock‑in** to `api.anthropic.com` (gateways required for other providers; Bedrock/Vertex still serve only Anthropic). **Codely fix:** first‑class multi‑provider, with full **streamed tool‑call** fidelity (Claude Code leans on it for file/edit ops — a substitute provider must fully support tool calling).
5. **Reliability** — a confirmed **multi‑week degradation (Mar–Apr 2026)**; Anthropic's Apr 23 postmortem traced it to exactly three product‑layer changes (Mar 4 effort downgrade high→medium; Mar 26 idle‑session cache bug erasing reasoning history; Apr 16 verbosity prompt causing ~3% quality drop), all fixed by Apr 20 (v2.1.116). Recurring 2026 outages. **Codely fix:** multi‑provider failover so one vendor isn't a single point of failure; honest incident comms (users felt "gaslit" by early denials).
6. **Telemetry/privacy** — defaults to operational metrics on the Claude API; opt‑outs `DISABLE_TELEMETRY`, `DISABLE_ERROR_REPORTING`, `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`, `DO_NOT_TRACK`. ⚠️ **Footgun (community‑reported):** `DISABLE_TELEMETRY=1` also disabled feature‑flag delivery (GrowthBook/Statsig), silently turning off gated features/models — **keep telemetry strictly separate from feature delivery.** Consumer plans train on data unless opted out (5‑yr vs 30‑day retention).
7. **MCP context tax & flakiness** — each MCP server injects tool defs consuming ~1–15% of context up front (5–6 servers fill the window). Windows MCP calls hang ~5 min then fail. **Codely fix:** lazy‑load / summarize MCP tool schemas; robust timeouts; Windows parity.
8. **Performance** — Electron desktop ~2.1 GB vs ~340 MB terminal; latency on large monorepos (the very latency that triggered the Mar‑4 downgrade).

---

## 11. Blueprint — synthesis for Codely

**Keep (proven, copy these):** the four‑tier **settings hierarchy**; the **permissions** allow/deny/ask model + 6 modes; the **~30‑event hooks** system (but pick saner exit‑code semantics — Claude's "exit 2 blocks, exit 1 doesn't" is a footgun); the **open Agent Skills standard** (`SKILL.md`, portable — adopt it directly); **MCP** (HTTP/stdio + OAuth); **subagents** with tool/model restrictions + worktree isolation; **plugins + marketplaces**; `CLAUDE.md` memory; statusline/output‑styles/keybindings customization; headless `-p` + an SDK; GitHub Actions + scheduled/cron cloud agents; checkpoint/rewind; plan mode.

**Fix / do better:**
- **Provider abstraction first.** Build on the **registry (models.dev) + unified transport (Vercel AI SDK or equivalent)** pattern. Native multi‑provider, OpenAI‑compatible escape hatch, local models (Ollama/LM Studio/llama.cpp), with **full streamed tool‑call fidelity** and **cache‑aware translation** per provider.
- **Auth that respects subscriptions where legal.** BYOK (API keys) as the universal baseline; **Codex/ChatGPT subscription login** (OpenAI permits it — browser + device‑code) and **Gemini free Google login** as headline features; **Anthropic only via the user's own API key/Bedrock/Vertex** (never OAuth reuse). A pluggable auth layer per provider.
- **Permissions 2.0:** scoped, context‑aware, auditable‑by‑default; a middle ground between prompt‑fatigue and blanket trust; sandbox isolation as a first‑class mode.
- **Context engineering:** window‑scaled, configurable compaction; deterministic external task‑state; lazy MCP schema loading.
- **Telemetry decoupled** from feature delivery; privacy‑first defaults.
- **Resilience:** automatic cross‑provider failover.

**Strategic asymmetry to exploit:** Anthropic banned subscription‑OAuth reuse and locks to its own models; OpenAI/Google are open to subscription auth. A clone that is genuinely model‑agnostic + subscription‑friendly (where ToS allows) + BYOK/local‑first fills exactly the gap Claude Code's lock‑in leaves open.

---

## 12. Verification notes — what was corrected or remains uncertain

**Refuted / corrected (don't repeat the myth):**
- ❌ "Claude Code enforces Anthropic‑only models at the auth layer" → **false**; `ANTHROPIC_AUTH_TOKEN` Bearer gateway path is documented and endorsed.
- ❌ "Sonnet 1M context carries a 2×/1.5× surcharge above 200K" → **retired March 13 2026**; all current models run 1M at standard pricing.
- ❌ "Default mode uses Opus ~50% then silently downgrades, no opt‑out" → **outdated**; Opus cap removed Nov 24 2025; pin `/model opus`.
- ❌ "Prompt caching is silently disabled through LiteLLM" → **false for the native Anthropic‑format path**; only generic OpenAI‑compat passthrough / VS Code BYOK lose it.
- ❌ "Connectors directory = 343" → no official count; community trackers show ~439 (June 2026).
- ⚠️ `/pr-comments` removal pinned to "v2.1.91" is disputed (it *is* removed; exact version uncertain). `/vim` removal at **v2.1.92** is confirmed.

**Uncertain (community‑sourced, version‑sensitive — verify before relying):** the `DISABLE_TELEMETRY` → feature‑flag/1M‑model coupling; exact auto‑compaction thresholds (drift across releases); the precise wording/dates of the OAuth ban (substance confirmed: prohibited, enforced server‑side Jan 9 2026, Agent SDK named).

**Confirmed verbatim against official docs (3‑0 votes):** the settings hierarchy; permissions object; hook config + exit‑code semantics + ~30 events; statusline; the four output styles + `/output-style` removal; custom output‑style frontmatter; Agent SDK rebrand + provider env vars; the six auth methods + credential precedence; `setup-token`; the four MCP transports + three scopes + OAuth; skills/commands merge + scopes + frontmatter + substitutions; subagent `model: inherit` default + plugin‑subagent security restriction; routines API trigger + daily caps + session‑task limits; gateway model discovery filter + version gate; `DISABLE_TELEMETRY`; the Apr 23 postmortem's three changes.

### Key sources
Official: `code.claude.com/docs/en/{commands,keybindings,interactive-mode,checkpointing,context-window,model-config,settings,permissions,hooks,statusline,output-styles,skills,sub-agents,plugins,plugin-marketplaces,mcp,authentication,headless,agent-sdk/overview,github-actions,routines,scheduled-tasks,claude-code-on-the-web,sandboxing,llm-gateway,costs,monitoring-usage,data-usage,legal-and-compliance,troubleshooting}`, `platform.claude.com/docs/en/about-claude/pricing`, `claude.com/blog/introducing-routines-in-claude-code`, `anthropic.com/engineering/{claude-code-auto-mode,april-23-postmortem,building-agents-with-the-claude-agent-sdk}`. Competitive/proxy: `opencode.ai`, `models.dev`, `github.com/{sst/opencode,block/goose,charmbracelet/crush,openai/codex,musistudio/claude-code-router,router-for-me/CLIProxyAPI,raine/claude-code-proxy}`, `docs.litellm.ai`, `developers.openai.com/codex/auth`. Pain points / news: `siddhantkhare.com`, `theregister.com`, `infoq.com`, `fortune.com`, `venturebeat.com`, `techcrunch.com`, and numerous `github.com/anthropics/claude-code/issues`.
