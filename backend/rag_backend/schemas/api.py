from typing import Literal

from pydantic import BaseModel, EmailStr, Field


class GoogleCredential(BaseModel):
    credential: str


class Credentials(BaseModel):
    email: EmailStr
    password: str


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: dict


class WorkspaceInput(BaseModel):
    name: str
    description: str = ""


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class DocumentRetrievalInput(BaseModel):
    question: str
    history: list[ChatMessage] = Field(default_factory=list)
