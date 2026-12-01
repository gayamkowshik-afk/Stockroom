"""Login and "who am I" endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select

from ..deps import DB, CurrentUser
from ..models import User
from ..schemas import Token, UserOut
from ..security import create_access_token, dummy_hash, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/token", response_model=Token)
def login(form: Annotated[OAuth2PasswordRequestForm, Depends()], db: DB) -> Token:
    username = form.username.strip().lower()
    user = db.execute(select(User).where(User.username == username)).scalar_one_or_none()
    # Always run one bcrypt comparison, even for unknown usernames, so response time does not
    # reveal which usernames exist.
    password_ok = verify_password(form.password, user.hashed_password if user else dummy_hash())
    if user is None or not password_ok or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return Token(access_token=create_access_token(user.username))


@router.get("/me", response_model=UserOut)
def read_me(user: CurrentUser) -> User:
    return user
