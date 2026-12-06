"""The role map is the single answer to "who opens what": the web app's sidebar and the API must agree with it."""

import os
import re

import pytest

from app import rolemap

APP_TSX = os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "src", "App.tsx")
GROUPS = {"STAFF": set(rolemap.STAFF), "ADMIN": set(rolemap.ADMIN), None: set(rolemap.ALL)}


def _web_routes():
    src = open(APP_TSX, encoding="utf-8").read()
    out = {}
    for line in src.splitlines():
        m = re.search(r'\{ path: "([^"]+)", key: "(\w+)"', line)
        if m:
            roles = re.search(r"roles: (STAFF|ADMIN)\b", line)
            out[m.group(2)] = (m.group(1), GROUPS[roles.group(1) if roles else None])
    return out


def test_sidebar_matches_the_role_map():
    web = _web_routes()
    ours = {p["key"]: (p["path"], set(p["roles"])) for p in rolemap.PAGES}
    assert web == ours


@pytest.mark.parametrize("page", [p for p in rolemap.PAGES if p["api"]], ids=lambda p: p["key"])
def test_api_enforces_the_role_map(client, admin, manager, mentor, founder, page):
    sessions = {"admin": admin, "manager": manager, "mentor": mentor, "founder": founder}
    for role, headers in sessions.items():
        status = client.get(page["api"], headers=headers).status_code
        if role in page["roles"]:
            assert status == 200, (page["key"], role, status)
        else:
            assert status == 403, (page["key"], role, status)


def test_map_is_served_with_the_callers_pages(client, founder, admin):
    m = client.get("/api/access/map", headers=founder).json()
    assert set(m["roles"]) == set(rolemap.ALL) and len(m["pages"]) == len(rolemap.PAGES)
    assert "review" not in m["mine"] and "library" in m["mine"]
    assert "users" in client.get("/api/access/map", headers=admin).json()["mine"]
    assert client.get("/api/access/map").status_code == 401
