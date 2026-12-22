from pydantic import BaseModel, EmailStr


class StandardResponse(BaseModel):
    ok: bool
    message: str


class EmailRequest(BaseModel):
    email: EmailStr


class SignupRequest(BaseModel):
    email: EmailStr
    code: str
    name: str


class LoginRequest(BaseModel):
    email: EmailStr
    code: str
