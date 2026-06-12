# Telegram Codex Remote Console

这是一个手机端 Codex 控制台：Telegram 负责输入、通知和审批，本机 Windows 负责保留代码、密钥、内网环境和 Codex CLI 执行。

它不是远程桌面，也不是直接调用 OpenAI API 的聊天机器人。它的核心链路是：

```text
Telegram 手机消息
  -> bridge.py session manager
  -> 本机 codex exec
  -> git worktree 隔离编辑
  -> diff / apply / discard 人工确认
```

## 设计目标

- 手机可以随时下任务、看进度、补充引导、取消任务。
- 代码和 API key 留在本机，不上传到第三方服务。
- 普通聊天只读；代码修改必须显式 `/edit`。
- `/edit` 默认在隔离 worktree 中执行，不直接污染主仓库。
- 改完先看 `/diff`，确认后 `/apply` 合并到原仓库，不满意 `/discard` 丢弃。

## 代码结构

```text
bridge.py                         入口，只负责启动
remote_console/config.py          环境变量和路径配置
remote_console/telegram_client.py Telegram Bot API 封装
remote_console/session_store.py   session 状态、active session、guidance 队列
remote_console/context_manager.py 长期上下文、聊天历史、prompt 拼装
remote_console/process_runner.py  本机进程执行和流式输出
remote_console/codex_cli.py       codex exec 参数构造
remote_console/git_workspace.py   git worktree、diff、apply、discard
remote_console/app.py             Telegram 命令路由和远程控制台主循环
```

## 当前边界

- 看不到 Codex 桌面版已有会话。
- 运行中引导采用“排队续跑”：你发的指导会进入队列，当前 Codex 回合结束后自动 `resume --last` 继续。
- 还不是原生 App，没有按钮 UI；所有操作通过 Telegram 命令完成。

## 命令

Session：

```text
/new <title>       创建并选中新会话
/sessions          查看最近会话
/use <id>          切换当前会话
/where             查看当前会话
```

Work：

```text
/ask <task>        只读让 Codex 分析/回答
/edit <task>       在隔离 worktree 中让 Codex 改代码
/resume <task>     续接上一次 codex exec session
/guide <note>      给当前/运行中的会话补充引导
/pause             要求当前回合后暂停并总结
/status            查看当前任务
/cancel            停止当前 Codex 进程
```

Review：

```text
/diff              查看当前会话 diff
/apply             把 worktree diff 应用到主仓库
/discard           删除当前会话 worktree
```

Context：

```text
/context           查看长期上下文
/history           查看普通聊天历史
/clear             清空普通聊天历史
/id                查看 Telegram chat id
/ping              测试 bot 发消息是否秒回
```

普通文本也可以直接发。没有任务在跑时，它会作为只读聊天；有任务在跑时，它会自动变成 guidance 队列。

## 第一次配置

1. 在 Telegram 找 `@BotFather` 创建 bot，拿到 token。
2. 复制配置文件：

```powershell
cd D:\SINGLE_CODE\telegram-codex-bridge
Copy-Item .\config.example.ps1 .\.env.ps1
```

3. 编辑 `.env.ps1`：

```powershell
$env:TELEGRAM_BOT_TOKEN = "BotFather给你的token"
$env:TELEGRAM_ALLOWED_CHAT_IDS = ""
$env:TELEGRAM_CODEX_WORKDIR = "D:\SINGLE_CODE\ics-vdi-manager"
$env:CODEX_API_KEY = "你的OpenAI API key"
```

4. 启动：

```powershell
. .\.env.ps1
python .\bridge.py
```

5. 手机给 bot 发 `/id`，把返回的 chat id 填入 `.env.ps1`：

```powershell
$env:TELEGRAM_ALLOWED_CHAT_IDS = "123456789"
```

6. 重启脚本。

## 推荐工作流

先创建会话：

```text
/new 修复镜像删除失败
```

先分析，不改：

```text
/ask 先看当前 diff 和 openstack desktop 相关流程，给我方案，不要改代码
```

中间引导：

```text
只关注 openstack，不要碰 pve 和 libvirt
```

允许编辑前，在 `.env.ps1` 开启：

```powershell
$env:TELEGRAM_CODEX_ENABLE_EDIT = "1"
```

然后让 Codex 在 worktree 中改：

```text
/edit 按方案 2 修改，保持改动最小
```

看 diff：

```text
/diff
```

确认合并：

```text
/apply
```

不满意丢弃：

```text
/discard
```

## 长期上下文

复制 `context.example.md` 为 `context.local.md`，写入你的长期任务背景。脚本会在 `/ask`、`/edit`、普通聊天和 `/resume` 时自动附加。

示例：

```markdown
# 当前任务

- 仓库：D:\SINGLE_CODE\ics-vdi-manager
- 分支：branch-v2.6.2
- 目标：镜像 VM 编辑/删除/提交流程改为快照模式
- 注意：不要回退用户已有的 desktop.py 改动
```

## 安全建议

- 必须配置 `TELEGRAM_ALLOWED_CHAT_IDS`。
- 默认关闭 `/edit`，需要 `TELEGRAM_CODEX_ENABLE_EDIT=1` 才能改代码。
- 普通文本永远不会直接改代码。
- `/edit` 默认使用 git worktree 隔离。
- `/apply` 会先执行 `git apply --3way --check`，失败则不会应用。
- 不提供任意 shell 命令入口。
- 不要把 `.env.ps1`、`sessions.json`、`chat_history.json` 提交到 git。
