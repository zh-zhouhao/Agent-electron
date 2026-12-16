# 开发、部署与验收手册

## 1. 选择运行方式

| 目标                | 需要准备                                                   | 适用场景                                               |
| ------------------- | ---------------------------------------------------------- | ------------------------------------------------------ |
| 使用 Windows 安装包 | 安装 EXE 和模型凭据                                        | 在用户电脑上运行，不需要安装 Python、uv、Node 或 CMake |
| 本地开发            | Node.js ≥ 22.12、npm、uv、Python 3.13，按需安装 C++ 工具链 | 查看代码、调试和修改                                   |
| 共享知识库          | 独立目录、uv、一个服务进程、访问凭据                       | 受信任成员之间共享文档和缓存                           |
| 集成已有系统        | 知识 API、远程 MCP 地址及各自的访问凭据                    | 对接已有企业服务                                       |

客户端始终在本机运行 Python Agent。即使另有知识服务，也无需把聊天工作流部署在服务器上。未配置知识服务时自动使用本机存储。未配置模型密钥时可以先使用文档管理功能。

## 2. 第一次搭建开发环境

在 Windows 上安装 Node.js、[uv](https://docs.astral.sh/uv/) 和 Git。需要本地工具时再安装 CMake、Visual Studio 2022 的“使用 C++ 的桌面开发”工作负载以及 Windows SDK。从仓库根目录执行以下命令。

```powershell
node --version
uv --version
npm ci
npm run agent:sync
npm run native:build
```

`agent:sync` 按锁文件创建 `python/.venv`。缺少对应 Python 时可先运行 `uv python install 3.13`。`native:build` 调用 CMake 并将程序暂存到 `.packaging/native`。也可设置 `MCP_CPP_EXE` 为已编译的可执行文件。

### VS Code 识别 Python 依赖

用 VS Code 打开仓库根目录。工作区默认使用 Windows 解释器 `python/.venv/Scripts/python.exe`，同时将 `python/` 设为本地模块的搜索目录。macOS 和 Linux 开发者可通过 `Python: Select Interpreter` 选择 `python/.venv/bin/python`。

如果移动工程后大量导入出现黄色波浪线，先在仓库根目录确认当前环境能加载依赖。

```powershell
uv run --project python --locked --no-sync python -c "import sys, langgraph, langchain_deepseek, sqlite_vec, fastapi; print(sys.executable)"
```

若命令成功，检查 VS Code「输出 → Python Language Server」中当前工程的 `pythonPath`。它应指向上面打印的解释器文件。若仍是旧路径、系统 Python 或仅指向 `.venv` 目录，执行 `Python: Select Interpreter` 重新选择。若命令提示缺包，运行 `npm run agent:sync` 恢复锁文件中的开发依赖。

### 本地模型配置

已有本地配置可以继续使用。尚未创建时，复制空模板，避免覆盖现有配置。

```powershell
if (-not (Test-Path -LiteralPath config/app.config.local.json)) {
  Copy-Item -LiteralPath config/app.config.default.json -Destination config/app.config.local.json
}
```

用编辑器打开 `config/app.config.local.json`，把 API Key 填入 `deepseekApiKey`。若使用默认构建产物，`mcpCppExe` 可以留空。此文件已被 Git 忽略。默认模板必须保持空密钥。

```json
{
  "mcpCppExe": "",
  "deepseekApiKey": ""
}
```

```powershell
npm run dev
```

开发界面由本机 Vite 提供，默认使用 `127.0.0.1:3100`。首次聊天或打开知识库时启动 Python，可能需要等待几秒。前端热更新不会重启常驻 Python，修改 Python、Skill 或启动配置后请完整退出并重新启动客户端。

### 维护依赖

在项目根目录用 `uv add --project python 包名` 增加运行时依赖，使用 `uv add --project python --dev 包名` 增加测试依赖。服务组为 `service`，打包组为 `packaging`。版本升级后提交 `pyproject.toml` 和 `uv.lock` 并重跑测试。无需手动激活虚拟环境。

## 3. 可配置项

环境变量应在启动 Electron 之前设置。模型密钥可覆盖本地 JSON。设置远程地址意味着对应服务将收到业务数据，请使用受信任的端点。以下均为可选项，真实模型聊天需要提供一种密钥来源。

| 变量                                                | 用途与默认值                                                              |
| --------------------------------------------------- | ------------------------------------------------------------------------- |
| `DEEPSEEK_API_KEY`                                  | 模型密钥，优先于本地 `deepseekApiKey`                                     |
| `DEEPSEEK_BASE_URL`                                 | 默认 `https://api.deepseek.com`，填写根地址，SDK 添加 `/chat/completions` |
| `DEEPSEEK_MODEL`                                    | 默认 `deepseek-flash`。服务必须支持流式函数调用和 DeepSeek 非思考模式     |
| `AGENT_REFLECTION`                                  | 默认开启，设为 `false` 或 `0` 可跳过额外的反思模型调用                    |
| `MCP_CPP_EXE`                                       | 开发时覆盖 `mcpCppExe`。安装版优先使用随包的 C++ 服务                     |
| `MCP_CPP_PROJECT_DIR`                               | 指定开发和构建时的 C++ 工程目录。默认使用 `native/mcp-server/`            |
| `MCP_SERVER_PATH`                                   | 单独运行 Python Agent 时可用此项指定本地 MCP 可执行文件的绝对路径         |
| `MCP_FILES_ROOT`                                    | 默认 `userData/mcp-files`，聊天文件工具仅操作该目录，读写单次最多 1 MiB   |
| `MCP_REMOTE_URL` / `MCP_REMOTE_TOKEN`               | 远程 Mini MCP 的完整 POST 地址与可选 Bearer 凭据                          |
| `SKILLS_DIR`                                        | 受信任技能说明目录，设置后替代内置目录。不要指向上传目录                  |
| `KNOWLEDGE_API_URL` / `KNOWLEDGE_API_TOKEN`         | 企业知识服务根地址及凭据。留空地址时使用本机向量库                        |
| `KNOWLEDGE_SERVICE_DIR` / `KNOWLEDGE_SERVICE_TOKEN` | 仅服务端需要，指定独立数据库目录和共享凭据                                |

示例服务只适合受信任的单工作区。生产部署前请核对 [企业接入待办](knowledge-and-services.md)。知识库原文、聊天记录和反思记忆为本地明文数据，需根据组织策略设置目录访问权限和磁盘保护。

## 4. 启动可选知识服务

### 终端 A · 从仓库根目录启动服务

示例使用 PowerShell 7。请使用独立、非空、不含空格的随机 ASCII 凭据，客户端使用同一份。以下命令仅监听本机，不会对外网开放。

```powershell
Set-Location python
$env:KNOWLEDGE_SERVICE_DIR = Join-Path $env:LOCALAPPDATA 'AgentKnowledgeService'
$env:KNOWLEDGE_SERVICE_TOKEN = Read-Host '知识服务访问凭据' -MaskInput
uv run --locked --group service uvicorn knowledge_service.app:create_app --factory --host 127.0.0.1 --port 8787 --workers 1
```

保持一个工作区只有一个服务进程。缓存保存在该进程内，重启会清空缓存，数据库文件仍保留。服务目录与客户端 `userData` 必须分开。多台客户端访问时可在服务器上部署该进程，通过企业的 HTTPS 反向代理提供服务。凭据持有者可以读取、替换和删除该工作区全部文档。

### 终端 B · 让客户端连接服务

```powershell
$env:KNOWLEDGE_API_URL = 'http://127.0.0.1:8787'
$env:KNOWLEDGE_API_TOKEN = Read-Host '同一份知识服务访问凭据' -MaskInput
$headers = @{ Authorization = "Bearer $env:KNOWLEDGE_API_TOKEN" }
Invoke-RestMethod -Uri "$env:KNOWLEDGE_API_URL/documents" -Headers $headers
npm run dev
```

1. 点击「知识库」，确认显示「企业服务」，再上传 [测试文档](sample-visitor-guide.md)。第二个客户端配置同一地址和凭据，点击「刷新」后应看到该文档。
2. 提问“青松馆访客需要提前几天预约？”，展开「执行过程」核对引用的文件。正常命中后回答应能提取 17 天。
3. 停止服务后刷新，界面应提示故障。为了防止误传，无法确认目标时上传按钮会禁用。重新启动服务即可恢复。切回本机模式时先退出客户端，在启动它的终端清除以下变量，再重启。

```powershell
Remove-Item Env:KNOWLEDGE_API_URL, Env:KNOWLEDGE_API_TOKEN -ErrorAction SilentlyContinue
npm run dev
```

### 接入远程工具

配置 `MCP_REMOTE_URL` 指向接收 `tools/list` 和 `tools/call` 的 HTTP POST 端点，可同时设置 `MCP_REMOTE_TOKEN`。协议格式见 [MCP 调用链](agent-to-mcp-server.md)。服务成功接入后，首次聊天的工具列表应出现远程的独有名称。重复名称优先保留内置 Skill 和本机工具。知识服务和远程 MCP 是独立端点。

## 5. 联调与验收

| 命令                            | 覆盖范围                                                                                                                     |
| ------------------------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| `npm run check`                 | ESLint 错误、主进程及渲染进程类型                                                                                            |
| `npm run test:main`             | 无需 Electron，验证旧会话恢复、历史截断、重复发送、生成取消、异常恢复和 Markdown 读取                                        |
| `npm run agent:check`           | Ruff、格式、Python 单元与跨进程测试                                                                                          |
| `npm run verify`                | 运行静态检查、主进程应用测试和 Python 测试                                                                                   |
| `npm run test:desktop`          | 构建后运行隐藏 Electron 窗口，模拟原生文件选择和 DeepSeek SSE，实际验证上传、去重、检索、删除、流式停止、`/clear` 和会话隔离 |
| `npm run example:electron`      | 单独打开 [Electron 教学窗口](../examples/electron/README.md)，观察主进程与 Worker 计算                                       |
| `npm run test:example:electron` | 隐藏示例窗口，自动验证系统信息、两种计算与定时推送                                                                           |
| `npm run mcp:cpp`               | 独立 TS 联调，自动查找已编译的 C++ 程序                                                                                      |
| `npm run bench`                 | 独立比较 TS 与 C++ stdio 性能                                                                                                |
| `npm run build`                 | 构建 Electron 的主进程、Preload 和页面到 `out`                                                                               |
| `npm run package:dir`           | 构建可运行的解包目录并验证发布资源                                                                                           |
| `npm run package:win`           | 在 Windows 构建 x64 NSIS 安装包并执行打包验收                                                                                |

测试时使用临时数据和本地模拟模型。仅在有实际凭据、明确允许上传业务数据的环境中做真实模型验收。

在 VS Code 中学习工作流时，可先在 `python/desktop_agent/workflow/nodes.py` 的 `ask` 和 `execute` 内打断点，再从「运行和调试」选择「Python Agent · 调试 LangGraph 工作流测试」并按 F5。该配置使用本工程的虚拟环境，在同一个 Python 进程里逐步运行图分支。若要查看跨进程通信，另读 `tests/test_process.py`，它会启动真实 Agent 子进程。

### 在同一个窗口调试 Electron 与 Python

1. 在仓库根目录执行 `npm run agent:sync`，让 uv 安装锁定的 `debugpy` 开发依赖。在 VS Code 启用 Python Debugger 扩展。若已有开发版占用 3100 端口，先退出该实例。
2. 在主进程的 `chat-handlers.ts` 和 Python 的 `ipc/stdio_server.py` 中 `Chat.model_validate(data)` 这一行下断点。选择「Electron 主进程 + Python Agent」并按 F5。需要同时调试渲染进程时，选「Debug All」。
3. 打开「知识库」或发送第一条消息。Electron 此时才启动 Python。Python 监听本机的 `127.0.0.1:5678`，等 VS Code 自动附加。看到「调用堆栈」中的「附加 Python Agent (debugpy)」后，发送问题即可命中聊天分支。需要检查 MCP 启动配置时，可以提前在 `tools/mcp/server_path.py` 的 `resolve_mcp_server()` 下断点。打开知识库即可触发，使用本地知识库时无需模型密钥。
4. 两端暂停时，可在「调用堆栈」选择对应的进程查看变量。通过 stdio 发送后，按 F5 继续 Electron，让 Python 处理请求，再看 Python 断点处的状态。修改主进程代码触发重启后，可停止本次联合调试并重新按 F5。

## 6. 交付和安装

1. 在目标平台执行打包命令。脚本完成 TypeScript 编译、主进程应用测试、原生编译、Python 测试、PyInstaller 目录打包与 electron-builder 装配。`scripts/verify-package.mjs` 会运行发布目录中的 Agent、扩展库、Skill 与 C++，模型服务使用本机模拟响应。
2. Windows 交付文件为 `dist/electron-learning-1.0.0-win-x64-setup.exe`。也可整目录复制 `dist/win-unpacked` 验证，不能只复制主 EXE。`resources/agent` 包含 Python 运行时，`resources/native` 包含 C++，`resources/skills` 放受信任 Markdown。桌面构建仅收录 `out/main`、`out/preload`、`out/renderer` 三个输出目录。本地密钥、独立示例、测试和可选 HTTP 服务不随包发布。
3. 安装后可用 `DEEPSEEK_API_KEY`，或在 Electron 的 `userData/config/app.config.local.json` 创建同结构配置。Windows 默认数据根目录通常在 `%APPDATA%` 下，具体名称由应用名决定。主进程启动时输出 `[Store] 会话文件路径`，它所在的目录就是 `userData`。
4. 更新前先完全退出客户端，备份 `chat-sessions.json`、`knowledge.json`、`knowledge.sqlite3` 及本地配置。首次使用新版本无需迁移旧会话和反思记忆。需要回退时保留备份，旧程序无法使用新增文档向量库。
5. 正式发布前配置代码签名并在干净的目标系统完成安装、升级和卸载验收。macOS 和 Linux 需各自在对应环境完成构建，特别检查 sqlite-vec 动态库加载、执行权限和签名。

## 7. 排障顺序

| 现象                        | 先检查                                                                          |
| --------------------------- | ------------------------------------------------------------------------------- |
| 知识库一直加载或 Agent 退出 | 执行 `npm run agent:sync` 和 `npm run agent:test`，检查解释器版本、用户目录权限 |
| 提示无法加载本地向量扩展    | 确认 Python SQLite 支持加载扩展，安装版包含 `sqlite_vec/vec0` 动态库            |
| 企业服务返回 401 或 409     | 对照访问凭据、大小写规范化后的文件名和文档 ID                                   |
| 没有找到 calculator         | 检查 `mcpCppExe` / `MCP_CPP_EXE` 或运行 `npm run native:build`，完全退出后重启  |
| 没看见调用贷款工具          | 展开执行过程，确认模型已激活技能并提供本金、年利率和年限                        |
| 上传成功但未检索到          | 确认当前模式、文档名称、原文关键词。离线词频向量对同义改写能力有限              |
| 关闭服务后仅聊天可用        | 查看执行步骤中的检索失败提示，恢复企业服务或显式切回本机                        |
| 构建时原生文件被占用        | 退出使用该目录的客户端，重新执行构建                                            |
