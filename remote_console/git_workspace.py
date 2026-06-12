import os
import tempfile


class GitWorkspace:
    def __init__(self, config, runner, sessions):
        self.config = config
        self.runner = runner
        self.sessions = sessions

    def is_git_repo(self, path):
        code, stdout, _ = self.runner.run(
            ["git", "-C", path, "rev-parse", "--show-toplevel"],
            path,
            30,
        )
        return code == 0 and bool(stdout.strip())

    def ensure_worktree(self, session):
        if session.get("worktree") and os.path.isdir(session["worktree"]):
            return session

        if not self.config.auto_worktree:
            return self.sessions.update(session["id"], mode="edit", workdir=self.config.workdir)

        if not self.is_git_repo(self.config.workdir):
            raise RuntimeError("WORKDIR is not a git repository; cannot create worktree.")

        root = self.config.resolve_path(self.config.worktree_root)
        os.makedirs(root, exist_ok=True)
        worktree_path = os.path.join(root, session["id"])
        branch = "codex-remote/{}".format(session["id"])

        if not os.path.isdir(worktree_path):
            code, stdout, stderr = self.runner.run(
                ["git", "-C", self.config.workdir, "worktree", "add", "-b", branch, worktree_path, "HEAD"],
                self.config.workdir,
                120,
            )
            if code != 0:
                raise RuntimeError((stderr or stdout or "git worktree add failed").strip())

        return self.sessions.update(
            session["id"],
            mode="edit",
            workdir=worktree_path,
            worktree=worktree_path,
            branch=branch,
        )

    def diff_for_session(self, session):
        cwd = session.get("workdir") or self.config.workdir
        code1, stat, err1 = self.runner.run(["git", "-C", cwd, "diff", "--stat", "HEAD", "--", "."], cwd, 60)
        code2, diff, err2 = self.runner.run(["git", "-C", cwd, "diff", "HEAD", "--", "."], cwd, 60)
        body = ["session: {} ({})".format(session["id"], session.get("title", ""))]
        body.append("workdir: {}".format(cwd))
        body.append("diff stat:\n{}".format(stat.strip() or "(none)"))
        if code1 != 0 and err1.strip():
            body.append("stat error:\n{}".format(err1.strip()))
        if diff.strip():
            body.append("diff:\n{}".format(diff.strip()[-12000:]))
        if code2 != 0 and err2.strip():
            body.append("diff error:\n{}".format(err2.strip()))
        return "\n\n".join(body)

    def apply_session(self, session):
        if not session.get("worktree"):
            return False, "Session has no worktree. Nothing to apply."

        code, patch, stderr = self.runner.run(
            ["git", "-C", session["worktree"], "diff", "--binary", "HEAD"],
            session["worktree"],
            120,
        )
        if code != 0:
            return False, stderr.strip() or "Failed to create diff."
        if not patch.strip():
            return False, "No changes to apply."

        fd, patch_path = tempfile.mkstemp(prefix="codex-remote-", suffix=".patch", dir=self.config.root_dir)
        os.close(fd)
        try:
            with open(patch_path, "w", encoding="utf-8", newline="") as fh:
                fh.write(patch)
            check_code, _, check_err = self.runner.run(
                ["git", "-C", self.config.workdir, "apply", "--3way", "--check", patch_path],
                self.config.workdir,
                120,
            )
            if check_code != 0:
                return False, "Apply check failed:\n{}".format(check_err.strip())
            apply_code, _, apply_err = self.runner.run(
                ["git", "-C", self.config.workdir, "apply", "--3way", patch_path],
                self.config.workdir,
                120,
            )
            if apply_code != 0:
                return False, "Apply failed:\n{}".format(apply_err.strip())
        finally:
            try:
                os.remove(patch_path)
            except OSError:
                pass

        self.sessions.update(session["id"], status="applied")
        return True, "Applied changes from {} to {}.".format(session["worktree"], self.config.workdir)

    def discard_session(self, session):
        messages = []
        worktree = session.get("worktree")
        branch = session.get("branch")

        if worktree and os.path.isdir(worktree):
            code, stdout, stderr = self.runner.run(
                ["git", "-C", self.config.workdir, "worktree", "remove", "--force", worktree],
                self.config.workdir,
                120,
            )
            messages.append((stdout or stderr or "worktree removed").strip())
            if code != 0:
                return False, "\n".join(messages)

        if branch:
            code, stdout, stderr = self.runner.run(
                ["git", "-C", self.config.workdir, "branch", "-D", branch],
                self.config.workdir,
                120,
            )
            if code != 0 and "not found" not in stderr.lower():
                messages.append((stderr or stdout).strip())

        self.sessions.update(session["id"], status="discarded", worktree="", branch="", workdir=self.config.workdir)
        return True, "\n".join([m for m in messages if m]) or "Discarded session worktree."
