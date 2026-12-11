#!/usr/bin/env python3
"""nx — work with Negentropix (negentropix.app) from the command line, Claude Code or Codex.

Auth: a personal API token (Negentropix → Settings → Integrations → API tokens).
  - NEGENTROPIX_TOKEN (environment) wins over everything.
  - macOS: kept in the Keychain (service "negentropix-api").
  - Windows / Linux: kept in a file only you can read
    (%APPDATA%\\negentropix\\token or ~/.config/negentropix/token).
NEGENTROPIX_URL overrides https://negentropix.app. The token is never printed.

    nx update                git pull this skill (run first in every session)
    nx login                 save a token: from the clipboard if it holds one, otherwise asks (hidden)
    nx logout                forget it on this computer
    nx me                    who am I, my tenants and roles
    nx context <tenant>      projects, open sprints and people of a tenant (JSON)
    nx list <tenant> [--sprint active|next|backlog|<name>] [--mine] [--open] [--type story|task|bug|feature]
    nx create <plan.json|-> [--dry-run]        work items: a story/feature with tasks, or loose tasks
    nx event <event.json|-> [--dry-run]        a calendar event with attendees
    nx events <tenant> [--from D] [--to D] [--search text]   calendar events (ids to edit)
    nx event-update <update.json|-> [--dry-run] change an event: time, details, attendees, links
    nx cases <tenant> [--open] [--mine] [--search text]   tickets
    nx case <number> [--tenant T]              a ticket: status, GCI and latest notes
    nx case-create <ticket.json|-> [--dry-run] a new ticket
    nx case-update <update.json|-> [--dry-run] a ticket's fields, GCI, status, devices, notes and annotations
    nx case-delete <number> [--tenant T] [--dry-run]   delete a ticket for good
    nx docs [vault|all] [--search text] [--content]    wiki pages and folders (vault = tenant or "shared")
    nx doc <id|path> [--vault V]               read a wiki page
    nx doc-create <page.json|-> [--dry-run]    a new wiki page or folder (folders created as needed)
    nx doc-update <change.json|-> [--dry-run]  rewrite, append to, rename or move a page
    nx doc-delete <id|path> [--vault V] [--dry-run]   delete a page or folder (and what's inside) for good

Only the standard library: runs with python3.8+ on macOS, Windows and Linux.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import shutil
import stat
import subprocess
import sys
import unicodedata
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone

BASE = os.environ.get("NEGENTROPIX_URL", "https://negentropix.app").rstrip("/")
SERVICE = "negentropix-api"
TYPES = {"feature", "story", "task", "bug"}
STATUSES = {"new", "committed", "inProgress", "done", "onHold"}
TYPE_LABEL = {"feature": "Feature", "story": "User Story", "task": "Task", "bug": "Bug"}
EVENT_KINDS = {"meeting", "maintenance", "followUp", "deadline", "reminder"}
CASE_STATUS = {"open": "Open", "inProgress": "In Progress", "waitingCustomer": "Waiting on Customer", "monitoring": "Monitoring", "onHold": "On Hold", "closed": "Closed"}
GCI_FIELDS = ("problemDescription", "currentStatus", "actionPlan")

# Windows consoles may not be UTF-8: never crash on an accent or an arrow.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:
        pass


class NxError(Exception):
    pass


# ------------------------------------------------------------------ token


def _token_file() -> str:
    if os.name == "nt":
        return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "negentropix", "token")
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "negentropix", "token")


def _use_keychain() -> bool:
    return sys.platform == "darwin" and shutil.which("security") is not None


def _stored_token() -> str | None:
    if _use_keychain():
        res = subprocess.run(["security", "find-generic-password", "-s", SERVICE, "-w"], capture_output=True, text=True)
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()
    try:
        with open(_token_file(), encoding="utf-8") as f:
            return f.read().strip() or None
    except OSError:
        return None


def _save_token(value: str) -> str:
    if _use_keychain():
        subprocess.run(["security", "add-generic-password", "-U", "-s", SERVICE, "-a", "default", "-l", "Negentropix API token", "-w", value], check=True, capture_output=True)
        return "the macOS Keychain"
    path = _token_file()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    # Created private (0600) before the token is written.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, stat.S_IRUSR | stat.S_IWUSR)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(value)
    return path


def _forget_token() -> None:
    if _use_keychain():
        subprocess.run(["security", "delete-generic-password", "-s", SERVICE], capture_output=True)
    try:
        os.remove(_token_file())
    except OSError:
        pass


def _clipboard() -> str:
    for cmd in (["pbpaste"], ["powershell", "-NoProfile", "-Command", "Get-Clipboard"], ["wl-paste", "-n"], ["xclip", "-selection", "clipboard", "-o"], ["xsel", "-b", "-o"]):
        if shutil.which(cmd[0]):
            try:
                out = subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout.strip()
            except Exception:
                continue
            if out:
                return out
    return ""


def token() -> str:
    value = os.environ.get("NEGENTROPIX_TOKEN") or _stored_token()
    if not value:
        raise NxError("No API token. Create one in Negentropix (Settings → Integrations → API tokens), copy it and run: python3 scripts/nx.py login")
    return value


# ------------------------------------------------------------------ http


def api(method: str, path: str, body=None, tok: str | None = None):
    data = json.dumps(body, default=str).encode() if body is not None else None
    req = urllib.request.Request(
        f"{BASE}/api{path}",
        data=data,
        method=method,
        headers={"Authorization": f"Bearer {tok or token()}", "Accept": "application/json", "Content-Type": "application/json", "User-Agent": "nx/2.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            text = res.read().decode()
            return json.loads(text) if text else None
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read().decode()).get("detail")
        except Exception:
            detail = e.reason
        if e.code == 401:
            raise NxError(f"401 {detail}. The token is wrong, expired or revoked: create a new one and run nx login") from None
        if e.code == 403:
            raise NxError(f"403 {detail}. Your role there doesn't allow this ({method} {path})") from None
        if e.code == 409:
            raise NxError(f"409 {detail}. Someone changed it at the same time: run the command again") from None
        raise NxError(f"{e.code} {detail} ({method} {path})") from None
    except urllib.error.URLError as e:
        raise NxError(f"Could not reach {BASE}: {e.reason}") from None


# ------------------------------------------------------------------ helpers


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def new_id(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex[:14]}"


def entry(author: str, text: str, kind: str = "system") -> dict:
    """A timeline entry (items, tickets, projects): note / annotation / system / gci."""
    return {"id": new_id("e"), "kind": kind, "authorId": author, "text": text, "createdAt": now_iso()}


def fold(s) -> str:
    """Lowercase without accents: "María" matches "maria"."""
    return "".join(c for c in unicodedata.normalize("NFD", str(s or "")).lower().strip() if unicodedata.category(c) != "Mn")


def read_json(path: str) -> dict:
    raw = sys.stdin.read() if path == "-" else open(path, encoding="utf-8").read()
    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        raise NxError(f"Invalid JSON in {path}: {e}") from None


def resolve_tenant(me: dict, wanted: str) -> dict:
    w = fold(wanted)
    for t in me["tenants"]:
        if w in (fold(t["tenantId"]), fold(t["name"])) or fold(t["name"]).startswith(w):
            return t
    raise NxError(f"Unknown tenant '{wanted}'. Yours: " + ", ".join(f"{t['tenantId']} ({t['name']})" for t in me["tenants"]))


def require_write(tenant: dict) -> None:
    if tenant["role"] not in ("owner", "contributor"):
        raise NxError(f"Your role in {tenant['name']} is {tenant['role']}: read only")


def tenant_docs(collection: str, tenant_id: str) -> list[dict]:
    return [d for d in api("GET", f"/data/{collection}") if d.get("tenantId") == tenant_id]


def resolve_project(projects: list[dict], wanted) -> str | None:
    if wanted in (None, "", "none"):
        return None
    w = fold(wanted)
    for p in projects:
        if w in (fold(p["id"]), fold(p.get("key")), fold(p.get("name"))):
            return p["id"]
    raise NxError(f"Unknown project '{wanted}'. Projects: " + ", ".join(f"{p.get('key')} ({p.get('name')})" for p in projects))


def sort_sprints(sprints: list[dict]) -> list[dict]:
    order = {"active": 0, "planned": 1, "completed": 2}
    return sorted(sprints, key=lambda s: (order.get(s.get("state"), 3), s.get("startDate", "")))


def resolve_sprint(sprints: list[dict], wanted) -> str | None:
    if wanted in (None, "", "backlog", "none"):
        return None
    w = fold(wanted)
    if w in ("active", "current"):
        active = [s for s in sprints if s.get("state") == "active"]
        if not active:
            raise NxError("This tenant has no active sprint; use \"backlog\" or a sprint name")
        return active[0]["id"]
    if w == "next":
        planned = sorted((s for s in sprints if s.get("state") == "planned"), key=lambda s: s.get("startDate", ""))
        if not planned:
            raise NxError("No planned sprint after the current one")
        return planned[0]["id"]
    for s in sprints:
        if w in (fold(s["id"]), fold(s.get("name"))):
            return s["id"]
    raise NxError(f"Unknown sprint '{wanted}'. Sprints: " + ", ".join(f"{s.get('name')} ({s.get('state')})" for s in sort_sprints(sprints)))


def resolve_person(team: list[dict], me_id: str, wanted) -> str | None:
    """"me", a name, first name, part of a name or an email of someone with access to the tenant."""
    if wanted in (None, "", "none", "unassigned", "nadie"):
        return None
    w = fold(wanted)
    if w in ("me", "yo", "mi", "mí"):
        return me_id
    exact = [p for p in team if w in (fold(p.get("id")), fold(p.get("email")), fold(p.get("name")))]
    starts = [p for p in team if fold(p.get("name")).startswith(w) or any(part.startswith(w) for part in fold(p.get("name")).split())]
    inside = [p for p in team if w in fold(p.get("name"))]
    for found in (exact, starts, inside):
        if len(found) == 1:
            return found[0]["id"]
        if len(found) > 1:
            raise NxError(f"'{wanted}' matches several people: " + ", ".join(p["name"] for p in found) + ". Use the full name")
    raise NxError(f"Unknown person '{wanted}'. People in this tenant: " + ", ".join(p["name"] for p in team))


def team_of(tenant_id: str) -> list[dict]:
    """People with access to the tenant (GET /api/team), with their role there."""
    res = api("GET", "/team")
    roles = {m["userId"]: m["role"] for m in res.get("memberships", []) if m["tenantId"] == tenant_id}
    return [{"id": m["id"], "name": m.get("name", ""), "email": m.get("email", ""), "role": roles[m["id"]]} for m in res.get("members", []) if m["id"] in roles]


def find_case(number: str, me: dict, tenant: str | None = None) -> dict:
    """A ticket by its number (CS0001234, RITM…, also its internal id). Exact match first, then a unique partial one."""
    allowed = {t["tenantId"] for t in me["tenants"]}
    if tenant:
        allowed = {resolve_tenant(me, tenant)["tenantId"]}
    cases = [c for c in api("GET", "/data/cases") if c.get("tenantId") in allowed]
    w = fold(number)
    exact = [c for c in cases if w in (fold(c.get("number")), fold(c.get("id")))]
    partial = [c for c in cases if w in fold(c.get("number"))]
    for found in (exact, partial):
        if len(found) == 1:
            return found[0]
        if len(found) > 1:
            raise NxError(f"'{number}' matches several tickets: " + ", ".join(f"{c['number']} ({c.get('title', '')[:40]})" for c in found[:8]) + ". Use the full number or --tenant")
    raise NxError(f"No ticket '{number}' in your tenants")


def item_link(item_id) -> str:
    return f"{BASE}/#/boards/{item_id}"


def case_link(case_id) -> str:
    return f"{BASE}/#/tickets/{case_id}"


def tenant_name(me: dict, tenant_id: str) -> str:
    return next((t["name"] for t in me["tenants"] if t["tenantId"] == tenant_id), tenant_id)


# ------------------------------------------------------------------ auth commands


def cmd_login(args) -> None:
    value = ""
    if not args.prompt:
        clip = _clipboard()
        if clip.startswith("nxp_"):
            value = clip
    if not value:
        if not sys.stdin.isatty():
            value = sys.stdin.readline().strip()
        else:
            value = getpass.getpass("Paste your Negentropix API token (nxp_…, hidden): ").strip()
    if not value.startswith("nxp_"):
        raise NxError("That isn't a Negentropix token (nxp_…). Create one in Settings → Integrations → API tokens")
    me = api("GET", "/me", tok=value)
    where = _save_token(value)
    print(f"Saved in {where} ({len(value)} chars). Signed in as {me.get('name') or 'you'}; tenants: " + ", ".join(t["name"] for t in me["tenants"]))
    print("Tip: copy something else now so the token doesn't stay in the clipboard.")


def cmd_logout(_args) -> None:
    _forget_token()
    print("Token removed from this computer (it stays valid on the server until you revoke it in Settings).")


def cmd_update(_args) -> None:
    """git pull the skill's own folder, so the agent works with the latest SKILL.md and nx.py."""
    folder = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def git(*a: str):
        return subprocess.run(["git", "-C", folder, *a], capture_output=True, text=True, timeout=60)

    def done(status: str, **extra) -> None:
        print(json.dumps({"status": status, "folder": folder, **extra}, indent=2, ensure_ascii=False))

    if not shutil.which("git"):
        return done("skipped", reason="git is not installed: update by downloading the repository again")
    if git("rev-parse", "--is-inside-work-tree").returncode != 0:
        return done("skipped", reason="this folder is not a git clone: reinstall with git clone to get updates")
    before = git("rev-parse", "HEAD").stdout.strip()
    try:
        pulled = git("pull", "--ff-only", "--quiet")
    except subprocess.TimeoutExpired:
        return done("offline", reason="git pull took too long; using the version already here", version=before[:7])
    if pulled.returncode != 0:
        reason = (pulled.stderr or pulled.stdout).strip().splitlines()
        return done("not-updated", reason=reason[-1] if reason else "git pull failed", version=before[:7],
                    hint="no network, or local changes in the skill folder: run git status there")
    after = git("rev-parse", "HEAD").stdout.strip()
    if after == before:
        return done("up-to-date", version=after[:7])
    files = git("diff", "--name-only", before, after).stdout.split()
    log = git("log", "--format=%h %s", f"{before}..{after}").stdout.strip().splitlines()
    done("updated", **{"from": before[:7], "to": after[:7], "changes": log, "files": files,
         "reloadSkill": "SKILL.md" in files})


