from pydantic import BaseModel


class LanguageResponse(BaseModel):
    code: str
    name: str
    native_name: str

    class Config:
        from_attributes = True
