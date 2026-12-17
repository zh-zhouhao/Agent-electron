"""异步请求分发。读取下一行不等待聊天结束，从而可以随时收到 cancel。"""

import asyncio
import base64
import json
import logging
import sys
from pathlib import Path

from pydantic import ValidationError

from ..deepseek_model import ModelError
from ..knowledge import KnowledgeBase
from ..workflow.graph import Agent
from .protocol import Chat, DeleteDocument, Document, Request

logger = logging.getLogger(__name__)


def send(request_id: str, kind: str, data: object = None) -> None:
    """事件循环内串行写入，日志只能发送到 stderr。"""
    frame = {"v": 1, "requestId": request_id, "type": kind, "data": data}
    raw = json.dumps(frame, ensure_ascii=False, separators=(",", ":"))
    sys.stdout.buffer.write(raw.encode("utf-8") + b"\n")
    sys.stdout.buffer.flush()


class StdioServer:
    def __init__(self, data_dir: Path):
        self.knowledge = KnowledgeBase(data_dir)
        self.agent = Agent(self.knowledge)
        self.running: dict[str, asyncio.Task] = {}

    async def dispatch(self, request: Request) -> dict:
        """按命令校验业务数据。文档操作直接调用知识库，无需模型参与。"""
        data = request.payload
        match request.command:
            case "knowledge.list":
                return await self.knowledge.list_documents()
            case "knowledge.import":
                doc = Document.model_validate(data)
                if doc.contentBase64 is not None:
                    try:
                        raw = base64.b64decode(doc.contentBase64, validate=True)
                    except (ValueError, TypeError):
                        raise ValueError("文档内容编码无效，请重新选择文件。") from None
                    return await self.knowledge.import_bytes(
                        doc.name,
                        raw,
                        doc.contentType or "application/octet-stream",
                    )
                if doc.text is None:
                    raise ValueError("文档正文不能为空。")
                return await self.knowledge.import_document(doc.name, doc.text)
            case "knowledge.delete":
                doc_id = DeleteDocument.model_validate(data).id
                return await self.knowledge.delete_document(doc_id)
            case "chat":
                chat = Chat.model_validate(data)
                return await self.agent.run(
                    chat.message,
                    [message.model_dump() for message in chat.history],
                    lambda kind, text: send(request.requestId, kind, text),
                )
            case _:
                raise ValueError("不支持的 Agent 命令")

    async def _run(self, request: Request) -> None:
        """一次任务只返回一种终态。取消会中断 LangGraph 和正在等待的网络请求。"""
        key = request.requestId
        try:
            async with asyncio.timeout(330 if request.command == "chat" else 75):
                result = await self.dispatch(request)
            send(key, "done", result)
        except asyncio.CancelledError:
            send(key, "cancelled")
            raise
        except TimeoutError:
            send(key, "error", "执行超时，请稍后重试。")
        except ValidationError:
            send(key, "error", "参数格式有误，请检查请求内容，问题上限为 32768 字符。")
        except ModelError as error:
            send(key, "error", str(error))
        except ValueError as error:
            # 仅文档模块的校验错误可以直接提示。模型库异常可能含原始请求。
            send(
                key,
                "error",
                str(error) if request.command != "chat" else "模型配置或响应格式错误。",
            )
        except Exception as error:  # noqa: BLE001 - 进程边界保证异常不会悬挂请求
            logger.error("请求 %s 失败：%s", key, type(error).__name__)
            send(key, "error", "Agent 执行失败，请检查服务状态及配置。")

    def accept(self, line: bytes) -> None:
        # 1. 拒绝非法帧，日志不记录问题、文档、凭据或原始模型响应。
        try:
            request = Request.model_validate_json(line)
        except ValidationError:
            send("", "error", "请求格式或版本错误")
            return
        key = request.requestId
        # 2. 取消只作用于指定 ID。先登记回调，确保协程未开始就被取消也能清理。
        if request.command == "cancel":
            task = self.running.get(key)
            if task:
                task.cancel()
            return
        if key in self.running or len(self.running) >= 16:
            send(key, "error", "请求重复或 Agent 正忙。")
            return
        # 3. 后台执行具体任务，主循环立刻回到读取命令的状态。
        task = asyncio.create_task(self._run(request), name=key)
        self.running[key] = task
        task.add_done_callback(lambda _: self.running.pop(key, None))

    async def serve(self) -> None:
        """主进程关闭管道时取消全部请求，最后关闭模型和工具连接。"""
        try:
            while line := await asyncio.to_thread(sys.stdin.buffer.readline):
                self.accept(line)
        finally:
            outstanding = list(self.running.values())
            for task in outstanding:
                task.cancel()
            await asyncio.gather(*outstanding, return_exceptions=True)
            await self.agent.close()