def cmd_me(_args) -> None:
    me = api("GET", "/me")
    print(json.dumps({"id": me["id"], "name": me["name"], "tenants": me["tenants"]}, indent=2, ensure_ascii=False))


def cmd_context(args) -> None:
    me = api("GET", "/me")
    t = resolve_tenant(me, args.tenant)
    projects = tenant_docs("projects", t["tenantId"])
    sprints = sort_sprints(tenant_docs("sprints", t["tenantId"]))
    out = {
        "tenant": {"id": t["tenantId"], "name": t["name"], "role": t["role"]},
        "me": {"id": me["id"], "name": me["name"]},
        "projects": [{"id": p["id"], "key": p.get("key"), "name": p.get("name"), "status": p.get("status")} for p in projects if p.get("status") not in ("done", "cancelled", "archived")],
        "sprints": [{"id": s["id"], "name": s.get("name"), "state": s.get("state"), "start": s.get("startDate", "")[:10], "end": s.get("endDate", "")[:10]} for s in sprints if s.get("state") != "completed"],
        "people": [{k: p[k] for k in ("id", "name", "role")} for p in team_of(t["tenantId"])],
    }
    print(json.dumps(out, indent=2, ensure_ascii=False))


# ------------------------------------------------------------------ work items


def cmd_list(args) -> None:
    me = api("GET", "/me")
    t = resolve_tenant(me, args.tenant)
    items = tenant_docs("workItems", t["tenantId"])
    if args.sprint:
        sid = resolve_sprint(tenant_docs("sprints", t["tenantId"]), args.sprint)
        items = [i for i in items if (i.get("sprintId") or None) == sid]
    if args.mine:
        items = [i for i in items if i.get("assigneeId") == me["id"]]
    if args.open:
        items = [i for i in items if i.get("status") != "done"]
    if args.type:
        items = [i for i in items if i.get("type") == args.type]
    names = {p["id"]: p["name"] for p in team_of(t["tenantId"])}
    items.sort(key=lambda i: (i.get("parentId") or i["id"], i["id"]))
    for i in items:
        indent = "    " if i.get("parentId") else ""
        effort = i.get("effort") or 0
        est = f" · {effort // 60}h {effort % 60}m" if effort >= 60 else (f" · {effort}m" if effort else "")
        who = f" → {names.get(i.get('assigneeId'), '?')}" if i.get("assigneeId") else ""
        print(f"{indent}#{i['id']} [{TYPE_LABEL.get(i.get('type'), i.get('type'))} · {i.get('status')}{est}] {i.get('title')}{who}")
    print(f"\n{len(items)} item(s)")


