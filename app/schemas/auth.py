from pydantic import BaseModel, ConfigDict, EmailStr, Field


class HRLoginRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    username: str = Field(min_length=1, max_length=150)
    password: str = Field(min_length=1)


class TokenPairResponse(BaseModel):
    access: str
    refresh: str


class TokenRefreshRequest(BaseModel):
    refresh: str = Field(min_length=1)


class TokenRefreshResponse(BaseModel):
    access: str


class HRProfileResponse(BaseModel):
    id: int
    username: str
    first_name: str
    last_name: str
    email: EmailStr | str
    profile_picture: str | None = None


class HRProfileUpdateResponse(HRProfileResponse):
    message: str


class HRChangePasswordRequest(BaseModel):
    old_password: str = Field(min_length=1)
    new_password: str = Field(min_length=1)
