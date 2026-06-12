from .storage import read_json, write_json


class ContextManager:
    def __init__(self, config, sessions):
        self.config = config
        self.sessions = sessions

    def read_context_file(self):
        path = self.config.resolve_path(self.config.context_file)
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                return fh.read().strip()
        except FileNotFoundError:
            return ""

    def load_history(self):
        path = self.config.resolve_path(self.config.history_file)
        data = read_json(path, [])
        if isinstance(data, list):
            return data[-self.config.chat_history_limit:]
        return []

    def save_history(self, history):
        path = self.config.resolve_path(self.config.history_file)
        write_json(path, history[-self.config.chat_history_limit:])

    def append_history(self, role, text):
        history = self.load_history()
        history.append({"role": role, "text": text})
        self.save_history(history)

    def clear_history(self):
        self.save_history([])

    def format_history(self):
        history = self.load_history()
        if not history:
            return ""
        return "\n".join("{}: {}".format(item.get("role", "unknown"), item.get("text", "")) for item in history)

    def format_session_history(self, session):
        history = session.get("history", [])[-self.config.session_context_limit:]
        if not history:
            return ""
        return "\n".join("{}: {}".format(item.get("role", "unknown"), item.get("text", "")) for item in history)

    def build_prompt(self, session, user_task, extra_note=None):
        sections = []
        context = self.read_context_file()
        global_history = self.format_history()
        session_history = self.format_session_history(session)

        if context:
            sections.append("Durable context:\n{}".format(context))
        if global_history:
            sections.append("Recent Telegram chat history:\n{}".format(global_history))
        if session_history:
            sections.append("Current remote session history:\n{}".format(session_history))
        if extra_note:
            sections.append("Operator guidance:\n{}".format(extra_note))

        sections.append((
            "Remote console session:\n"
            "- id: {id}\n"
            "- title: {title}\n"
            "- mode: {mode}\n"
            "- working directory: {workdir}\n"
            "- base repository: {base_workdir}\n"
            "- worktree: {worktree}\n\n"
            "Answer the user's current task directly. Use context only as background; do not acknowledge, summarize, "
            "or repeat the context unless the user asks. If the request is broad, explain the plan before making large changes."
        ).format(**session))

        return "User task:\n{}\n\nBackground context, do not repeat unless useful:\n{}".format(
            user_task,
            "\n\n".join(sections),
        )