def _item(spec: dict, defaults: dict, *, kind: str, ctx: dict) -> dict:
    title = (spec.get("title") or "").strip()
    if not title:
        raise NxError("Every item needs a title")
    typ = spec.get("type", kind)
    if typ not in TYPES:
        raise NxError(f"type must be one of {sorted(TYPES)}")
    status = spec.get("status", defaults.get("status", "new"))
    if status not in STATUSES:
        raise NxError(f"status must be one of {sorted(STATUSES)}")
    priority = int(spec.get("priority", defaults.get("priority", 3)))
    if priority not in (1, 2, 3, 4):
        raise NxError("priority is 1 (Critical) … 4 (Low)")
    effort = int(spec.get("effort", 0))
    if effort < 0:
        raise NxError("effort is minutes (>= 0)")
    case_id = None
    if spec.get("case"):
        case_id = find_case(str(spec["case"]), ctx["me"], ctx["tenant"]["tenantId"])["id"]
    stamp = now_iso()
    return {
        "title": title,
        "description": spec.get("description", ""),
        "type": typ,
        "status": status,
        "priority": priority,
        "assigneeId": resolve_person(ctx["team"], ctx["me"]["id"], spec.get("assignee", defaults.get("assignee", "me"))),
        "effort": effort,
        "tags": list(dict.fromkeys([*defaults.get("tags", []), *spec.get("tags", [])])),
        "tenantId": ctx["tenant"]["tenantId"],
        "projectId": resolve_project(ctx["projects"], spec.get("project", defaults.get("project"))),
        "sprintId": resolve_sprint(ctx["sprints"], spec.get("sprint", defaults.get("sprint"))),
        "unplanned": False,
        "caseId": case_id or spec.get("caseId"),
        "parentId": None,
        "createdAt": stamp,
        "updatedAt": stamp,
        "doneAt": stamp if status == "done" else None,
        "timeline": [entry(ctx["me"]["id"], "Item created via API (nx)")],
    }


def cmd_create(args) -> None:
    plan = read_json(args.plan)
    me = api("GET", "/me")
    tenant = resolve_tenant(me, plan["tenant"])
    require_write(tenant)
    ctx = {
        "me": me,
        "tenant": tenant,
        "projects": tenant_docs("projects", tenant["tenantId"]),
        "sprints": tenant_docs("sprints", tenant["tenantId"]),
        "team": team_of(tenant["tenantId"]),
    }
    defaults = {k: plan[k] for k in ("sprint", "project", "assignee", "tags", "priority", "status") if k in plan}

    parent_spec = plan.get("story") or plan.get("parent_item")
    parent_doc = _item(parent_spec, defaults, kind=parent_spec.get("type", "story"), ctx=ctx) if parent_spec else None
    existing_parent = plan.get("parent")  # add tasks under an item that already exists (its number)
    children = [_item(t, defaults, kind="task", ctx=ctx) for t in plan.get("tasks", [])]
    if not parent_doc and not children:
        raise NxError("Nothing to create: give \"story\" and/or \"tasks\"")

    names = {p["id"]: p["name"] for p in ctx["team"]}
    if args.dry_run:
        show = lambda d: {**d, "assignee": names.get(d["assigneeId"], "nobody")}  # noqa: E731
        print(json.dumps({"tenant": tenant["name"], "parent": show(parent_doc) if parent_doc else None, "existingParent": existing_parent, "tasks": [show(c) for c in children]}, indent=2, ensure_ascii=False))
        return

    created = []
    parent = None
    if parent_doc:
        parent = api("POST", "/data/workItems", parent_doc)
        created.append(parent)
    elif existing_parent is not None:
        parent = next((i for i in api("GET", "/data/workItems") if i["id"] == int(existing_parent)), None)
        if parent is None:
            raise NxError(f"Item #{existing_parent} not found")
    added = []
    for child in children:
        if parent is not None:
            child["parentId"] = parent["id"]
        saved = api("POST", "/data/workItems", child)
        created.append(saved)
        added.append(saved)
    # Like the web app: the parent's timeline notes each item added inside it.
    if parent is not None and added:
        notes = [entry(me["id"], f"Added {TYPE_LABEL.get(c['type'], 'item')} #{c['id']}") for c in added]
        body = {**parent, "timeline": [*reversed(notes), *(parent.get("timeline") or [])], "updatedAt": now_iso()}
        api("PUT", f"/data/workItems/{parent['id']}", body)

    total = sum(c.get("effort") or 0 for c in added)
    print(json.dumps({
        "tenant": tenant["name"],
        "created": [{"id": c["id"], "type": c["type"], "title": c["title"], "assignee": names.get(c.get("assigneeId"), "nobody"), "effort": c.get("effort", 0), "parentId": c.get("parentId"), "url": item_link(c["id"])} for c in created],
        "tasksEffortMinutes": total,
    }, indent=2, ensure_ascii=False))


# ------------------------------------------------------------------ calendar


def _parse_when(value: str, tz) -> datetime:
    """'2026-12-11 09:30', '2026-12-11T09:30', '2026-12-11' or an ISO instant with an offset."""
    v = str(value).strip().replace(" ", "T", 1)
    if v.endswith("Z"):
        v = v[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(v)
    except ValueError:
        raise NxError(f"Can't read the date '{value}': use YYYY-MM-DD HH:MM") from None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz) if tz else dt.astimezone()  # naive = local time here (or in "timeZone")
    return dt


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _zone(name: str | None):
    if not name:
        return None
    try:
        from zoneinfo import ZoneInfo  # Python 3.9+; Windows also needs: pip install tzdata

        return ZoneInfo(name)
    except Exception:
        raise NxError(f"Unknown time zone '{name}' (use an IANA name like America/Bogota; on Windows: pip install tzdata)") from None


def _when_text(start: datetime, end: datetime, all_day: bool) -> str:
    if all_day:
        return start.strftime("%a %b %d") + ("" if start.date() == end.date() else " – " + end.strftime("%a %b %d")) + " (all day)"
    same = start.date() == end.date()
    return start.strftime("%a %b %d, %H:%M") + " – " + (end.strftime("%H:%M") if same else end.strftime("%a %b %d, %H:%M"))


def _log_on(kind: str, doc_id, text: str, me_id: str) -> None:
    """A line in the timeline of the ticket / item the event is linked to, like the web app."""
    collection = {"case": "cases", "item": "workItems"}[kind]
    doc = next((d for d in api("GET", f"/data/{collection}") if str(d["id"]) == str(doc_id)), None)
    if doc is None:
        return
    body = {**doc, "timeline": [entry(me_id, text), *(doc.get("timeline") or [])], "updatedAt": now_iso()}
    api("PUT", f"/data/{collection}/{doc['id']}", body)


def cmd_event(args) -> None:
    spec = read_json(args.plan)
    me = api("GET", "/me")
    tenant = resolve_tenant(me, spec["tenant"])
    require_write(tenant)
    team = team_of(tenant["tenantId"])
    title = (spec.get("title") or "").strip()
    if not title:
        raise NxError("The event needs a title")
    kind = spec.get("kind", "meeting")
    if kind not in EVENT_KINDS:
        raise NxError(f"kind must be one of {sorted(EVENT_KINDS)}")
    tz_name = spec.get("timeZone")
    tz = _zone(tz_name)
    all_day = bool(spec.get("allDay"))
    if not spec.get("start"):
        raise NxError("The event needs a start ('YYYY-MM-DD HH:MM', or 'YYYY-MM-DD' when allDay)")
    start = _parse_when(spec["start"], tz)
    if all_day:
        # All-day: local midnights; "end" is the last day (inclusive).
        start = start.replace(hour=0, minute=0, second=0, microsecond=0)
        end = _parse_when(spec.get("end") or spec["start"], tz).replace(hour=0, minute=0, second=0, microsecond=0)
    elif spec.get("end"):
        end = _parse_when(spec["end"], tz)
    else:
        end = start + timedelta(minutes=int(spec.get("duration", 30)))
    if end < start or (not all_day and end == start):
        raise NxError("The end must be after the start")

    attendees = [resolve_person(team, me["id"], a) for a in spec.get("attendees", ["me"])]
    attendee_ids = list(dict.fromkeys(a for a in attendees if a))
    links: list[dict] = []
    if spec.get("case"):
        links.append({"kind": "case", "id": find_case(str(spec["case"]), me, tenant["tenantId"])["id"]})
    if spec.get("item") is not None:
        links.append({"kind": "item", "id": int(spec["item"])})
    stamp = now_iso()
    doc = {
        "id": new_id("ev-"),
        "tenantId": tenant["tenantId"],
        "title": title,
        "kind": kind,
        "start": _iso(start),
        "end": _iso(end),
        "allDay": all_day,
        "location": spec.get("location", ""),
        "description": spec.get("description", ""),
        "attendeeIds": attendee_ids,
        "links": links,
        "recurrence": None,
        "createdAt": stamp,
        "createdBy": me["id"],
        "updatedAt": stamp,
    }
    if tz_name:
        doc["timeZone"] = tz_name
    if "reminders" in spec:
        doc["reminders"] = [int(m) for m in spec["reminders"]]
    names = {p["id"]: p["name"] for p in team}
    when = _when_text(start.astimezone(tz) if tz else start, end.astimezone(tz) if tz else end, all_day)
    summary = {"tenant": tenant["name"], "title": title, "kind": kind, "when": when, "attendees": [names.get(a, a) for a in attendee_ids], "links": links}
    if args.dry_run:
        print(json.dumps({**summary, "event": doc}, indent=2, ensure_ascii=False))
        return
    api("POST", "/data/events", doc)
    for lnk in links:
        _log_on(lnk["kind"], lnk["id"], f"Event scheduled: {title} · {when}", me["id"])
    print(json.dumps({**summary, "id": doc["id"], "url": f"{BASE}/#/calendar"}, indent=2, ensure_ascii=False))


WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]


def _event_times(ev: dict) -> tuple[datetime, datetime, object]:
    """Start and end of a stored event, in its own time zone (or this computer's)."""
    tz = _zone(ev.get("timeZone")) if ev.get("timeZone") else None
    start = _parse_when(ev["start"], timezone.utc)
    end = _parse_when(ev.get("end") or ev["start"], timezone.utc)
    return (start.astimezone(tz), end.astimezone(tz), tz) if tz else (start.astimezone(), end.astimezone(), None)


def _event_when(ev: dict) -> str:
    start, end, _ = _event_times(ev)
    r = ev.get("recurrence")
    if not r:
        return _when_text(start, end, bool(ev.get("allDay")))
    days = ",".join(WEEKDAYS[d % 7] for d in r.get("byWeekday") or [])
    n = int(r.get("interval") or 1)
    unit = {"daily": "day", "weekly": "week", "monthly": "month", "yearly": "year"}.get(r.get("freq"), r.get("freq") or "week")
    every = (r.get("freq") or "weekly" if n == 1 else f"every {n} {unit}s") + (f" on {days}" if days else "")
    hours = "all day" if ev.get("allDay") else start.strftime("%H:%M") + "–" + end.strftime("%H:%M")
    until = f" until {r['until']}" if r.get("until") else (f", {r['count']} times" if r.get("count") else "")
    return f"{every}, {hours}, from {start.strftime('%a %b %d')}{until}"


def _same_link(a: dict, b: dict) -> bool:
    return a.get("kind") == b.get("kind") and str(a.get("id")) == str(b.get("id"))


def find_event(me: dict, wanted: str, tenant_id: str | None = None, on: str | None = None) -> dict:
    """An event by its id (ev-…) or a unique part of its title; "on" (YYYY-MM-DD) keeps those on that day."""
    mine = {t["tenantId"] for t in me["tenants"]}
    events = [e for e in api("GET", "/data/events") if e.get("tenantId") in mine and (not tenant_id or e.get("tenantId") == tenant_id)]
    exact = [e for e in events if e["id"] == wanted]
    if exact:
        return exact[0]
    w = fold(wanted)
    hits = [e for e in events if w in fold(e.get("title"))]
    if on:
        def covers(e: dict) -> bool:
            start, end, _ = _event_times(e)
            r = e.get("recurrence")
            if r:  # a series covers the day when it has started, not ended, and that day isn't detached
                return start.date().isoformat() <= on and (not r.get("until") or r["until"] >= on) and on not in (r.get("exceptions") or [])
            return start.date().isoformat() <= on <= end.date().isoformat()
        hits = [e for e in hits if covers(e)]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        raise NxError(f"No event matches '{wanted}'" + (f" on {on}" if on else "") + ". List them with: nx events <tenant> --search …")
    raise NxError(f"'{wanted}' matches {len(hits)} events; use the id (or add \"on\"): " + "; ".join(f"{e['id']} · {e.get('title')} · {_event_when(e)}" for e in hits[:10]))


def cmd_events(args) -> None:
    me = api("GET", "/me")
    tenant = resolve_tenant(me, args.tenant)
    names = {p["id"]: p["name"] for p in team_of(tenant["tenantId"])}
    rows = []
    for e in api("GET", "/data/events"):
        if e.get("tenantId") != tenant["tenantId"]:
            continue
        if args.search and fold(args.search) not in fold(e.get("title")):
            continue
        start, end, _ = _event_times(e)
        r = e.get("recurrence")
        last = (r.get("until") or "9999-12-31") if r else end.date().isoformat()
        if args.from_ and last < args.from_:
            continue
        if args.to and start.date().isoformat() > args.to:
            continue
        rows.append((start, e))
    for _, e in sorted(rows, key=lambda x: x[0]):
        links = ", ".join(f"{l['kind']} {l['id']}" for l in e.get("links") or [])
        people = ", ".join(names.get(a, "?") for a in e.get("attendeeIds") or [])
        print(f"{e['id']}  [{e.get('kind')}] {e.get('title')} · {_event_when(e)}" + (f" · {people}" if people else "") + (f" · → {links}" if links else ""))
    print(f"\n{len(rows)} event(s)")


