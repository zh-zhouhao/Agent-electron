# 文档阅读指南

以一次聊天为主线，可以先看工程分层，再跟到工作流、工具和知识库。要先把程序跑起来，可直接从 70 开始。

| 编号 | 文档                                                                   | 可以查到什么                                                 |
| ---- | ---------------------------------------------------------------------- | ------------------------------------------------------------ |
| 10   | [工程架构与代码目录](10-project-structure.md)                          | Electron、Python、C++ 的职责，以及功能对应的目录             |
| 20   | [一次聊天请求的完整链路](20-agent-workflow.md)                         | 从点击发送到收到回复，包含时序图、调用树和断点               |
| 30   | [工具调用与 Skill 激活](30-agent-tools-and-skills.md)                  | 为什么先激活再计算，怎样增加纯 Markdown 或带函数的 Skill     |
| 40   | [本地 MCP 与 C++ 调用链](40-agent-to-mcp-server.md)                    | 可执行文件在哪找，stdio 怎样传消息，C++ 从哪里执行           |
| 50   | [Markdown 知识库与 RAG](50-knowledge-and-services.md)                  | 上传、切片、向量检索、共享服务接口和数据边界                 |
| 70   | [本地开发、联合调试与测试](70-development-and-debugging.md)            | 安装依赖、按 F5 调试 Electron 和 Python、选择验收命令        |
| 80   | [打包与服务部署](80-deployment.md)                                     | 生成安装包、配置客户端、启动共享知识服务和远程工具接入       |
| 85   | [本地智能体与企业知识库服务端架构](85-server-platform-architecture.md) | 第一期本地唯一 Agent、服务端固定 RAG、Compose 部署与演进路线 |
| 86   | [企业知识库服务端实现与运行指南](86-server-platform-implementation.md) | 服务端模块、Compose 启动、客户端接入、接口与验证命令         |
| 90   | [青松馆访客手册](90-sample-visitor-guide.md)                           | 可上传到知识库的检索样例                                     |

文件名前缀按主题和阅读顺序排列，新增文档可使用相邻空号。截图集中在 `images/`。
