"""Electron 与 Python 之间的 v1 请求契约。所有消息均为单行 UTF-8 JSON。"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    v: Literal[1]
    requestId: str = Field(min_length=1, max_length=128)
    command: Literal["chat", "knowledge.import", "knowledge.list", "knowledge.delete", "cancel"]
    payload: dict = Field(default_factory=dict)


class HistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class Chat(BaseModel):
    message: str = Field(min_length=1, max_length=32768)
    history: list[HistoryMessage] = Field(default_factory=list, max_length=20)


class Document(BaseModel):
    name: str
    text: str | None = None
    contentBase64: str | None = None
    contentType: str | None = None

    @model_validator(mode="after")
    def validate_payload(self) -> "Document":
        if (self.text is None) == (self.contentBase64 is None):
            raise ValueError("文档必须且只能提供 text 或 contentBase64 之一")
        return self


class DeleteDocument(BaseModel):
    id: str