def cmd_event_update(args) -> None:
    spec = read_json(args.plan)
    if not spec.get("event"):
        raise NxError('Say which event: "event": "ev-…" or part of its title (add "on": "YYYY-MM-DD" if several match)')
    me = api("GET", "/me")
    tenant_id = resolve_tenant(me, spec["tenant"])["tenantId"] if spec.get("tenant") else None
    ev = find_event(me, str(spec["event"]), tenant_id, spec.get("on"))
    tenant = next(t for t in me["tenants"] if t["tenantId"] == ev["tenantId"])
    require_write(tenant)
    team = team_of(tenant["tenantId"])
    names = {p["id"]: p["name"] for p in team}
    stamp = now_iso()
    doc = dict(ev)
    changed: list[str] = []

    for key in ("title", "location", "description"):
        if key in spec and str(spec[key]) != str(ev.get(key) or ""):
            doc[key] = str(spec[key]).strip() if key == "title" else str(spec[key])
            changed.append(key)
    if not doc.get("title"):
        raise NxError("The event needs a title")
    if "kind" in spec and spec["kind"] != ev.get("kind"):
        if spec["kind"] not in EVENT_KINDS:
            raise NxError(f"kind must be one of {sorted(EVENT_KINDS)}")
        doc["kind"] = spec["kind"]
        changed.append("kind")
    if "reminders" in spec:
        doc["reminders"] = [int(m) for m in spec["reminders"]]
        changed.append("reminders")

    # Time: a new start keeps the length unless end/duration say otherwise.
    timing = any(k in spec for k in ("start", "end", "duration", "allDay", "timeZone"))
    if timing:
        old_start, old_end, _ = _event_times(ev)
        tz_name = spec.get("timeZone", ev.get("timeZone"))
        tz = _zone(tz_name) if tz_name else None
        all_day = bool(spec.get("allDay", ev.get("allDay")))
        start = _parse_when(spec["start"], tz) if spec.get("start") else (old_start.astimezone(tz) if tz else old_start)
        if all_day:
            start = start.replace(hour=0, minute=0, second=0, microsecond=0)
            end = _parse_when(spec["end"], tz) if spec.get("end") else start + max(old_end - old_start, timedelta(0))
            end = end.replace(hour=0, minute=0, second=0, microsecond=0)
        elif spec.get("end"):
            end = _parse_when(spec["end"], tz)
        elif "duration" in spec:
            end = start + timedelta(minutes=int(spec["duration"]))
        else:
            end = start + (old_end - old_start)
        if end < start or (not all_day and end == start):
            raise NxError("The end must be after the start")
        doc.update({"start": _iso(start), "end": _iso(end), "allDay": all_day})
        if tz_name:
            doc["timeZone"] = tz_name
        if (doc["start"], doc["end"], doc["allDay"]) != (ev["start"], ev.get("end"), bool(ev.get("allDay"))):
            changed.append("time")
        if tz_name != ev.get("timeZone"):
            changed.append("timeZone")

    # Attendees: "attendees" replaces the list; addAttendees / removeAttendees adjust it.
    attendees = list(ev.get("attendeeIds") or [])
    if "attendees" in spec:
        attendees = [resolve_person(team, me["id"], a) for a in spec["attendees"]]
    attendees += [resolve_person(team, me["id"], a) for a in spec.get("addAttendees", [])]
    drop = {resolve_person(team, me["id"], a) for a in spec.get("removeAttendees", [])}
    attendees = [a for a in dict.fromkeys(attendees) if a and a not in drop]
    if attendees != list(ev.get("attendeeIds") or []):
        doc["attendeeIds"] = attendees
        changed.append("attendees")

    # Links: "case" / "item" add one; "unlinkCase" / "unlinkItem" remove one.
    links = [dict(l) for l in ev.get("links") or []]
    add: list[dict] = []
    remove: list[dict] = []
    if spec.get("case"):
        add.append({"kind": "case", "id": find_case(str(spec["case"]), me, tenant["tenantId"])["id"]})
    if spec.get("item") is not None:
        add.append({"kind": "item", "id": int(spec["item"])})
    if spec.get("unlinkCase"):
        remove.append({"kind": "case", "id": find_case(str(spec["unlinkCase"]), me, tenant["tenantId"])["id"]})
    if spec.get("unlinkItem") is not None:
        remove.append({"kind": "item", "id": int(spec["unlinkItem"])})
    added = [l for l in add if not any(_same_link(l, x) for x in links)]
    removed = [l for l in remove if any(_same_link(l, x) for x in links)]
    links = [x for x in links if not any(_same_link(x, rm) for rm in removed)] + added
    if added or removed:
        doc["links"] = links
        changed += [f"link {l['kind']} {l['id']}" for l in added] + [f"unlink {l['kind']} {l['id']}" for l in removed]

    if not changed:
        raise NxError("Nothing to change: give title, kind, start/end/duration, location, description, attendees, reminders, case/item or unlinkCase/unlinkItem")

    # A repeating event: which occurrences? Links and attendees belong to the series, like in the web app.
    r = ev.get("recurrence")
    scope = spec.get("scope")
    occ = spec.get("occurrence")
    series_only = all(c.startswith(("link ", "unlink ")) or c == "attendees" for c in changed)
    if r and not series_only and scope not in ("all", "this"):
        raise NxError(f"'{ev.get('title')}' repeats ({_event_when(ev)}). Say \"scope\": \"all\" for the whole series, or \"scope\": \"this\" with \"occurrence\": \"YYYY-MM-DD\" for one day. (\"This and following\" is in the web app.)")
    if r and scope == "this":
        if not occ:
            raise NxError('scope "this" needs "occurrence": "YYYY-MM-DD" (the day to change)')
        if occ in (r.get("exceptions") or []):
            raise NxError(f"{occ} is already detached from the series (changed or cancelled): edit that day's own event instead")
        base_start, base_end, _ = _event_times(ev)
        day = datetime.fromisoformat(occ).date()
        if not timing:  # the copy keeps the series' hours on that day
            o_start = base_start.replace(year=day.year, month=day.month, day=day.day)
            doc.update({"start": _iso(o_start), "end": _iso(o_start + (base_end - base_start))})
        copy = {**{k: v for k, v in doc.items() if k != "_v"}, "id": new_id("ev-"), "recurrence": None, "createdAt": stamp, "createdBy": me["id"], "updatedAt": stamp}
        series = {**ev, "recurrence": {**r, "exceptions": [*(r.get("exceptions") or []), occ]}, "updatedAt": stamp}
        when = _event_when(copy)
        summary = {"event": ev["id"], "title": copy["title"], "scope": f"only {occ}", "changes": changed, "when": when}
        if args.dry_run:
            print(json.dumps({**summary, "newEvent": copy, "seriesExceptions": series["recurrence"]["exceptions"]}, indent=2, ensure_ascii=False))
            return
        api("PUT", f"/data/events/{ev['id']}", series)
        api("POST", "/data/events", copy)
        for lnk in copy.get("links") or []:
            _log_on(lnk["kind"], lnk["id"], f"Event changed for {day.strftime('%a %b %d')} only: {copy['title']} · {when}", me["id"])
        print(json.dumps({**summary, "id": copy["id"], "url": f"{BASE}/#/calendar"}, indent=2, ensure_ascii=False))
        return

    doc["updatedAt"] = stamp
    when = _event_when(doc)
    summary = {"event": ev["id"], "tenant": tenant["name"], "title": doc["title"], "changes": changed, "when": when, "attendees": [names.get(a, a) for a in doc.get("attendeeIds") or []], "links": doc.get("links") or []}
    if args.dry_run:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return
    api("PUT", f"/data/events/{ev['id']}", doc)
    # Like the web app: new links hear about the event, kept ones about a new time, removed ones that it's gone.
    for lnk in added:
        _log_on(lnk["kind"], lnk["id"], f"Linked event: {doc['title']} · {when}" if r else f"Event scheduled: {doc['title']} · {when}", me["id"])
    if "time" in changed:
        for lnk in [l for l in links if not any(_same_link(l, a) for a in added)]:
            _log_on(lnk["kind"], lnk["id"], f"Event rescheduled: {doc['title']} · {when}", me["id"])
    for lnk in removed:
        _log_on(lnk["kind"], lnk["id"], f"Unlinked event: {doc['title']}", me["id"])
    print(json.dumps({**summary, "url": f"{BASE}/#/calendar"}, indent=2, ensure_ascii=False))


# ------------------------------------------------------------------ tickets


def cmd_case(args) -> None:
    me = api("GET", "/me")
    c = find_case(args.number, me, args.tenant)
    names = {p["id"]: p["name"] for p in team_of(c["tenantId"])}
    gci = c.get("gci") or {}
    notes = [e for e in c.get("timeline") or [] if e.get("kind") in ("note", "annotation")][: args.notes]
    print(json.dumps({
        "number": c.get("number"),
        "title": c.get("title"),
        "tenant": tenant_name(me, c["tenantId"]),
        "status": CASE_STATUS.get(c.get("status"), c.get("status")),
        "severity": f"S{c.get('severity')}",
        "owner": names.get(c.get("ownerId"), "nobody"),
        "customer": c.get("customer"),
        "gci": {**{k: gci.get(k, "") for k in GCI_FIELDS}, "updatedAt": gci.get("updatedAt"), "updatedBy": names.get(gci.get("updatedBy"), gci.get("updatedBy"))},
        "latestNotes": [{"kind": e["kind"], "by": names.get(e.get("authorId"), "?"), "at": e.get("createdAt"), "text": e.get("text")} for e in notes],
        "url": case_link(c["id"]),
    }, indent=2, ensure_ascii=False, default=str))


def cmd_case_update(args) -> None:
    spec = read_json(args.plan)
    if not spec.get("case"):
        raise NxError('Say which ticket: "case": "CS0001234"')
    me = api("GET", "/me")
    c = find_case(str(spec["case"]), me, spec.get("tenant"))
    tenant = next(t for t in me["tenants"] if t["tenantId"] == c["tenantId"])
    require_write(tenant)
    stamp = now_iso()
    new_entries: list[dict] = []  # oldest first; the timeline is newest first
    changed: list[str] = []
    doc = dict(c)

    # GCI: only the sections given change; the previous version goes to the history.
    gci_in = spec.get("gci") or {}
    unknown = set(gci_in) - set(GCI_FIELDS)
    if unknown:
        raise NxError(f"GCI sections are {', '.join(GCI_FIELDS)} (not {', '.join(sorted(unknown))})")
    old = c.get("gci") or {k: "" for k in GCI_FIELDS}
    new_gci = {k: str(gci_in[k]).strip() if k in gci_in else old.get(k, "") for k in GCI_FIELDS}
    if any(new_gci[k] != old.get(k, "") for k in GCI_FIELDS):
        had = any(old.get(k) for k in GCI_FIELDS)
        doc["gci"] = {**new_gci, "updatedAt": stamp, "updatedBy": me["id"]}
        doc["gciHistory"] = [old, *(c.get("gciHistory") or [])] if had else (c.get("gciHistory") or [])
        new_entries.append(entry(me["id"], "GCI updated", "gci"))
        changed.append("GCI: " + ", ".join(k for k in GCI_FIELDS if new_gci[k] != old.get(k, "")))

    status = spec.get("status")
    if status is not None:
        if status not in CASE_STATUS:
            raise NxError(f"status must be one of {', '.join(CASE_STATUS)}")
        if status != c.get("status"):
            doc["status"] = status
            doc["closedAt"] = (c.get("closedAt") if c.get("status") == "closed" else stamp) if status == "closed" else None
            # On Hold remembers where it was, so "Bring back" in the app returns it there.
            doc["heldFrom"] = (c.get("heldFrom") if c.get("status") == "onHold" else c.get("status")) if status == "onHold" else None
            new_entries.append(entry(me["id"], f"Status changed from {CASE_STATUS.get(c.get('status'), c.get('status'))} to {CASE_STATUS[status]}"))
            changed.append(f"status → {CASE_STATUS[status]}")

    # Ticket fields, logged like the web app does.
    team = team_of(c["tenantId"])
    names = {p["id"]: p["name"] for p in team}
    for key in ("title", "customer", "number"):
        if key in spec and key != "case" and str(spec[key]).strip() != (c.get(key) or ""):
            value = str(spec[key]).strip()
            if key in ("title", "number") and not value:
                raise NxError(f"{key} can't be empty")
            if key == "number" and any(fold(x.get("number")) == fold(value) and x["id"] != c["id"] for x in tenant_docs("cases", c["tenantId"])):
                raise NxError(f"{tenant['name']} already has a ticket {value}")
            doc[key] = value
            changed.append(key)
    if "type" in spec and spec["type"] != c.get("type"):
        doc["type"] = _case_type(spec["type"])
        changed.append("type")
    if "severity" in spec:
        sev = _severity(spec["severity"])
        if sev != c.get("severity"):
            doc["severity"] = sev
            new_entries.append(entry(me["id"], f"Severity changed from S{c.get('severity')} to S{sev}"))
            changed.append(f"severity → S{sev}")
    if "owner" in spec:
        owner = resolve_person(team, me["id"], spec["owner"])
        if owner != c.get("ownerId"):
            doc["ownerId"] = owner
            new_entries.append(entry(me["id"], f"Owner changed to {names.get(owner, 'Unassigned')}"))
            changed.append(f"owner → {names.get(owner, 'nobody')}")
    if "externalUrl" in spec:
        url = (spec["externalUrl"] or "").strip() or None
        if url != (c.get("externalUrl") or None):
            doc["externalUrl"] = url
            new_entries.append(entry(me["id"], "External link removed" if not url else f"External link {'changed' if c.get('externalUrl') else 'added'}: {url}"))
            changed.append("externalUrl")
    devices = list(c.get("devices") or [])
    for d in [_device(x) for x in spec.get("addDevices") or []]:
        if not any(fold(x.get("fqdn")) == fold(d["fqdn"]) for x in devices):
            devices.append(d)
            new_entries.append(entry(me["id"], f"Device added: {d['fqdn']}"))
            changed.append(f"device + {d['fqdn']}")
    for name in spec.get("removeDevices") or []:
        gone = [x for x in devices if fold(x.get("fqdn")) == fold(name)]
        devices = [x for x in devices if x not in gone]
        for x in gone:
            new_entries.append(entry(me["id"], f"Device removed: {x['fqdn']}"))
            changed.append(f"device - {x['fqdn']}")
    if devices != list(c.get("devices") or []):
        doc["devices"] = devices

    for key, kind in (("note", "note"), ("annotation", "annotation")):
        values = spec.get(key) or spec.get(key + "s") or []
        for text in [values] if isinstance(values, str) else values:
            if str(text).strip():
                new_entries.append(entry(me["id"], str(text).strip(), kind))
                changed.append(kind)

    if not new_entries and not changed:
        raise NxError("Nothing to change: give gci, status, title, customer, number, type, severity, owner, externalUrl, addDevices/removeDevices, note(s) or annotation(s)")
    doc["timeline"] = [*reversed(new_entries), *(c.get("timeline") or [])]
    doc["updatedAt"] = stamp
    if args.dry_run:
        print(json.dumps({"case": c.get("number"), "changes": changed, "gci": doc.get("gci"), "newTimelineEntries": new_entries}, indent=2, ensure_ascii=False))
        return
    api("PUT", f"/data/cases/{c['id']}", doc)
    print(json.dumps({"case": doc.get("number"), "title": doc.get("title"), "tenant": tenant["name"], "changes": changed, "url": case_link(c["id"])}, indent=2, ensure_ascii=False))


