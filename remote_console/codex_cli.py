class CodexCli:
    def __init__(self, config):
        self.config = config

    def exec_args(self, prompt, writable=False, resume=False):
        args = [self.config.codex_command, "exec"]
        if resume:
            args += ["resume", "--last"]
        if writable:
            args += ["--sandbox", "workspace-write"]
        args.append(prompt)
        return args

    def display_command(self):
        return self.config.codex_command
