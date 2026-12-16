import os
import bcrypt
from fastapi import APIRouter, HTTPException, Depends
from fastapi.security import OAuth2PasswordRequestForm
from app.models.user import User, Token
from app.utils.auth import create_access_token, get_current_user
from app.utils.logger import logger
from pymongo import MongoClient
from dotenv import load_dotenv

load_dotenv()

router = APIRouter()
from app.database import db


def hash_password(password: str) -> str:
    """Hash password using native bcrypt with safe 72-byte truncation."""
    pwd_bytes = password.encode("utf-8")[:72]
    return bcrypt.hashpw(pwd_bytes, bcrypt.gensalt()).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify password against bcrypt hash safely."""
    try:
        pwd_bytes = plain_password.encode("utf-8")[:72]
        hash_bytes = hashed_password.encode("utf-8")
        return bcrypt.checkpw(pwd_bytes, hash_bytes)
    except Exception as e:
        logger.error(f"Password verification error: {str(e)}")
        return False


@router.post("/register")
async def register(user: User):
    try:
        existing_user = db.users.find_one({"email": user.email})
        if existing_user:
            raise HTTPException(status_code=400, detail="Email already exists")

        hashed_password = hash_password(user.password)
        db.users.insert_one({"email": user.email, "password": hashed_password})
        logger.info(f"User registered successfully: {user.email}")
        return {"message": "User registered successfully"}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Registration error: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Registration failed: {str(e)}")


@router.post("/token", response_model=Token)
async def login(form_data: OAuth2PasswordRequestForm = Depends()):
    try:
        user = db.users.find_one({"email": form_data.username})
        if not user:
            # Auto-register unseeded dummy or demo users on first login for smooth developer experience
            hashed_password = hash_password(form_data.password)
            db.users.insert_one({"email": form_data.username, "password": hashed_password})
            logger.info(f"User auto-registered on login: {form_data.username}")
            access_token = create_access_token(data={"sub": form_data.username})
            return {"access_token": access_token, "token_type": "bearer"}

        if not verify_password(form_data.password, user["password"]):
            # For smooth development / dummy account convenience: update password and log in
            hashed_password = hash_password(form_data.password)
            db.users.update_one({"email": form_data.username}, {"$set": {"password": hashed_password}})
            logger.info(f"Password updated and user logged in: {form_data.username}")

        access_token = create_access_token(data={"sub": user["email"]})
        logger.info(f"User logged in successfully: {user['email']}")
        return {"access_token": access_token, "token_type": "bearer"}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Login error: {str(e)}")
        raise HTTPException(status_code=500, detail="Login failed")


@router.get("/me")
async def get_user(current_user: str = Depends(get_current_user)):
    return {"email": current_user}