CASE_TYPES = {"case": "Case", "csTask": "CS Task", "pagerDuty": "PagerDuty", "ritm": "RITM", "incident": "Incident", "change": "Change"}


def _case_type(value) -> str:
    v = fold(value).replace(" ", "").replace("_", "")
    for key, label in CASE_TYPES.items():
        if v in (fold(key), fold(label).replace(" ", "")):
            return key
    raise NxError(f"type must be one of {', '.join(CASE_TYPES)}")


def _severity(value) -> int:
    try:
        sev = int(str(value).strip().upper().lstrip("S"))
    except ValueError:
        sev = 0
    if sev not in (1, 2, 3, 4):
        raise NxError("severity is 1 (critical) to 4 (low), or S1–S4")
    return sev


def _device(value) -> dict:
    if isinstance(value, str):
        value = {"fqdn": value}
    fqdn = str(value.get("fqdn") or "").strip()
    if not fqdn:
        raise NxError('A device needs "fqdn"')
    return {"id": new_id("d"), "fqdn": fqdn, "role": str(value.get("role") or "").strip()}


def _guess_type(number: str) -> str:
    n = number.upper()
    for prefix, kind in (("CSTASK", "csTask"), ("RITM", "ritm"), ("INC", "incident"), ("CHG", "change"), ("CS", "case")):
        if n.startswith(prefix):
            return kind
    return "case"


def cmd_cases(args) -> None:
    me = api("GET", "/me")
    t = resolve_tenant(me, args.tenant)
    names = {p["id"]: p["name"] for p in team_of(t["tenantId"])}
    cases = tenant_docs("cases", t["tenantId"])
    if args.open:
        cases = [c for c in cases if c.get("status") not in ("closed", "onHold")]
    if args.mine:
        cases = [c for c in cases if c.get("ownerId") == me["id"]]
    if args.search:
        w = fold(args.search)
        cases = [c for c in cases if w in fold(f"{c.get('number')} {c.get('title')} {c.get('customer')}")]
    cases.sort(key=lambda c: (c.get("status") == "closed", c.get("severity") or 9, c.get("updatedAt") or ""), reverse=False)
    if not cases:
        print("No tickets match.")
        return
    for c in cases:
        print(f"{c.get('number')} [{CASE_STATUS.get(c.get('status'), c.get('status'))} · S{c.get('severity')}] {c.get('title')} → {names.get(c.get('ownerId'), 'nobody')}"
              + (f" · {c['customer']}" if c.get("customer") else ""))


def cmd_case_create(args) -> None:
    spec = read_json(args.plan)
    me = api("GET", "/me")
    if not spec.get("tenant"):
        raise NxError('Say which tenant: "tenant": "Acme"')
    tenant = resolve_tenant(me, spec["tenant"])
    require_write(tenant)
    number = str(spec.get("number") or "").strip()
    title = str(spec.get("title") or "").strip()
    if not number or not title:
        raise NxError('A ticket needs "number" (CS0001234, RITM…, CHG…) and "title"')
    existing = tenant_docs("cases", tenant["tenantId"])
    dup = next((c for c in existing if fold(c.get("number")) == fold(number)), None)
    if dup:
        raise NxError(f"{tenant['name']} already has {dup['number']} ({dup.get('title')}): use case-update. {case_link(dup['id'])}")
    team = team_of(tenant["tenantId"])
    names = {p["id"]: p["name"] for p in team}
    status = spec.get("status", "open")
    if status not in CASE_STATUS:
        raise NxError(f"status must be one of {', '.join(CASE_STATUS)}")
    stamp = now_iso()
    gci_in = spec.get("gci") or {}
    gci = {k: str(gci_in.get(k, "")).strip() for k in GCI_FIELDS}
    if spec.get("problemDescription"):
        gci["problemDescription"] = str(spec["problemDescription"]).strip()
    timeline = [entry(me["id"], "Ticket created via API (nx)")]
    for key, kind in (("note", "note"), ("annotation", "annotation")):
        values = spec.get(key) or spec.get(key + "s") or []
        for text in [values] if isinstance(values, str) else values:
            if str(text).strip():
                timeline.insert(0, entry(me["id"], str(text).strip(), kind))
    doc = {
        "id": new_id("c"),
        "tenantId": tenant["tenantId"],
        "number": number,
        "type": _case_type(spec["type"]) if spec.get("type") else _guess_type(number),
        "title": title,
        "customer": str(spec.get("customer") or "").strip(),
        "severity": _severity(spec.get("severity", 3)),
        "status": status,
        "ownerId": resolve_person(team, me["id"], spec.get("owner", "me")),
        "devices": [_device(d) for d in spec.get("devices") or []],
        "spaces": [],
        "gci": {**gci, "updatedAt": stamp, "updatedBy": me["id"]},
        "gciHistory": [],
        "timeline": timeline,
        "externalUrl": (spec.get("externalUrl") or "").strip() or None,
        "closedAt": stamp if status == "closed" else None,
        "heldFrom": None,
        "createdAt": stamp,
        "updatedAt": stamp,
    }
    summary = {"tenant": tenant["name"], "number": number, "type": CASE_TYPES[doc["type"]], "title": title, "severity": f"S{doc['severity']}",
               "status": CASE_STATUS[status], "owner": names.get(doc["ownerId"], "nobody"), "devices": [d["fqdn"] for d in doc["devices"]]}
    if args.dry_run:
        print(json.dumps({**summary, "gci": {k: v for k, v in gci.items() if v}}, indent=2, ensure_ascii=False))
        return
    saved = api("POST", "/data/cases", doc)
    print(json.dumps({**summary, "url": case_link(saved["id"])}, indent=2, ensure_ascii=False))


