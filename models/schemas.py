from pydantic import BaseModel, EmailStr
from typing import List


class StandardResponse(BaseModel):
    ok: bool
    message: str


class TnFileListItem(BaseModel):
    title: str
    file_name: str
    user: str
    description: str
    file_link: str


class TnFileListResponse(StandardResponse):
    data: List[TnFileListItem] = []


class EmailRequest(BaseModel):
    email: EmailStr


class SignupRequest(BaseModel):
    email: EmailStr
    code: str
    name: str


class LoginRequest(BaseModel):
    email: EmailStr
    code: str



