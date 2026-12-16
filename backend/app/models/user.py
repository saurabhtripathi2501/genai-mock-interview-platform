from pydantic import BaseModel, Field

# Safely import EmailStr if email-validator is installed; otherwise fallback to str
try:
    import email_validator
    from pydantic import EmailStr
except ImportError:
    EmailStr = str

class User(BaseModel):
    email: EmailStr
    password: str

class Token(BaseModel):
    access_token: str
    token_type: str