from pydantic import BaseModel, EmailStr, ConfigDict, Field
from datetime import datetime

class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)
    invite_code: str = Field(default="", max_length=256)

class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=72)

class UserOut(BaseModel):
    id: int
    name: str
    email: EmailStr
    model_config = ConfigDict(from_attributes=True)

class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    prompt: str = Field(min_length=1, max_length=3000)

class ProjectOut(BaseModel):
    id: int
    name: str
    prompt: str
    status: str
    generated_plan: str
    generated_code: str
    test_report: str
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)
