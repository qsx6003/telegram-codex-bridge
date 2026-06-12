import os
import shutil
import subprocess
import threading
import time


class ProcessRunner:
    def __init__(self, config):
        self.config = config
        self.current_process = None
        self.lock = threading.Lock()

    def run(self, args, cwd, timeout, input_text=None):
        env = self._child_env()
        proc = subprocess.Popen(
            args,
            cwd=cwd,
            env=env,
            stdin=subprocess.PIPE if input_text is not None else None,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        try:
            stdout, stderr = proc.communicate(input=input_text, timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            stdout, stderr = proc.communicate()
            return 124, stdout, stderr + "\nTimed out after {} seconds.".format(timeout)
        return proc.returncode, stdout, stderr

    def run_streaming(self, args, cwd, timeout, progress_cb=None):
        executable = args[0]
        if os.path.dirname(executable):
            if not os.path.exists(executable):
                return 127, "", "Executable not found: {}".format(executable)
        elif shutil.which(executable) is None:
            return 127, "", "Executable not found in PATH: {}".format(executable)

        env = self._child_env()
        proc = subprocess.Popen(
            args,
            cwd=cwd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )

        with self.lock:
            self.current_process = proc

        stdout_parts = []
        stderr_parts = []
        start = time.time()
        last_progress = time.time()
        last_tail = ""
        auth_failed = False

        def reader(stream, parts):
            try:
                for line in iter(stream.readline, ""):
                    parts.append(line)
            finally:
                stream.close()

        threads = [
            threading.Thread(target=reader, args=(proc.stdout, stdout_parts), daemon=True),
            threading.Thread(target=reader, args=(proc.stderr, stderr_parts), daemon=True),
        ]
        for thread in threads:
            thread.start()

        try:
            while proc.poll() is None:
                elapsed = time.time() - start
                if elapsed > timeout:
                    proc.kill()
                    break

                if progress_cb and time.time() - last_progress >= self.config.stream_interval_seconds:
                    combined = ("".join(stderr_parts) + "\n" + "".join(stdout_parts)).strip()
                    tail = combined[-self.config.stream_tail_chars:].strip()
                    if self._is_openai_auth_failure(combined):
                        auth_failed = True
                        progress_cb(
                            int(elapsed),
                            "OpenAI authentication failed: Codex received 401 Unauthorized. "
                            "Check CODEX_API_KEY or local Codex login.",
                            False,
                        )
                        proc.kill()
                        break
                    if tail and tail != last_tail:
                        progress_cb(int(elapsed), tail, False)
                        last_tail = tail
                    elif not tail:
                        progress_cb(int(elapsed), "Codex is still working; no output yet.", True)
                    last_progress = time.time()

                time.sleep(0.5)
        finally:
            with self.lock:
                self.current_process = None

        for thread in threads:
            thread.join(timeout=2)

        stdout = "".join(stdout_parts)
        stderr = "".join(stderr_parts)
        if auth_failed:
            return 401, stdout, stderr + "\nOpenAI authentication failed: 401 Unauthorized."
        if time.time() - start > timeout and proc.returncode is None:
            return 124, stdout, stderr + "\nTimed out after {} seconds.".format(timeout)
        return proc.returncode, stdout, stderr

    def terminate_current(self):
        with self.lock:
            proc = self.current_process
        if proc and proc.poll() is None:
            proc.terminate()
            return True
        return False

    def _child_env(self):
        env = os.environ.copy()
        api_key = env.get("CODEX_API_KEY", "").strip()
        if api_key and ("replace_me" in api_key or api_key == "sk-"):
            env.pop("CODEX_API_KEY", None)
        return env

    def _is_openai_auth_failure(self, text):
        return (
            "401 Unauthorized" in text
            and ("api.openai.com" in text or "/v1/responses" in text)
        )
