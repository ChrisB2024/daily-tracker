from typing import Literal

from pydantic import BaseModel


class LoginRequest(BaseModel):
    destination: Literal["today", "week_graph"] = "today"


class LoginResponse(BaseModel):
    authorization_url: str


class SessionRead(BaseModel):
    csrf_token: str
