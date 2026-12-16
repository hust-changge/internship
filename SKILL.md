---
name: internship
description: 实习技能用于教师社区的 Cycling 发布。用户说“发布生产”“发布到生产环境”或要求提交上线申请时，按当前分支处理 GitLab 标签，在 Cycling 填好并直接提交前后端联合上线工单。也支持只填工单，以及用 test 分支发布、预览或查询 testb 任务。使用本机配置指定的个人 Microsoft Edge。
---

# 实习技能

通过终端运行本技能目录下的 Python 脚本，禁用电脑操作技能。脚本通过 Windows 辅助功能接口操作个人 Microsoft Edge 中的 Cycling，按本机配置核对站点、个人资料和登录账号。登录失效时由用户在该个人窗口登录 Cycling 工作台。一次只运行一个命令，保留用户未提交的页面和草稿。

- 用户明确要求测试环境或 testb，走下方「测试环境」。查询或预览不得启动任务。
- 用户下达「发布生产」「发生产」「发布到生产环境」或同义的生产发布、提交上线申请指令，即授权本次直接填好并提交一张联合上线工单。按「生产上线申请」运行 `production.py --submit`，无需再次询问。到提交审批为止，不代审批，不在发布中心创建 prod 任务，不调用 `cycling.py publish`。
- 若本次明确说「只填工单」「先别提交」「留给我提交」或只要求填写草稿，优先遵循该限制，省略 `--submit`。只问进度、预览、引用指令、调整技能或设定未来偏好，均不触发实际提交。
- 目标不明确且上下文无法判断时先澄清。只调整技能或解释流程时不打标签、不填单、不部署。

## 运行环境

首次使用时，将 [config.example.json](config.example.json) 复制到仓库外的 `%LOCALAPPDATA%\Codex\cycling-testb\internship.local.json`，在本机副本中填写真实值。已有配置时不要覆盖。配置缺失或有误时停止发布，不猜测目标或账号。

- `cycling_host`、`gitlab_host` 只填主机名，`gitlab_project` 填 GitLab 的组和仓库路径，省略 `.git`。
- `edge_profile` 为 Edge 个人资料的名字，`developer` 为 Cycling 登录账号及开发工程师，`tester` 为测试工程师。
- `frontend`、`backend` 分别填写应用名 `name`、应用编号 `app_id` 和测试环境编号 `testb_id`。编号使用数字字符串。
- 不在配置中保存密码或令牌。不要提交真实配置、运行记录或含内部链接的日志。

从本次教师社区仓库执行 PowerShell，先保存仓库路径，再切到技能目录。

```powershell
$repo = (git rev-parse --show-toplevel)
$runner = "$env:USERPROFILE\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
Set-Location -LiteralPath "$env:USERPROFILE\.codex\skills\internship"
```

运行依赖和历史提交记录沿用原数据目录 `%LOCALAPPDATA%\Codex\cycling-testb`。仅在依赖缺失时用该解释器执行 `-m pip install --target "$env:LOCALAPPDATA\Codex\cycling-testb\runtime" uiautomation==2.0.29 comtypes==1.5.0`。

## 生产上线申请

1. 在仓库核对当前分支、HEAD 和改动状态。使用 [release_tags.py](scripts/release_tags.py) 预览 GitLab origin 的发布标签、回滚标签和提交。只包含当前分支已提交的内容，排除工作区未提交的更改。不要切换到其他分支。

```powershell
& $runner -B -X utf8 .\scripts\release_tags.py --repo $repo
```

2. 若 `existing=true`，直接复用最新标签。若为 false，用户要求准备生产发布时，按下方命令创建并核实单个远端标签。仅预览或明确不打标签时禁止执行此命令。沿用 `tag-community-update-YYYYMMDD`，同日有新提交时递增数字后缀。禁止强推、移动旧标签和推送全部标签。推送结果不确定时先重新只读预览。

```powershell
& $runner -B -X utf8 .\scripts\release_tags.py --repo $repo --create
```

