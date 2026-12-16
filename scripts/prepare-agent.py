"""在当前平台收集 Python 解释器、LangChain 的延迟导入模块和 sqlite-vec 动态库。"""

from pathlib import Path

import PyInstaller.__main__

root = Path(__file__).resolve().parents[1]
source = root / "python"
staging = root / ".packaging"
work = staging / "pyinstaller"
work.mkdir(parents=True, exist_ok=True)

# 1. 产物与源码隔离。Electron 只分发 onedir 目录，开发环境和服务端程序不随包发布。
options = [
    "--onedir",
    "--noconfirm",
    "--noupx",
    "--log-level=WARN",
    "--name=desktop-agent",
    f"--paths={source}",
    f"--distpath={staging / 'agent'}",
    f"--workpath={work}",
    f"--specpath={work}",
    "--collect-all=sqlite_vec",
    "--exclude-module=pytest",
    "--exclude-module=fastapi",
    "--exclude-module=uvicorn",
]

# 2. 提供框架运行时需要的插件与版本元数据。只在构建时依赖 PyInstaller。
for package in (
    "langchain_core",
    "langchain_openai.chat_models",
    "langchain_deepseek",
    "langgraph",
):
    options.append(f"--collect-submodules={package}")
for package in (
    "langgraph",
    "langchain-deepseek",
    "langchain-core",
    "langchain-openai",
    "langsmith",
):
    options.append(f"--copy-metadata={package}")
PyInstaller.__main__.run([*options, str(source / "desktop_agent" / "__main__.py")])
