"""Who may open which page and do which action: one map, served to the web app and checked by the tests.

The web app's sidebar (``frontend/src/App.tsx`` ROUTES) and the API's role checks (``Anyone``, ``Manager``,
``Admin`` in ``main.py``) must agree with this map; ``tests/test_rolemap.py`` fails when they do not.
What a role sees *inside* a page is decided per document by ``access.py`` (summarised under ``visibility``).
"""

from __future__ import annotations

from typing import Any, Dict, List

from .security import ROLE_LABELS

ALL = ("admin", "manager", "mentor", "founder")
STAFF = ("manager", "admin")
ADMIN = ("admin",)

# key, path in the web app, label, roles that open it, the API call that loads it (None: no page-level call)
PAGES: List[Dict[str, Any]] = [
    {"key": "dashboard", "path": "/dashboard", "label": "Dashboard", "roles": ALL, "api": "/api/dashboard"},
    {"key": "ask", "path": "/ask", "label": "Ask Echo", "roles": ALL, "api": "/api/conversations"},
    {"key": "library", "path": "/library", "label": "Knowledge Library", "roles": ALL, "api": "/api/documents"},
    {"key": "wiki", "path": "/wiki", "label": "Wiki", "roles": ALL, "api": "/api/wiki"},
    {"key": "faq", "path": "/faq", "label": "FAQ", "roles": ALL, "api": "/api/faqs"},
    {"key": "discover", "path": "/discover", "label": "Forgotten Knowledge", "roles": ALL, "api": "/api/discoveries"},
    {"key": "cemetery", "path": "/cemetery", "label": "Knowledge Cemetery", "roles": ALL, "api": "/api/cemetery"},
    {"key": "timeline", "path": "/timeline", "label": "Decision Timeline", "roles": ALL, "api": "/api/memory/timeline"},
    {"key": "memorymap", "path": "/map", "label": "Memory Map", "roles": ALL, "api": "/api/memory/map"},
    {"key": "radar", "path": "/radar", "label": "Draft Radar", "roles": ALL, "api": None},
    {"key": "review", "path": "/review", "label": "Review Inbox", "roles": STAFF, "api": "/api/review"},
    {"key": "tasks", "path": "/tasks", "label": "Task Queue", "roles": STAFF, "api": "/api/tasks"},
    {"key": "engines", "path": "/admin/engines", "label": "Engines", "roles": ADMIN, "api": "/api/admin/engines"},
    {"key": "experiments", "path": "/admin/experiments", "label": "Experiments", "roles": ADMIN,
     "api": "/api/admin/experiments"},
    {"key": "evaluation", "path": "/admin/evaluation", "label": "Evaluation", "roles": ADMIN,
     "api": "/api/admin/evaluations"},
    {"key": "users", "path": "/admin/users", "label": "Users & Access", "roles": ADMIN, "api": "/api/admin/users"},
    {"key": "settings", "path": "/admin/settings", "label": "Settings", "roles": ADMIN, "api": "/api/admin/settings"},
    {"key": "audit", "path": "/admin/audit", "label": "Audit Log", "roles": ADMIN, "api": "/api/admin/audit"},
    {"key": "profile", "path": "/profile", "label": "Profile", "roles": ALL, "api": "/api/profile"},
]

# What each role may do, with the condition the API checks (see pipeline.check_upload_rights,
# access.can_edit_document, and the Manager / Admin dependencies in main.py).
ACTIONS: List[Dict[str, Any]] = [
    {"key": "upload", "label": "Add a document", "roles": {
        "admin": "any startup or the hub", "manager": "any startup or the hub",
        "mentor": "assigned startups or the hub", "founder": "own startup only"}},
    {"key": "edit_document", "label": "Change visibility, reprocess or delete a document", "roles": {
        "manager": "any document", "admin": "own uploads", "mentor": "own uploads", "founder": "own uploads"}},
    {"key": "ask", "label": "Ask Echo and search", "roles": {r: "within what the role sees" for r in ALL}},
    {"key": "review", "label": "Confirm or reject Review Inbox proposals", "roles": {r: "yes" for r in STAFF}},
    {"key": "users", "label": "Add users, change roles, disable accounts", "roles": {
        "admin": "yes (demo accounts listed on the sign-in page are protected)"}},
    {"key": "settings", "label": "Change settings and engines", "roles": {"admin": "yes"}},
    {"key": "audit", "label": "Read and export the audit log", "roles": {"admin": "yes"}},
]

# What a role sees inside the pages (decided in the database query, access.py).
VISIBILITY: Dict[str, str] = {
    "admin": "Every document.",
    "manager": "Every document.",
    "mentor": "Programme documents, shared documents of assigned startups and of the hub, own private uploads.",
    "founder": "Programme documents, shared documents of their own startup, own private uploads.",
}


def role_map() -> Dict[str, Any]:
    return {"roles": ROLE_LABELS,
            "pages": [{**p, "roles": list(p["roles"])} for p in PAGES],
            "actions": ACTIONS, "visibility": VISIBILITY}


def pages_for(role: str) -> List[str]:
    return [p["key"] for p in PAGES if role in p["roles"]]