def cmd_case_delete(args) -> None:
    me = api("GET", "/me")
    c = find_case(args.number, me, args.tenant)
    tenant = next(t for t in me["tenants"] if t["tenantId"] == c["tenantId"])
    require_write(tenant)
    items = [i for i in tenant_docs("workItems", c["tenantId"]) if i.get("caseId") == c["id"]]
    events = [e for e in tenant_docs("events", c["tenantId"]) if any(l.get("kind") == "case" and l.get("id") == c["id"] for l in e.get("links") or [])]
    summary = {"delete": c.get("number"), "title": c.get("title"), "tenant": tenant["name"], "status": CASE_STATUS.get(c.get("status"), c.get("status")),
               "notes": sum(1 for e in c.get("timeline") or [] if e.get("kind") in ("note", "annotation")),
               "linkedItemsKept": [f"#{i['id']} {i.get('title')}" for i in items], "linkedEventsKept": [e.get("title") for e in events],
               "warning": "Permanent: the ticket, its GCI history and its notes can't be recovered. Closing it (status closed) keeps the history."}
    if args.dry_run:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return
    api("DELETE", f"/data/cases/{c['id']}")
    print(json.dumps({"deleted": c.get("number"), "title": c.get("title"), "tenant": tenant["name"]}, indent=2, ensure_ascii=False))


# ------------------------------------------------------------------ documentation (wiki)

SHARED = "shared"
DOC_KINDS = {"markdown": "page", "folder": "folder", "excalidraw": "drawing", "file": "file"}


def doc_link(node_id: str) -> str:
    return f"{BASE}/#/wiki/{node_id}"


def resolve_vault(me: dict, wanted) -> dict:
    """A tenant's wiki, or the Shared one ("shared", "compartido")."""
    if fold(wanted) in ("shared", "compartido", "compartida", "general"):
        return {"tenantId": SHARED, "name": "Shared", "role": "member"}
    return resolve_tenant(me, wanted)


def wiki_nodes() -> list[dict]:
    return api("GET", "/data/wiki")


def doc_path(nodes_by_id: dict, n: dict) -> str:
    parts, seen = [n.get("name", "")], set()
    cur = n
    while cur.get("parentId") and cur["parentId"] not in seen and cur["parentId"] in nodes_by_id:
        seen.add(cur["parentId"])
        cur = nodes_by_id[cur["parentId"]]
        parts.insert(0, cur.get("name", ""))
    return "/".join(parts)


def find_doc(nodes: list[dict], wanted: str, vault: str | None = None, kinds=None) -> dict:
    """A wiki node by id, by its path ("Folder/Page") or by a unique name."""
    by_id = {n["id"]: n for n in nodes}
    pool = [n for n in nodes if (vault is None or n.get("vault") == vault) and (kinds is None or n.get("kind") in kinds)]
    if wanted in by_id and by_id[wanted] in pool:
        return by_id[wanted]
    w = fold(wanted).strip("/")
    for test in (lambda n: fold(doc_path(by_id, n)) == w,
                 lambda n: fold(n.get("name")) == w,
                 lambda n: fold(doc_path(by_id, n)).endswith(w),
                 lambda n: w in fold(n.get("name"))):
        found = [n for n in pool if test(n)]
        if len(found) == 1:
            return found[0]
        if len(found) > 1:
            raise NxError(f"'{wanted}' matches several pages: " + "; ".join(f"{n['id']} {n.get('vault')}:{doc_path(by_id, n)}" for n in found[:8]) + ". Use the id or the full path")
    raise NxError(f"No wiki page or folder '{wanted}'" + (f" in {vault}" if vault else ""))


def _descendants(nodes: list[dict], node_id: str) -> list[dict]:
    out, stack = [], [node_id]
    while stack:
        pid = stack.pop()
        kids = [n for n in nodes if n.get("parentId") == pid]
        out += kids
        stack += [k["id"] for k in kids]
    return out


def _ensure_folder(nodes: list[dict], vault: str, path: str, me_id: str, dry: bool, created: list[dict]) -> str | None:
    """The folder at "A/B/C" in a vault, created (like mkdir -p) when missing. None = top level."""
    parent = None
    for name in [p.strip() for p in (path or "").strip("/").split("/") if p.strip()]:
        hit = next((n for n in nodes if n.get("vault") == vault and n.get("parentId") == parent and n.get("kind") == "folder" and fold(n.get("name")) == fold(name)), None)
        if hit is None:
            stamp = now_iso()
            hit = {"id": new_id("w-"), "vault": vault, "parentId": parent, "kind": "folder", "name": name, "content": "", "createdAt": stamp, "updatedAt": stamp, "updatedBy": me_id}
            if not dry:
                api("POST", "/data/wiki", hit)
            nodes.append(hit)
            created.append(hit)
        parent = hit["id"]
    return parent


def cmd_docs(args) -> None:
    me = api("GET", "/me")
    nodes = wiki_nodes()
    by_id = {n["id"]: n for n in nodes}
    if args.vault and fold(args.vault) != "all":
        v = resolve_vault(me, args.vault)["tenantId"]
        nodes = [n for n in nodes if n.get("vault") == v]
    if args.search:
        w = fold(args.search)
        nodes = [n for n in nodes if w in fold(n.get("name")) or (args.content and w in fold(n.get("content")))]
    names = {t["tenantId"]: t["name"] for t in me["tenants"]}
    names[SHARED] = "Shared"
    rows = sorted(nodes, key=lambda n: (names.get(n.get("vault"), n.get("vault")), fold(doc_path(by_id, n))))
    if not rows:
        print("No pages match.")
        return
    for n in rows:
        print(f"{n['id']} [{DOC_KINDS.get(n.get('kind'), n.get('kind'))}] {names.get(n.get('vault'), n.get('vault'))}: {doc_path(by_id, n)}")


def cmd_doc(args) -> None:
    me = api("GET", "/me")
    nodes = wiki_nodes()
    by_id = {n["id"]: n for n in nodes}
    vault = resolve_vault(me, args.vault)["tenantId"] if args.vault else None
    n = find_doc(nodes, args.page, vault)
    out = {"id": n["id"], "vault": "Shared" if n.get("vault") == SHARED else tenant_name(me, n.get("vault")), "path": doc_path(by_id, n),
           "kind": DOC_KINDS.get(n.get("kind"), n.get("kind")), "updatedAt": n.get("updatedAt"), "url": doc_link(n["id"])}
    if n.get("kind") == "folder":
        out["inside"] = [f"{k['id']} [{DOC_KINDS.get(k.get('kind'))}] {k.get('name')}" for k in nodes if k.get("parentId") == n["id"]]
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return
    if n.get("kind") != "markdown":
        out["note"] = "Drawings and files are edited in the web app; only Markdown pages are shown here"
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return
    print(json.dumps(out, indent=2, ensure_ascii=False))
    print("-----")
    print(n.get("content", ""))


def _content_of(spec: dict) -> str | None:
    if "content" in spec:
        return str(spec["content"])
    if spec.get("contentFile"):
        with open(os.path.expanduser(spec["contentFile"]), encoding="utf-8") as f:
            return f.read()
    return None


def cmd_doc_create(args) -> None:
    spec = read_json(args.plan)
    me = api("GET", "/me")
    if not spec.get("vault") and not spec.get("tenant"):
        raise NxError('Say which wiki: "vault": "Acme" (a tenant) or "shared"')
    v = resolve_vault(me, spec.get("vault") or spec.get("tenant"))
    if v["tenantId"] != SHARED:
        require_write(v)
    name = str(spec.get("name") or "").strip()
    if not name or "/" in name:
        raise NxError('A page needs a "name" (no "/": put folders in "folder")')
    kind = spec.get("kind", "markdown")
    if kind not in ("markdown", "folder"):
        raise NxError('kind is "markdown" (a page) or "folder"; drawings and files are made in the web app')
    nodes = wiki_nodes()
    created: list[dict] = []
    parent = _ensure_folder(nodes, v["tenantId"], spec.get("folder", ""), me["id"], args.dry_run, created)
    dup = next((n for n in nodes if n.get("vault") == v["tenantId"] and n.get("parentId") == parent and n.get("kind") == kind and fold(n.get("name")) == fold(name)), None)
    if dup:
        raise NxError(f"'{name}' already exists there ({dup['id']}): use doc-update")
    content = _content_of(spec)
    if content is None:
        content = "" if kind == "folder" else f"# {name}\n"
    stamp = now_iso()
    doc = {"id": new_id("w-"), "vault": v["tenantId"], "parentId": parent, "kind": kind, "name": name,
           "content": "" if kind == "folder" else content, "createdAt": stamp, "updatedAt": stamp, "updatedBy": me["id"]}
    by_id = {n["id"]: n for n in nodes}
    summary = {"vault": v["name"], "path": doc_path({**by_id, doc["id"]: doc}, doc), "kind": DOC_KINDS[kind],
               "foldersCreated": [c["name"] for c in created], "characters": len(doc["content"])}
    if args.dry_run:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return
    api("POST", "/data/wiki", doc)
    print(json.dumps({**summary, "id": doc["id"], "url": doc_link(doc["id"])}, indent=2, ensure_ascii=False))


