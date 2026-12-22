"""Who is calling and what may they do.

Two modes, set with the environment variable AUTH_MODE:

* dev (default, used for local work and the tests): the frontend sends the headers X-User-Role and X-User-Name.
  This is NOT security, anybody can send any role.
* login (use this in the cloud): people log in with a user name and password (POST /api/auth/login) and send the
  signed token they get as "Authorization: Bearer <token>". The headers X-User-Role and X-User-Name are ignored.
  - Users come from APP_USERS, for example  "abbasi:Pw1:SOURCING_MANAGER;ben:Pw2:HIRING_MANAGER".
  - The token is signed with SECRET_KEY and valid for 12 hours.
  - Without a token nothing can be read (401): everybody logs in first. The guest user (role VIEWER, for example
    "guest:Pw3:VIEWER") may read the role catalogue and the list of requests (without suppliers and rates) and change nothing.
  - Groups 1 and 3 can create requests with the header X-API-Key if INTAKE_API_KEY is set (role HIRING_MANAGER).
"""
import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException

SOURCING_MANAGER = "SOURCING_MANAGER"
HIRING_MANAGER = "HIRING_MANAGER"
CONTRACT_MANAGER = "CONTRACT_MANAGER"
VIEWER = "VIEWER"
LOGIN_ROLES = {SOURCING_MANAGER, HIRING_MANAGER, CONTRACT_MANAGER, VIEWER}
VALID_ROLES = LOGIN_ROLES
TOKEN_SECONDS = 12 * 3600

_fallback_secret = secrets.token_hex(32)  # only used if SECRET_KEY is missing: tokens then end with every restart


@dataclass
class User:
    name: str
    role: str
    api_key: bool = False  # True when the caller is another group with an X-API-Key (not a person who logged in)


def auth_mode() -> str:
    return "login" if os.getenv("AUTH_MODE", "dev").lower() == "login" else "dev"


def _secret() -> bytes:
    return (os.getenv("SECRET_KEY") or _fallback_secret).encode()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def make_token(user: User, now: float | None = None) -> str:
    payload = _b64(json.dumps({"n": user.name, "r": user.role, "e": int((now or time.time()) + TOKEN_SECONDS)}).encode())
    signature = _b64(hmac.new(_secret(), payload.encode(), hashlib.sha256).digest())
    return f"{payload}.{signature}"


