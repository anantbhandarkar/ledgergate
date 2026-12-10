"""Bearer-token auth for the learning project.

LEDGERGATE_TOKENS maps a token to {"actor": "...", "user_ref": "..."}.
The actor and the user it is bound to come ONLY from the token, never from the body.
"""

from __future__ import annotations

import json
import os

from fastapi import Header, HTTPException

from ledgergate.payments import Actor


def _tokens() -> dict:
    return json.loads(os.environ.get("LEDGERGATE_TOKENS", "{}"))


def current_actor(authorization: str = Header(default="")) -> Actor:
    scheme, _, token = authorization.partition(" ")
    info = _tokens().get(token) if scheme.lower() == "bearer" else None
    if not info:
        raise HTTPException(401, "unknown token")
    return Actor(info["actor"], info.get("user_ref"))