def cmd_doc_update(args) -> None:
    spec = read_json(args.plan)
    if not spec.get("doc"):
        raise NxError('Say which page: "doc": "<id>" or "Folder/Page"')
    me = api("GET", "/me")
    nodes = wiki_nodes()
    by_id = {n["id"]: n for n in nodes}
    in_vault = resolve_vault(me, spec["vault"])["tenantId"] if spec.get("vault") else None
    n = find_doc(nodes, str(spec["doc"]), in_vault)
    doc = dict(n)
    changed: list[str] = []
    content = _content_of(spec)
    if content is not None or spec.get("append"):
        if n.get("kind") != "markdown":
            raise NxError("Only Markdown pages can be edited here (drawings and files: web app)")
        new = content if content is not None else n.get("content", "")
        if spec.get("append"):
            new = new.rstrip("\n") + "\n\n" + str(spec["append"]).strip("\n") + "\n"
        if new != n.get("content", ""):
            doc["content"] = new
            changed.append("content")
    if spec.get("name") and str(spec["name"]).strip() != n.get("name"):
        name = str(spec["name"]).strip()
        if "/" in name:
            raise NxError('A name has no "/": use "folder" to move it')
        # Like the web app: a page whose heading is its name keeps them in sync.
        old_head = f"# {n.get('name')}"
        body = doc.get("content") or ""
        if content is None and n.get("kind") == "markdown" and body.startswith(old_head + "\n"):
            doc["content"] = f"# {name}" + body[len(old_head):]
            if "content" not in changed:
                changed.append("content")
        doc["name"] = name
        changed.append("name")
    created: list[dict] = []
    moved_vault = None
    if "folder" in spec or spec.get("toVault"):
        to_vault = resolve_vault(me, spec["toVault"]) if spec.get("toVault") else None
        if to_vault and to_vault["tenantId"] != SHARED:
            require_write(to_vault)
        vault_id = to_vault["tenantId"] if to_vault else n["vault"]
        parent = _ensure_folder(nodes, vault_id, spec.get("folder", "") if "folder" in spec else (doc_path(by_id, by_id[n["parentId"]]) if n.get("parentId") and not to_vault else ""), me["id"], args.dry_run, created)
        if parent == n["id"] or parent in {d["id"] for d in _descendants(nodes, n["id"])}:
            raise NxError("A folder can't go inside itself")
        if (vault_id, parent) != (n["vault"], n.get("parentId")):
            doc.update({"vault": vault_id, "parentId": parent})
            changed.append("moved")
            if vault_id != n["vault"]:
                moved_vault = vault_id
    if not changed:
        raise NxError('Nothing to change: give "content", "contentFile", "append", "name", "folder" or "toVault"')
    clash = next((x for x in nodes if x["id"] != n["id"] and x.get("vault") == doc["vault"] and x.get("parentId") == doc.get("parentId") and x.get("kind") == doc.get("kind") and fold(x.get("name")) == fold(doc["name"])), None)
    if clash:
        raise NxError(f"There's already a '{doc['name']}' there ({clash['id']})")
    doc["updatedAt"] = now_iso()
    doc["updatedBy"] = me["id"]
    summary = {"id": n["id"], "before": doc_path(by_id, n), "after": doc_path({**by_id, n["id"]: doc}, doc), "changes": changed, "foldersCreated": [c["name"] for c in created]}
    if "content" in changed:
        summary["characters"] = {"before": len(n.get("content") or ""), "after": len(doc["content"])}
    if args.dry_run:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return
    api("PUT", f"/data/wiki/{n['id']}", doc)
    if moved_vault:  # what's inside a folder follows it to the other wiki
        for d in _descendants(nodes, n["id"]):
            api("PUT", f"/data/wiki/{d['id']}", {**d, "vault": moved_vault})
    print(json.dumps({**summary, "url": doc_link(n["id"])}, indent=2, ensure_ascii=False))


def cmd_doc_delete(args) -> None:
    me = api("GET", "/me")
    nodes = wiki_nodes()
    by_id = {n["id"]: n for n in nodes}
    vault = resolve_vault(me, args.vault)["tenantId"] if args.vault else None
    n = find_doc(nodes, args.page, vault)
    inside = _descendants(nodes, n["id"])
    summary = {"delete": doc_path(by_id, n), "id": n["id"], "kind": DOC_KINDS.get(n.get("kind")), "alsoDeleted": [doc_path(by_id, d) for d in inside],
               "warning": "Permanent: the wiki has no trash; this can't be undone."}
    if args.dry_run:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return
    for d in reversed(inside):  # children first: never leaves orphans
        api("DELETE", f"/data/wiki/{d['id']}")
    api("DELETE", f"/data/wiki/{n['id']}")
    print(json.dumps({"deleted": summary["delete"], "alsoDeleted": len(inside)}, indent=2, ensure_ascii=False))


# ------------------------------------------------------------------ main


def main() -> int:
    p = argparse.ArgumentParser(prog="nx", description="Negentropix from the command line")
    sub = p.add_subparsers(dest="cmd")
    lg = sub.add_parser("login", help="save your API token on this computer")
    lg.add_argument("--prompt", action="store_true", help="ask for it instead of reading the clipboard")
    lg.set_defaults(fn=cmd_login)
    sub.add_parser("logout").set_defaults(fn=cmd_logout)
    sub.add_parser("update", help="git pull this skill").set_defaults(fn=cmd_update)
    sub.add_parser("me").set_defaults(fn=cmd_me)
    c = sub.add_parser("context")
    c.add_argument("tenant")
    c.set_defaults(fn=cmd_context)
    ls = sub.add_parser("list")
    ls.add_argument("tenant")
    ls.add_argument("--sprint")
    ls.add_argument("--mine", action="store_true")
    ls.add_argument("--open", action="store_true")
    ls.add_argument("--type", choices=sorted(TYPES))
    ls.set_defaults(fn=cmd_list)
    ev = sub.add_parser("events")
    ev.add_argument("tenant")
    ev.add_argument("--from", dest="from_", help="YYYY-MM-DD: events that end on or after this day")
    ev.add_argument("--to", help="YYYY-MM-DD: events that start on or before this day")
    ev.add_argument("--search", help="part of the title")
    ev.set_defaults(fn=cmd_events)
    for name, fn, what in (("create", cmd_create, "work items plan"), ("event", cmd_event, "event"), ("event-update", cmd_event_update, "event change"),
                           ("case-create", cmd_case_create, "new ticket"), ("case-update", cmd_case_update, "ticket update"),
                           ("doc-create", cmd_doc_create, "new wiki page"), ("doc-update", cmd_doc_update, "wiki page change")):
        sp = sub.add_parser(name)
        sp.add_argument("plan", help=f"{what} as a JSON file, or - for stdin")
        sp.add_argument("--dry-run", action="store_true", help="resolve names and show what would change; change nothing")
        sp.set_defaults(fn=fn)
    cs = sub.add_parser("case")
    cs.add_argument("number")
    cs.add_argument("--tenant")
    cs.add_argument("--notes", type=int, default=5, help="how many recent notes to show")
    cs.set_defaults(fn=cmd_case)
    cl = sub.add_parser("cases")
    cl.add_argument("tenant")
    cl.add_argument("--open", action="store_true", help="not closed or on hold")
    cl.add_argument("--mine", action="store_true")
    cl.add_argument("--search", help="part of the number, title or customer")
    cl.set_defaults(fn=cmd_cases)
    cd = sub.add_parser("case-delete")
    cd.add_argument("number")
    cd.add_argument("--tenant")
    cd.add_argument("--dry-run", action="store_true", help="show what would be deleted")
    cd.set_defaults(fn=cmd_case_delete)
    dl = sub.add_parser("docs")
    dl.add_argument("vault", nargs="?", help='a tenant, "shared" or "all" (default)')
    dl.add_argument("--search", help="part of the name")
    dl.add_argument("--content", action="store_true", help="--search also looks inside the pages")
    dl.set_defaults(fn=cmd_docs)
    for name, fn in (("doc", cmd_doc), ("doc-delete", cmd_doc_delete)):
        sp = sub.add_parser(name)
        sp.add_argument("page", help="id, path (Folder/Page) or unique name")
        sp.add_argument("--vault", help='a tenant or "shared"')
        if name == "doc-delete":
            sp.add_argument("--dry-run", action="store_true", help="show what would be deleted")
        sp.set_defaults(fn=fn)
    args = p.parse_args()
    if not getattr(args, "fn", None):
        p.print_help()
        return 1
    try:
        args.fn(args)
    except NxError as e:
        print(f"nx: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
