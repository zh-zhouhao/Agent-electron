# 打包与服务部署

| 想部署什么 | 从哪里开始                                       |
| ---------- | ------------------------------------------------ |
| 桌面客户端 | 在目标平台生成安装包，再配置模型凭据             |
| 共享知识库 | 单独运行 FastAPI 服务，客户端配置服务地址和凭据  |
| 远程工具   | 提供独立的 MCP HTTP 端点，客户端配置远程工具地址 |

## 打包与安装

完成本地开发准备后，在 Windows 的仓库根目录执行以下命令。构建会检查 TypeScript 和 Python、编译 C++、用 PyInstaller 打包 Agent，经 Electron Builder 生成安装包，并在解包目录实际验证 Python、向量库、Skill 和 C++。 [开发构建准备](70-development-and-debugging.md#启动开发版) · [打包验证脚本](../scripts/verify-package.mjs)

```powershell
npm run package:win
```

| 产物                                                         | 用途                                                 |
| ------------------------------------------------------------ | ---------------------------------------------------- |
| `dist/electron-learning-1.0.0-win-x64-setup.exe`             | Windows x64 NSIS 安装包                              |
| `dist/win-unpacked/`                                         | 可整目录复制验证。主程序与 `resources/` 需要一起保留 |
| `resources/agent/`、`resources/native/`、`resources/skills/` | 随包分发的 Python Agent、C++ 工具和内置 Skill        |

客户端安装后自带上述运行资源。应用代码位于 `out/main`、`out/preload`、`out/renderer`。示例、测试、本地配置和独立知识服务由开发环境或服务端维护。只生成解包目录可以用 `npm run package:dir`。macOS 和 Linux 分别在目标环境运行 `npm run package:mac` 和 `npm run package:linux`，验收 sqlite-vec 动态库、执行权限和签名。

安装后可在 `userData/config/app.config.local.json` 填写模型配置。Windows 的 `userData` 一般位于 `%APPDATA%`，具体路径以主进程输出的 `[Store] 会话文件路径` 所在目录为准。升级前退出客户端，按数据表备份会话、反思记忆、向量库和本地配置。正式发布前完成签名以及安装、升级、卸载验证。 [数据文件](50-knowledge-and-services.md#数据保存与共享范围)

## 客户端配置

启动 Electron 前设置环境变量。模型密钥优先读取 `DEEPSEEK_API_KEY`，其次读取本地配置的 `deepseekApiKey`。

| 配置项                                     | 用途与默认值                                                                                 |
| ------------------------------------------ | -------------------------------------------------------------------------------------------- |
| `DEEPSEEK_BASE_URL`                        | 模型 API 根地址，默认 `https://api.deepseek.com`，SDK 添加 `/chat/completions`               |
| `DEEPSEEK_MODEL`                           | 默认 `deepseek-flash`。接入兼容服务时需支持流式函数调用与 DeepSeek 的非思考请求              |
| `AGENT_REFLECTION`                         | 默认开启，设为 `false` 或 `0` 可跳过工具结果反思                                             |
| `MCP_CPP_EXE`、`mcpCppExe`                 | 覆盖本地 C++ 可执行文件位置，优先级见 [MCP 路径](40-agent-to-mcp-server.md#c-程序从哪里启动) |
| `MCP_CPP_PROJECT_DIR`                      | 覆盖开发构建和查找的 C++ 工程目录                                                            |
| `MCP_SERVER_PATH`                          | 独立启动 Python 时可用绝对路径指定本地 MCP 程序                                              |
| `MCP_FILES_ROOT`                           | 本地工具的文件工作目录，默认为 `userData/mcp-files`，单次文件读写上限 1 MiB                  |
| `SKILLS_DIR`                               | 受信任的 Markdown Skill 目录，可覆盖内置技能目录                                             |
| `KNOWLEDGE_API_URL`、`KNOWLEDGE_API_TOKEN` | 共享知识服务的根地址与凭据。地址留空时使用本机知识库                                         |
| `KNOWLEDGE_WORKSPACE_ID`                   | 企业知识库工作空间标识。设置后启用新版 `/v1` 平台协议，留空时使用旧版单工作区参考服务        |
| `MCP_REMOTE_URL`、`MCP_REMOTE_TOKEN`       | 远程工具的完整 POST 地址与可选 Bearer 凭据                                                   |

以上配置也可以写入 `config/app.config.local.json` 的 `knowledgeApiUrl`、`knowledgeApiToken`、`knowledgeWorkspaceId` 字段，启动 Electron 时自动注入本地 Agent；同名环境变量优先级更高。执行 `npm run dev:full` 会自动启动 Docker Desktop、服务端、Attu 和 Electron。

设置远端地址前，确认服务是可信的，并根据组织要求设置本地数据目录的访问权限。 [哪些数据会被发送](50-knowledge-and-services.md#数据保存与共享范围)

## 共享知识服务

第一期企业知识库平台位于 `server/`，提供 PostgreSQL 元数据、MinIO 对象存储、Milvus 混合检索、Celery 导入 Worker 和必需的 `inference-service`。完整启动步骤、客户端配置和验证命令见 [企业知识库服务端实现与运行指南](86-server-platform-implementation.md)。 [服务端架构设计](85-server-platform-architecture.md)

本机单工作区演示仍可使用下方 `agent/knowledge_service` 参考服务。旧版服务面向受信任的单工作区，凭据持有者可读取、替换和删除该工作区文档。服务目录与客户端 `userData` 分开。多台客户端使用时，可将服务部署到服务器，通过企业 HTTPS 反向代理提供访问。 [接口契约与企业接入待办](50-knowledge-and-services.md#共享知识服务-http-契约)

### 终端 A · 启动服务

使用 PowerShell 7，从仓库根目录执行。选择一个独立、非空、不含空格的随机 ASCII 凭据。示例仅监听本机。

```powershell
Set-Location agent
$env:KNOWLEDGE_SERVICE_DIR = Join-Path $env:LOCALAPPDATA 'AgentKnowledgeService'
$env:KNOWLEDGE_SERVICE_TOKEN = Read-Host '知识服务访问凭据' -MaskInput
uv run --locked --group service uvicorn knowledge_service.app:create_app --factory --host 127.0.0.1 --port 8787 --workers 1
```

### 终端 B · 连接客户端

在仓库根目录输入与服务端相同的凭据。先验证列表接口，再启动开发版。

```powershell
$env:KNOWLEDGE_API_URL = 'http://127.0.0.1:8787'
$env:KNOWLEDGE_API_TOKEN = Read-Host '同一份知识服务访问凭据' -MaskInput
$headers = @{ Authorization = "Bearer $env:KNOWLEDGE_API_TOKEN" }
Invoke-RestMethod -Uri "$env:KNOWLEDGE_API_URL/documents" -Headers $headers
npm run dev
```

1. 打开「知识库」，确认模式显示「企业服务」，上传访客手册。第二个客户端使用同一地址和凭据，刷新后应看到同一文档。 [测试文档](90-sample-visitor-guide.md)
2. 提问「青松馆访客需要提前几天预约？」，检查「执行过程」中的文档来源以及答复是否引用手册的 17 天。
3. 停止服务后刷新，界面应提示故障，并在无法确认目标时禁用上传。恢复服务后重新刷新。

要切回本机模式，退出客户端，在启动它的终端清除知识服务配置，再重启。

```powershell
Remove-Item Env:KNOWLEDGE_API_URL, Env:KNOWLEDGE_API_TOKEN -ErrorAction SilentlyContinue
npm run dev
```

## 远程 MCP 接入

将 `MCP_REMOTE_URL` 指向实现工具协议的 HTTP POST 端点，需要鉴权时设置 `MCP_REMOTE_TOKEN`。重启客户端，发起一次聊天，在「执行过程」核对远程工具是否出现在发现结果中。重名的工具由 Agent 优先保留内置 Skill 或本机工具。 [当前支持的 MCP 协议](40-agent-to-mcp-server.md#缓存取消和远程工具)

## 排障

| 现象                      | 先检查                                                                                                                               |
| ------------------------- | ------------------------------------------------------------------------------------------------------------------------------------ |
| 安装版未发现 `calculator` | 确认安装目录中的 `resources/native` 有对应程序，再看执行过程中的 MCP 错误。 [路径与发现](40-agent-to-mcp-server.md#c-程序从哪里启动) |
| 提示无法加载本地向量扩展  | 检查与目标平台匹配的 sqlite-vec 动态库，以及安装目录是否完整                                                                         |
| 知识服务返回 401 或 409   | 对照访问凭据、文件名规范化规则与文档 ID。 [HTTP 契约](50-knowledge-and-services.md#共享知识服务-http-契约)                           |
| 上传成功但没检索到        | 核对本机或远程模式，用手册的原文关键词验证。 [检索算法](50-knowledge-and-services.md#文档如何进入向量索引)                           |
| 打包时提示原生文件被占用  | 退出正在使用构建目录或解包产物的客户端，再执行打包                                                                                   |
