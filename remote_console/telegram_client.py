import http.client
import json
import threading
import urllib.parse
import urllib.request


class TelegramClient:
    def __init__(self, config):
        self.config = config
        self._send_conn = None
        self._send_lock = threading.Lock()

    def api(self, method, params=None, timeout=None):
        data = urllib.parse.urlencode(params or {}).encode("utf-8")
        url = "https://api.telegram.org/bot{}/{}".format(self.config.bot_token, method)
        req = urllib.request.Request(url, data=data)
        if timeout is None:
            timeout = self.config.api_timeout_seconds
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        if not payload.get("ok"):
            raise RuntimeError("Telegram API error: {}".format(payload))
        return payload["result"]

    def send_message(self, chat_id, text):
        text = text or "(empty)"
        chunks = []
        while text:
            chunks.append(text[:self.config.max_reply_chars])
            text = text[self.config.max_reply_chars:]

        for idx, chunk in enumerate(chunks or ["(empty)"]):
            prefix = "" if idx == 0 else "[continued]\n"
            print("Telegram sendMessage start: chat_id={} chars={}".format(chat_id, len(prefix + chunk)), flush=True)
            self._send_message_fast({
                "chat_id": chat_id,
                "text": prefix + chunk,
                "disable_web_page_preview": "true",
            })
            print("Telegram sendMessage ok: chat_id={}".format(chat_id), flush=True)

    def _send_message_fast(self, params):
        with self._send_lock:
            try:
                return self._post_persistent("sendMessage", params)
            except Exception:
                self._close_send_conn()
                return self._post_persistent("sendMessage", params)

    def _post_persistent(self, method, params):
        if self._send_conn is None:
            self._send_conn = http.client.HTTPSConnection(
                "api.telegram.org",
                timeout=self.config.api_timeout_seconds,
            )

        path = "/bot{}/{}".format(self.config.bot_token, method)
        body = urllib.parse.urlencode(params).encode("utf-8")
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        self._send_conn.request("POST", path, body=body, headers=headers)
        resp = self._send_conn.getresponse()
        data = resp.read()
        payload = json.loads(data.decode("utf-8"))
        if resp.status >= 400 or not payload.get("ok"):
            raise RuntimeError("Telegram API error: {}".format(payload))
        return payload["result"]

    def _close_send_conn(self):
        if self._send_conn is not None:
            try:
                self._send_conn.close()
            finally:
                self._send_conn = None

    def set_commands(self, commands):
        self.api("setMyCommands", {
            "commands": json.dumps(commands, ensure_ascii=False),
        })

    def delete_webhook(self, drop_pending_updates=False):
        self.api("deleteWebhook", {
            "drop_pending_updates": "true" if drop_pending_updates else "false",
        })

    def get_me(self):
        return self.api("getMe")
