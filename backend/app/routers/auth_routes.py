"""Login for the cloud version (AUTH_MODE=login). See auth.py."""
import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..auth import User, auth_mode, check_login, current_user, make_token

router = APIRouter(prefix="/api/auth", tags=["Login"])


class LoginIn(BaseModel):
    username: str
    password: str


class MeOut(BaseModel):
    mode: str  # "dev" or "login"
    name: str
    role: str  # SOURCING_MANAGER, HIRING_MANAGER, CONTRACT_MANAGER or VIEWER


class LoginOut(MeOut):
    token: str


@router.get("/me", response_model=MeOut)
def me(user: User = Depends(current_user)):
    """Who the server thinks you are. The frontend uses it to show the login or the role switch."""
    return MeOut(mode=auth_mode(), name=user.name, role=user.role)


@router.post("/login", response_model=LoginOut)
def login(body: LoginIn):
    if auth_mode() != "login":
        raise HTTPException(status_code=400, detail="Login is switched off (AUTH_MODE is not 'login')")
    user = check_login(body.username, body.password)
    if user is None:
        time.sleep(0.5)  # slows down guessing
        raise HTTPException(status_code=401, detail="Wrong user name or password")
    return LoginOut(mode="login", name=user.name, role=user.role, token=make_token(user))
