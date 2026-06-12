import threading
import time
import traceback
import urllib.error

from .codex_cli import CodexCli
from .config import Config
from .context_manager import ContextManager
from .git_workspace import GitWorkspace
from .process_runner import ProcessRunner
from .session_store import SessionStore
from .telegram_client import TelegramClient


APP_VERSION = "2026-06-03.4"


class RemoteConsoleApp:
    def __init__(self, config):
        self.config = config
        self.telegram = TelegramClient(config)
        self.sessions = SessionStore(config)
        self.context = ContextManager(config, self.sessions)
        self.runner = ProcessRunner(config)
        self.codex = CodexCli(config)
        self.git = GitWorkspace(config, self.runner, self.sessions)
        self.job_lock = threading.Lock()
        self.current_job = None

    def is_allowed(self, chat_id):
        return str(chat_id) in self.config.allowed_chat_ids

    def send(self, chat_id, text):
        self.telegram.send_message(chat_id, text)

    def active_session_or_create(self, chat_id):
        return self.sessions.ensure_active(chat_id)

    def target_session_for_guidance(self, chat_id):
        with self.job_lock:
            job = self.current_job
        if job:
            session = self.sessions.get(job["session_id"])
            if session:
                return session, True
        return self.active_session_or_create(chat_id), False

    def help_text(self):
        return (
            "Telegram Codex Remote Console\n\n"
            "Session:\n"
            "/new <title> - create and use a new session\n"
            "/sessions - list sessions\n"
            "/use <id> - switch active session\n"
            "/where - show active session\n\n"
            "Work:\n"
            "/ask <task> - read-only Codex turn\n"
            "/edit <task> - edit in isolated worktree\n"
            "/resume <task> - resume last Codex exec session\n"
            "/guide <note> - steer the running/next turn\n"
            "/pause - ask Codex to pause after current turn\n"
            "/status - show current job\n"
            "/cancel - stop current process\n\n"
            "Review:\n"
            "/diff - show active session diff\n"
            "/apply - apply worktree diff to base repo\n"
            "/discard - remove active worktree\n\n"
            "Context:\n"
            "/context - show durable context\n"
            "/history - show plain chat history\n"
            "/clear - clear plain chat history\n"
            "/id - show this Telegram chat id\n\n"
            "Plain text chat: {}\n"
            "Edit enabled: {}\n"
            "workdir: {}"
        ).format(
            "enabled" if self.config.plain_text_chat else "disabled",
            "enabled" if self.config.enable_edit else "disabled",
            self.config.workdir,
        )

    def start_session_job(self, chat_id, session, label, user_task, writable=False, resume=False, history_user_text=None):
        session_id = session["id"]
        prompt = self.context.build_prompt(session, user_task)
        args = self.codex.exec_args(prompt, writable=writable, resume=resume)
        cwd = session.get("workdir") or self.config.workdir
        progress_state = {"last_sent": ""}

        def worker():
            self.sessions.update(session_id, status="running")
            self.sessions.append_event(session_id, "user", user_task)
            if history_user_text is not None:
                self.context.append_history("user", history_user_text)

            def progress(elapsed, tail, heartbeat=False):
                summary = self._summarize_progress_tail(tail)
                if not summary:
                    if progress_state["last_sent"] == "heartbeat":
                        return
                    summary = "Codex is running. Waiting for useful output."
                    progress_state["last_sent"] = "heartbeat"
                elif summary == progress_state["last_sent"]:
                    return
                else:
                    progress_state["last_sent"] = summary

                prefix = "{} still running" if heartbeat else "{} running"
                self.send(chat_id, (prefix + " {}s\nsession: {}\n\n{}").format(label, elapsed, session_id, summary))

            code, stdout, stderr = self.runner.run_streaming(
                args,
                cwd,
                self.config.timeout_seconds,
                progress_cb=progress,
            )
            body = stdout.strip() or stderr.strip() or "(Codex finished with no output)"
            self.sessions.append_event(session_id, "assistant", body[-6000:])
            if history_user_text is not None:
                self.context.append_history("assistant", body[-6000:])

            self.sessions.update(session_id, status="idle" if code == 0 else "failed", last_exit_code=code)

            with self.job_lock:
                self.current_job = None

            if code == 0:
                self.send(chat_id, "{} finished\nsession: {}\n\n{}".format(label, session_id, body))
            else:
                details = []
                if stdout.strip():
                    details.append("stdout:\n{}".format(stdout.strip()[-4000:]))
                if stderr.strip():
                    details.append("stderr:\n{}".format(stderr.strip()[-4000:]))
                if code == 127:
                    details.append(
                        "codex command: {}\n"
                        "Fix TELEGRAM_CODEX_COMMAND in .env.ps1. On Windows, prefer codex.cmd or codex.exe full path."
                        .format(self.codex.display_command())
                    )
                self.send(chat_id, "{} failed with exit code {}\nsession: {}\n\n{}".format(
                    label,
                    code,
                    session_id,
                    "\n\n".join(details) or "(no output)",
                ))

            guidance = self.sessions.pop_guidance(session_id)
            if guidance:
                combined = "\n".join("- {}".format(item["text"]) for item in guidance)
                follow_up = (
                    "Continue the same session using these operator guidance notes. "
                    "Acknowledge any change in direction and proceed carefully:\n{}"
                ).format(combined)
                latest = self.sessions.get(session_id)
                self.start_session_job(
                    chat_id,
                    latest,
                    "codex guided follow-up",
                    follow_up,
                    writable=(latest.get("mode") == "edit" and self.config.enable_edit),
                    resume=True,
                )

        with self.job_lock:
            if self.current_job is not None:
                return False
            self.current_job = {
                "label": label,
                "session_id": session_id,
                "started": time.time(),
                "cwd": cwd,
            }
        self.send(chat_id, "{} accepted\nsession: {}\nworkdir: {}".format(label, session_id, cwd))
        threading.Thread(target=worker, daemon=True).start()
        return True

    def _summarize_progress_tail(self, tail):
        if not tail:
            return ""

        ignored_fragments = [
            "OpenAI Codex v",
            "workdir:",
            "model:",
            "provider:",
            "approval:",
            "sandbox:",
            "reasoning effort:",
            "reasoning summaries:",
            "session id:",
            "--------",
            "Use this context first:",
            "Background context, do not repeat unless useful:",
            "rmcp::transport::worker",
            "AuthRequiredError",
            "mcp.notion.com",
            "hook: SessionStart",
            "hook: SessionStart Completed",
            "tokens used",
        ]

        useful = []
        for raw_line in tail.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if any(fragment in line for fragment in ignored_fragments):
                continue
            if line.startswith("Got it. I’ll use") or line.startswith("Got it. I'll use"):
                continue
            if line.startswith("Current repo context noted:"):
                continue
            if line in ("user", "assistant"):
                continue
            useful.append(line)

        text = "\n".join(useful[-8:]).strip()
        if len(text) > 1200:
            return text[-1200:]
        return text

    def queue_or_start_ask(self, chat_id, session, label, prompt, writable=False, resume=False):
        if self.start_session_job(chat_id, session, label, prompt, writable=writable, resume=resume):
            return
        target, _ = self.target_session_for_guidance(chat_id)
        self.sessions.queue_guidance(target["id"], prompt)
        self.send(chat_id, "A job is running. I queued this as guidance for session {}.".format(target["id"]))

    def handle_message(self, message):
        chat_id = message.get("chat", {}).get("id")
        text = (message.get("text") or "").strip()
        if not chat_id or not text:
            return

        command, _, rest = text.partition(" ")
        command = command.split("@", 1)[0].lower()
        print("Telegram message: chat_id={} command={} text_len={}".format(chat_id, command, len(text)), flush=True)

        if command in ("/start", "/help"):
            print("Routing command {} to local help response.".format(command), flush=True)
            self.send(chat_id, self.help_text())
            return

        if command == "/id":
            print("Replying to /id for chat_id={}".format(chat_id), flush=True)
            self.send(chat_id, "chat_id: {}".format(chat_id))
            return

        if command == "/ping":
            print("Replying to /ping for chat_id={}".format(chat_id), flush=True)
            self.send(chat_id, "pong")
            return

        if not self.is_allowed(chat_id):
            self.send(chat_id, "Unauthorized. Send /id, then add this id to TELEGRAM_ALLOWED_CHAT_IDS.")
            return

        if command == "/new":
            session = self.sessions.create(chat_id, title=rest.strip() or "remote session", mode="chat")
            self.send(chat_id, "Created and selected session:\n{}".format(self.sessions.summary(session)))
            return

        if command == "/sessions":
            self.send(chat_id, self.sessions.list_for_chat(chat_id))
            return

        if command == "/use":
            session_id = rest.strip()
            session = self.sessions.get(session_id)
            if not session or session.get("chat_id") != str(chat_id):
                self.send(chat_id, "Session not found: {}".format(session_id))
                return
            self.sessions.set_active(chat_id, session_id)
            self.send(chat_id, "Selected session:\n{}".format(self.sessions.summary(session)))
            return

        if command == "/where":
            session = self.active_session_or_create(chat_id)
            self.send(chat_id, self.sessions.summary(session))
            return

        if command == "/status":
            with self.job_lock:
                job = self.current_job
            if not job:
                session = self.active_session_or_create(chat_id)
                self.send(chat_id, "No job is running.\n\n{}".format(self.sessions.summary(session)))
                return
            elapsed = int(time.time() - job["started"])
            self.send(chat_id, "Running: {label}\nsession: {session_id}\nelapsed: {elapsed}s\ncwd: {cwd}".format(
                elapsed=elapsed,
                **job
            ))
            return

        if command == "/cancel":
            if self.runner.terminate_current():
                with self.job_lock:
                    job = self.current_job
                if job:
                    self.sessions.update(job["session_id"], status="cancelled")
                self.send(chat_id, "Cancel requested.")
            else:
                self.send(chat_id, "No active process to cancel.")
            return

        if command == "/context":
            self.send(chat_id, self.context.read_context_file() or "No context file found.")
            return

        if command == "/history":
            self.send(chat_id, self.context.format_history() or "No chat history.")
            return

        if command == "/clear":
            self.context.clear_history()
            self.send(chat_id, "Chat history cleared.")
            return

        if command == "/guide":
            note = rest.strip()
            if not note:
                self.send(chat_id, "Usage: /guide <note>")
                return
            session, running = self.target_session_for_guidance(chat_id)
            count = self.sessions.queue_guidance(session["id"], note)
            if running:
                self.send(chat_id, "Guidance queued for session {}. Pending: {}".format(session["id"], count))
            else:
                self.send(chat_id, "Guidance saved. Use /resume <task> or send another message to continue.")
            return

        if command == "/pause":
            session, running = self.target_session_for_guidance(chat_id)
            count = self.sessions.queue_guidance(
                session["id"],
                "Pause after the current turn. Summarize what you found and wait for my next instruction before editing further.",
            )
            self.send(chat_id, "Pause guidance queued for session {}. Pending: {}. Running: {}".format(
                session["id"],
                count,
                "yes" if running else "no",
            ))
            return

        if command == "/ask":
            prompt = rest.strip()
            if not prompt:
                self.send(chat_id, "Usage: /ask <task>")
                return
            session = self.active_session_or_create(chat_id)
            self.queue_or_start_ask(chat_id, session, "codex ask", prompt, writable=False)
            return

        if command == "/edit":
            prompt = rest.strip()
            if not prompt:
                self.send(chat_id, "Usage: /edit <task>")
                return
            if not self.config.enable_edit:
                self.send(chat_id, "Edit is disabled. Set TELEGRAM_CODEX_ENABLE_EDIT=1 and restart.")
                return
            session = self.active_session_or_create(chat_id)
            try:
                session = self.git.ensure_worktree(session)
            except Exception as exc:
                self.send(chat_id, "Failed to prepare worktree:\n{}".format(exc))
                return
            self.queue_or_start_ask(chat_id, session, "codex edit", prompt, writable=True)
            return

        if command == "/resume":
            prompt = rest.strip()
            if not prompt:
                self.send(chat_id, "Usage: /resume <task>")
                return
            session = self.active_session_or_create(chat_id)
            writable = session.get("mode") == "edit" and self.config.enable_edit
            self.queue_or_start_ask(chat_id, session, "codex resume", prompt, writable=writable, resume=True)
            return

        if command == "/diff":
            session = self.active_session_or_create(chat_id)
            self.send(chat_id, self.git.diff_for_session(session))
            return

        if command == "/apply":
            session = self.active_session_or_create(chat_id)
            ok, msg = self.git.apply_session(session)
            self.send(chat_id, msg if ok else "Not applied:\n{}".format(msg))
            return

        if command == "/discard":
            session = self.active_session_or_create(chat_id)
            ok, msg = self.git.discard_session(session)
            self.send(chat_id, msg if ok else "Discard failed:\n{}".format(msg))
            return

        if not text.startswith("/") and self.config.plain_text_chat:
            with self.job_lock:
                running = self.current_job is not None
            if running:
                session, _ = self.target_session_for_guidance(chat_id)
                count = self.sessions.queue_guidance(session["id"], text)
                self.send(chat_id, "Guidance queued for session {}. Pending: {}".format(session["id"], count))
                return
            session = self.active_session_or_create(chat_id)
            prompt = (
                "Reply conversationally and helpfully. This is a read-only remote-console turn. "
                "If the user wants code edits, tell them to use /edit. User message:\n{}"
            ).format(text)
            if self.start_session_job(chat_id, session, "codex chat", prompt, writable=False, history_user_text=text):
                return
            target, _ = self.target_session_for_guidance(chat_id)
            self.sessions.queue_guidance(target["id"], text)
            self.send(chat_id, "A job is running. I queued this as guidance.")
            return

        self.send(chat_id, "Unknown command.\n\n{}".format(self.help_text()))

    def run(self):
        error = self.config.validate()
        if error:
            print(error)
            return 2

        if not self.config.allowed_chat_ids:
            print("Warning: TELEGRAM_ALLOWED_CHAT_IDS is empty. Only /id will be useful.", flush=True)

        try:
            self.telegram.delete_webhook(drop_pending_updates=self.config.drop_pending_updates)
            print("Telegram webhook cleared. drop_pending_updates={}".format(
                self.config.drop_pending_updates
            ), flush=True)
        except Exception as exc:
            print("Warning: failed to clear Telegram webhook: {}".format(exc), flush=True)

        try:
            self.telegram.set_commands([
                {"command": "ping", "description": "Test bot response"},
                {"command": "id", "description": "Show Telegram chat id"},
                {"command": "help", "description": "Show help"},
                {"command": "new", "description": "Create a new session"},
                {"command": "sessions", "description": "List sessions"},
                {"command": "where", "description": "Show active session"},
                {"command": "ask", "description": "Read-only Codex turn"},
                {"command": "edit", "description": "Edit in a worktree"},
                {"command": "guide", "description": "Guide running task"},
                {"command": "pause", "description": "Pause after current turn"},
                {"command": "status", "description": "Show task status"},
                {"command": "cancel", "description": "Stop current task"},
                {"command": "diff", "description": "Show session diff"},
                {"command": "apply", "description": "Apply worktree changes"},
                {"command": "discard", "description": "Discard worktree changes"},
                {"command": "context", "description": "Show durable context"},
                {"command": "history", "description": "Show chat history"},
                {"command": "clear", "description": "Clear chat history"},
            ])
            print("Telegram command menu registered.", flush=True)
        except Exception as exc:
            print("Warning: failed to set Telegram command menu: {}".format(exc), flush=True)

        try:
            me = self.telegram.get_me()
            print("Telegram bot connected: @{}".format(me.get("username", "(unknown)")), flush=True)
        except Exception as exc:
            print("Warning: failed to get bot identity: {}".format(exc), flush=True)

        print("Telegram Codex Remote Console {} started. workdir={}".format(
            APP_VERSION,
            self.config.workdir,
        ), flush=True)
        offset = None
        while True:
            try:
                params = {"timeout": str(self.config.poll_timeout_seconds)}
                if offset is not None:
                    params["offset"] = str(offset)
                updates = self.telegram.api(
                    "getUpdates",
                    params,
                    timeout=self.config.poll_timeout_seconds + self.config.api_timeout_seconds,
                )
                if updates:
                    print("Telegram updates received: {}".format(len(updates)), flush=True)
                for update in updates:
                    offset = update["update_id"] + 1
                    message = update.get("message") or update.get("edited_message")
                    if message:
                        self.handle_message(message)
            except urllib.error.URLError as exc:
                print("Network error: {}".format(exc), flush=True)
                time.sleep(5)
            except KeyboardInterrupt:
                print("Stopping.", flush=True)
                return 0
            except Exception:
                traceback.print_exc()
                time.sleep(3)


def main():
    return RemoteConsoleApp(Config()).run()
