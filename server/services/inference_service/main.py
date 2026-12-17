"""显式启动入口，读取环境变量并执行 uvicorn。"""

import uvicorn

from packages.platform_infra.logging import configure_logging

from .app import create_app
from .config import InferenceSettings


def main() -> None:
    configure_logging("inference-service")
    settings = InferenceSettings()
    uvicorn.run(create_app(settings), host="0.0.0.0", port=8002, log_level="info")


if __name__ == "__main__":
    main()
