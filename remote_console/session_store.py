import threading
import time

from .storage import read_json, write_json


def now_text():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def new_session_id():
    return "s" + time.strftime("%Y%m%d%H%M%S")


class SessionStore:
    def __init__(self, config):
        self.config = config
        self.lock = threading.RLock()

    @property
    def state_path(self):
        return self.config.resolve_path(self.config.state_file)

    def load(self):
        with self.lock:
            state = read_json(self.state_path, {"active_by_chat": {}, "sessions": {}})
            if not isinstance(state, dict):
                state = {"active_by_chat": {}, "sessions": {}}
            state.setdefault("active_by_chat", {})
            state.setdefault("sessions", {})
            return state

    def save(self, state):
        with self.lock:
            write_json(self.state_path, state)

    def get(self, session_id):
        return self.load()["sessions"].get(session_id)

    def get_active_id(self, chat_id):
        state = self.load()
        session_id = state["active_by_chat"].get(str(chat_id))
        if session_id in state["sessions"]:
            return session_id
        return None

    def get_active(self, chat_id):
        session_id = self.get_active_id(chat_id)
        return self.get(session_id) if session_id else None

    def set_active(self, chat_id, session_id):
        state = self.load()
        state["active_by_chat"][str(chat_id)] = session_id
        self.save(state)

    def create(self, chat_id, title=None, mode="chat"):
        session_id = new_session_id()
        session = {
            "id": session_id,
            "title": (title or "remote session").strip()[:80],
            "chat_id": str(chat_id),
            "mode": mode,
            "status": "idle",
            "base_workdir": self.config.workdir,
            "workdir": self.config.workdir,
            "worktree": "",
            "branch": "",
            "created": now_text(),
            "updated": now_text(),
            "history": [],
            "pending_guidance": [],
            "last_exit_code": None,
        }
        state = self.load()
        state["sessions"][session_id] = session
        state["active_by_chat"][str(chat_id)] = session_id
        self.save(state)
        return session

    def ensure_active(self, chat_id, title=None):
        session = self.get_active(chat_id)
        if session:
            return session
        return self.create(chat_id, title=title or "chat", mode="chat")

    def update(self, session_id, **updates):
        state = self.load()
        session = state["sessions"].get(session_id)
        if not session:
            return None
        session.update(updates)
        session["updated"] = now_text()
        self.save(state)
        return session

    def append_event(self, session_id, role, text):
        state = self.load()
        session = state["sessions"].get(session_id)
        if not session:
            return
        history = session.setdefault("history", [])
        history.append({"role": role, "text": text, "time": now_text()})
        session["history"] = history[-self.config.session_context_limit:]
        session["updated"] = now_text()
        self.save(state)

    def queue_guidance(self, session_id, text):
        state = self.load()
        session = state["sessions"].get(session_id)
        if not session:
            return None
        pending = session.setdefault("pending_guidance", [])
        pending.append({"text": text, "time": now_text()})
        session["updated"] = now_text()
        self.save(state)
        self.append_event(session_id, "user-guidance", text)
        return len(pending)

    def pop_guidance(self, session_id):
        state = self.load()
        session = state["sessions"].get(session_id)
        if not session:
            return []
        guidance = session.get("pending_guidance", [])
        session["pending_guidance"] = []
        session["updated"] = now_text()
        self.save(state)
        return guidance

    def summary(self, session):
        pending = session.get("pending_guidance", [])
        return (
            "{id} [{status}] {mode} - {title}\n"
            "workdir: {workdir}\n"
            "branch: {branch}\n"
            "pending guidance: {pending}\n"
            "updated: {updated}"
        ).format(
            id=session.get("id", ""),
            status=session.get("status", ""),
            mode=session.get("mode", ""),
            title=session.get("title", ""),
            workdir=session.get("workdir", ""),
            branch=session.get("branch", "") or "(none)",
            pending=len(pending),
            updated=session.get("updated", ""),
        )

    def list_for_chat(self, chat_id):
        state = self.load()
        rows = []
        active = state["active_by_chat"].get(str(chat_id))
        for session in state["sessions"].values():
            if session.get("chat_id") == str(chat_id):
                marker = "*" if active == session["id"] else " "
                rows.append("{} {}".format(marker, self.summary(session)))
        return "\n\n".join(rows[-10:]) or "No sessions."
