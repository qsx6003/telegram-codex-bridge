import os


class Config:
    def __init__(self):
        self.root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

        self.bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
        self.codex_command = os.environ.get("TELEGRAM_CODEX_COMMAND", "codex").strip()
        self.workdir = os.environ.get("TELEGRAM_CODEX_WORKDIR", os.getcwd()).strip()

        self.context_file = os.environ.get(
            "TELEGRAM_CODEX_CONTEXT_FILE",
            os.path.join(self.root_dir, "context.local.md"),
        ).strip()
        self.history_file = os.environ.get(
            "TELEGRAM_CHAT_HISTORY_FILE",
            os.path.join(self.root_dir, "chat_history.json"),
        ).strip()
        self.state_file = os.environ.get(
            "TELEGRAM_CODEX_STATE_FILE",
            os.path.join(self.root_dir, "sessions.json"),
        ).strip()
        self.worktree_root = os.environ.get(
            "TELEGRAM_CODEX_WORKTREE_ROOT",
            os.path.join(self.root_dir, "worktrees"),
        ).strip()

        self.enable_edit = os.environ.get("TELEGRAM_CODEX_ENABLE_EDIT", "0").strip() == "1"
        self.plain_text_chat = os.environ.get("TELEGRAM_PLAIN_TEXT_CHAT", "1").strip() == "1"
        self.auto_worktree = os.environ.get("TELEGRAM_CODEX_AUTO_WORKTREE", "1").strip() == "1"
        self.drop_pending_updates = os.environ.get("TELEGRAM_DROP_PENDING_UPDATES", "1").strip() == "1"

        self.timeout_seconds = int(os.environ.get("TELEGRAM_CODEX_TIMEOUT_SECONDS", "3600"))
        self.poll_timeout_seconds = int(os.environ.get("TELEGRAM_POLL_TIMEOUT_SECONDS", "50"))
        self.api_timeout_seconds = int(os.environ.get("TELEGRAM_API_TIMEOUT_SECONDS", "8"))
        self.max_reply_chars = int(os.environ.get("TELEGRAM_MAX_REPLY_CHARS", "3500"))
        self.chat_history_limit = int(os.environ.get("TELEGRAM_CHAT_HISTORY_LIMIT", "20"))
        self.stream_interval_seconds = int(os.environ.get("TELEGRAM_STREAM_INTERVAL_SECONDS", "10"))
        self.stream_tail_chars = int(os.environ.get("TELEGRAM_STREAM_TAIL_CHARS", "1800"))
        self.session_context_limit = int(os.environ.get("TELEGRAM_SESSION_CONTEXT_LIMIT", "12"))

        raw = os.environ.get("TELEGRAM_ALLOWED_CHAT_IDS", "").strip()
        self.allowed_chat_ids = {item.strip() for item in raw.split(",") if item.strip()}

    def resolve_path(self, path):
        if os.path.isabs(path):
            return path
        return os.path.abspath(os.path.join(self.root_dir, path))

    def validate(self):
        if not self.bot_token:
            return "TELEGRAM_BOT_TOKEN is required"
        if not os.path.isdir(self.workdir):
            return "TELEGRAM_CODEX_WORKDIR does not exist: {}".format(self.workdir)
        return None
