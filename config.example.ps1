# Copy this file to .env.ps1, then edit the values.

$env:TELEGRAM_BOT_TOKEN = "<your-telegram-bot-token>"

# Start the bot once, send /id in Telegram, then put that id here.
# Multiple ids are comma-separated: "123,456"
$env:TELEGRAM_ALLOWED_CHAT_IDS = ""

# The repository Codex should operate on.
$env:TELEGRAM_CODEX_WORKDIR = "D:\path\to\your\repo"

# Usually "codex" if it is in PATH.
$env:TELEGRAM_CODEX_COMMAND = "codex"

# API-key auth for Codex automation.
$env:CODEX_API_KEY = "<your-codex-api-key>"

# Keep edits disabled until you explicitly want /edit.
$env:TELEGRAM_CODEX_ENABLE_EDIT = "0"

# /edit creates an isolated git worktree by default.
$env:TELEGRAM_CODEX_AUTO_WORKTREE = "1"
$env:TELEGRAM_CODEX_WORKTREE_ROOT = ".\worktrees"

# Runtime limits.
$env:TELEGRAM_CODEX_TIMEOUT_SECONDS = "3600"
$env:TELEGRAM_POLL_TIMEOUT_SECONDS = "5"
$env:TELEGRAM_API_TIMEOUT_SECONDS = "8"
$env:TELEGRAM_MAX_REPLY_CHARS = "3500"
$env:TELEGRAM_STREAM_INTERVAL_SECONDS = "5"
$env:TELEGRAM_STREAM_TAIL_CHARS = "1800"

# Startup behavior: ignore old queued Telegram commands from before this process started.
$env:TELEGRAM_DROP_PENDING_UPDATES = "1"

# Optional: create context.local.md and set this path if you want another name.
$env:TELEGRAM_CODEX_CONTEXT_FILE = ".\context.local.md"
$env:TELEGRAM_CODEX_STATE_FILE = ".\sessions.json"

# Plain Telegram text becomes a read-only Codex chat.
$env:TELEGRAM_PLAIN_TEXT_CHAT = "1"
$env:TELEGRAM_CHAT_HISTORY_FILE = ".\chat_history.json"
$env:TELEGRAM_CHAT_HISTORY_LIMIT = "20"
$env:TELEGRAM_SESSION_CONTEXT_LIMIT = "12"