def read_token(token: str, now: float | None = None) -> User | None:
    try:
        payload, signature = token.split(".", 1)
        expected = _b64(hmac.new(_secret(), payload.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(signature, expected):
            return None
        data = json.loads(_unb64(payload))
        if data["e"] < (now or time.time()) or data["r"] not in LOGIN_ROLES:
            return None
        return User(name=str(data["n"]), role=data["r"])
    except (ValueError, KeyError, TypeError):
        return None


def configured_users() -> dict[str, tuple[str, str]]:
    """APP_USERS = 'name:password:ROLE;name2:password2:ROLE2' -> {name: (password, role)}. Bad entries are skipped."""
    users: dict[str, tuple[str, str]] = {}
    for entry in os.getenv("APP_USERS", "").split(";"):
        entry = entry.strip()
        if not entry or entry.count(":") < 2:
            continue
        name, rest = entry.split(":", 1)
        password, role = rest.rsplit(":", 1)
        name, role = name.strip(), role.strip().upper()
        if name and password and role in LOGIN_ROLES:
            users[name.lower()] = (password, role)
    return users


def check_login(username: str, password: str) -> User | None:
    users = configured_users()
    entry = users.get(username.strip().lower())
    # Compare even when the user is unknown, so the time does not tell whether the name exists.
    expected_password, role = entry if entry else ("x" * 8, "")
    ok = hmac.compare_digest(password.encode(), expected_password.encode())
    if entry and ok:
        return User(name=username.strip(), role=role)
    return None


READER = "READER"  # only for API keys: reads everything (also suppliers, rates, audit trail, events), changes nothing
OFFER_INTAKE = "OFFER_INTAKE"  # only for API keys: Group 7 sends offers (US-08), reads nothing else
EVENT_READER = "EVENT_READER"  # only for API keys (Groups 2, 3, 4): reads only the events sent to its own group (US-11)
API_KEY_ROLES = {HIRING_MANAGER, READER, OFFER_INTAKE, EVENT_READER}


def api_key_owner(candidate: str) -> User | None:
    """The group that owns this API key. `API_KEYS` holds one key per group: `name:key` or `name:key:ROLE`, entries
    separated by `;`, for example `group1:key1;group3:key3;group5:key5:READER`. Without a role the key is a
    HIRING_MANAGER (may create requests and read). READER may only read (no requests, no catalogue changes).
    OFFER_INTAKE (Group 7) may only send offers (POST /api/offers).
    The audit trail shows the name. The old single `INTAKE_API_KEY` still works as user `intake-api`."""
    found: User | None = None
    entries = [pair.strip().split(":") for pair in os.getenv("API_KEYS", "").split(";") if pair.count(":") >= 1]
    entries.append(["intake-api", os.getenv("INTAKE_API_KEY", "")])
    for parts in entries:
        name, key = parts[0].strip(), parts[1].strip()
        role = parts[2].strip().upper() if len(parts) > 2 and parts[2].strip() else HIRING_MANAGER
        if role not in API_KEY_ROLES:
            continue  # an unknown role never gives access
        # compare every key, so the time does not show which one matched
        if key and hmac.compare_digest(candidate.encode(), key.encode()) and found is None:
            found = User(name=name, role=role, api_key=True)
    return found


def current_user(
    x_user_role: str = Header(default="HIRING_MANAGER"),
    x_user_name: str = Header(default="anonymous"),
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None),
) -> User:
    if auth_mode() == "dev":
        if x_user_role not in VALID_ROLES:
            raise HTTPException(status_code=401, detail="Unknown user role")
        return User(name=x_user_name, role=x_user_role)

    if authorization and authorization.lower().startswith("bearer "):
        user = read_token(authorization[7:].strip())
        if user is None:
            raise HTTPException(status_code=401, detail="Your login has expired or is not valid. Please log in again")
        return user
    if x_api_key:
        owner = api_key_owner(x_api_key)
        if owner:
            return owner
    raise HTTPException(status_code=401, detail="Please log in")


def require_sourcing_manager(user: User = Depends(current_user)) -> User:
    if user.role != SOURCING_MANAGER:
        raise HTTPException(status_code=403, detail="Only a Sourcing Manager can change the role catalogue")
    return user


def require_audit_reader(user: User = Depends(current_user)) -> User:
    """The audit trail is for the Sourcing Manager and for the read-only API key of another group (role READER)."""
    if user.role not in (SOURCING_MANAGER, READER):
        raise HTTPException(status_code=403, detail="Only a Sourcing Manager or a read-only key can read the audit trail")
    return user


def require_staff(user: User = Depends(current_user)) -> User:
    """Guests (the other groups) must not see suppliers, contracts, maximum daily rates or the events with them."""
    if user.role in (VIEWER, OFFER_INTAKE, EVENT_READER):
        raise HTTPException(status_code=403, detail="Not available for guests")
    return user


def require_event_access(user: User = Depends(current_user)) -> User:
    """GET /api/events: staff, read-only keys and the keys with the role EVENT_READER (Groups 2, 3, 4). An EVENT_READER sees only
    the events that were sent to its own group, nothing else in the API."""
    if user.role in (VIEWER, OFFER_INTAKE):
        raise HTTPException(status_code=403, detail="Not available for guests")
    return user


def require_offer_intake(user: User = Depends(current_user)) -> User:
    """US-08: offers come in from Group 7 (key with role OFFER_INTAKE). The Sourcing Manager may also record one by hand."""
    if user.role not in (SOURCING_MANAGER, OFFER_INTAKE):
        raise HTTPException(status_code=403, detail="Only the Sourcing Manager or the offer key of Group 7 can send offers")
    return user


def require_hiring_manager(user: User = Depends(current_user)) -> User:
    """US-06: requests are created by the Hiring Manager. Groups 1 and 3 send theirs with this role until the
    authentication between our services is agreed (in login mode: with the X-API-Key header)."""
    if user.role != HIRING_MANAGER:
        raise HTTPException(status_code=403, detail="Only a Hiring Manager can create requests")
    return user


def require_selector(user: User = Depends(current_user)) -> User:
    """US-09: the Hiring Manager selects the expert. Only a person who logged in: an API key of another group (Groups 1 and 3
    have the role HIRING_MANAGER for creating requests) can never select."""
    if user.role != HIRING_MANAGER or user.api_key:
        raise HTTPException(status_code=403, detail="Only a Hiring Manager can select an offer")
    return user


def require_awarder(user: User = Depends(current_user)) -> User:
    """US-10: the Contract Manager awards the selected offer, rejects the others and creates the order. Only a person who
    logged in, never an API key of another group."""
    if user.role != CONTRACT_MANAGER or user.api_key:
        raise HTTPException(status_code=403, detail="Only a Contract Manager can award an offer")
    return user


def require_redeliver(user: User = Depends(current_user)) -> User:
    """US-11: send an event again after a failed webhook call. A Sourcing Manager or a Contract Manager (a person, no API key)."""
    if user.role not in (SOURCING_MANAGER, CONTRACT_MANAGER) or user.api_key:
        raise HTTPException(status_code=403, detail="Only a Sourcing Manager or a Contract Manager can send an event again")
    return user
