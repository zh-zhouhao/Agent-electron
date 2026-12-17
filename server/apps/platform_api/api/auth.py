"""第一期 Bearer Token 鉴权。"""

from __future__ import annotations

import secrets
from dataclasses import dataclass

from fastapi import HTTPException, Request


@dataclass(frozen=True, slots=True)
class Principal:
    user_id: str


def require_principal(request: Request) -> Principal:
    settings = request.app.state.services.settings
    expected = settings.service_token.strip()
    scheme, _, credential = request.headers.get("authorization", "").partition(" ")
    if (
        not expected
        or scheme.casefold() != "bearer"
        or not secrets.compare_digest(credential.encode("utf-8"), expected.encode("utf-8"))
    ):
        raise HTTPException(
            status_code=401,
            detail="需要有效的服务访问凭据。",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return Principal(user_id=settings.default_user_id)