3. 根据预览中的 `rollback_commit` 到 `commit` 用 `git -C $repo log --oneline <旧提交>..<新提交>` 和 `git -C $repo diff --stat <旧提交> <新提交>` 检查本次改动，核实关键代码及迁移。用中文为 `$subject`、`$features`、`$impact`、`$risk` 分别赋值，写明主题、功能变化、影响模块、实际风险与回退限制。不照抄示例、历史工单或未经核实的测试结论。仅修复缺陷或明确要求其他发版类型时按实际情况核对，脚本当前用于正常更新。
4. 用 [production.py](scripts/production.py) 在「工单中心 → 发起 → 上线申请与办理」填写一张联合工单。已打开同一张申请时原地补齐，不刷新。收到「发布生产」指令时执行下面的命令，脚本核对表单和 GitLab 后直接提交。只填草稿时从命令中去掉 `--submit`。

```powershell
& $runner -B -X utf8 .\scripts\production.py --submit --repo $repo --subject $subject --features $features --impact $impact --risk $risk
```

- 工单只包含本机配置中的前端和后端两个应用。用项目行内的「+」增加第二行。两端均选最新发布标签、次新回滚标签，开发工程师和测试工程师分别选配置中的 `developer` 和 `tester`。
- 选择「可以同时上线」「正常更新」，计划上线日期为北京时间当天。复制提测工单、JIRA 子任务、期望上线时间、抄送和其他选填项均留空。
- 版本列表未同步、既有内容冲突或会话改变时保留表单，不覆盖草稿、不重复打标。只填草稿时回报「已填好，未提交」，保留原标签页。
- 只在取得明确回执或从工单中心核实后报告「上线工单已提交」，附上两端、上线和回滚标签、日期，以及页面实际提供的工单号或链接。不要将提交审批报告为已上线。
- 脚本在点击前记录到 `%LOCALAPPDATA%\Codex\cycling-testb\production-<标签>.json`。同一标签已有成功记录时返回 `already_submitted=true`，告知用户已提交过，本次未重复提交。结果不明时按账号、主题、项目、标签和时间查重，未核实前禁止重提或换标签绕过记录。

## 测试环境

| 端 | 项目 | 环境 | 分支 |
| --- | --- | --- | --- |
| frontend | `frontend.name` | `testb` | `test` |
| backend | `backend.name` | `testb` | `test` |

默认先前端、再后端。用户只指定一端时只操作该端。每次只运行一个命令。发布 testb 永远选「分支：test」，即使刚打了标签或上一任务使用其他分支。站点若默认进入 prod，只能切换至 testb。遇到账号、环境、项目或分支冲突时暂停相关提交。

### 查看任务与预览

```powershell
& $runner -B -X utf8 .\scripts\cycling.py latest frontend
& $runner -B -X utf8 .\scripts\cycling.py latest backend
```

结合远端 `test` 已合入的变更和各端上次成功构建的实际提交，分别写一句中文描述。前端概括页面和交互，后端概括接口与业务规则。重发同一版本时写明真实原因。仅根据可以核实的改动填写，排除未推送内容。用 `latest` 查询最近记录。只要求预览时用 `preview frontend --description $frontText` 或对应后端命令，脚本核对表单后取消。

### 提交并启动 testb

用户要求发布 testb 时，`publish` 选择「正常更新」并点击「提交并启动」。前端任务出现在左侧列表后立即提交后端。确认指定的任务均已生成后就结束，回报任务编号和链接，无需等待构建或部署成功。仅保存待启动任务的请求不能使用此命令。

为本次请求生成唯一的英文数字批次号，例如用 `Get-Date -Format yyyyMMdd-HHmmss`，两端共用同一个值。记录批次号供重试使用。以下命令中的 `$batch`、`$frontText`、`$backText` 由本次实际数据赋值。

```powershell
& $runner -B -X utf8 .\scripts\cycling.py publish frontend --run $batch --description $frontText
& $runner -B -X utf8 .\scripts\cycling.py publish backend --run $batch --description $backText
```

核对 `publish` 返回的项目、环境、版本 `test`、发起人、描述和任务 ID。正常返回即报告「已提交并启动」。默认流程到此结束。

### 异常恢复与按需查询

- 若提交超时或中断，先查 `%LOCALAPPDATA%\Codex\cycling-testb` 中的批次记录。用原批次执行 `status frontend --run $batch` 或对应后端命令查重。无法确认时报告该端待核实，禁止换批次重复提交。
- 仅在用户询问进度、要求等待或排查失败时查询发布状态。明确要求等待时才持续刷新到终态。需要核对构建版本或排查失败时给 `status` 添加 `--log`。
