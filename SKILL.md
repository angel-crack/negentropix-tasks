---
name: negentropix-tasks
description: Work with Negentropix (negentropix.app) straight from the chat through its API — create User Stories, Features and Tasks and assign them to someone by name, schedule and edit calendar events with attendees, create, read, update and delete tickets (cases) — their fields, GCI, status, devices, notes and annotations — and create, read, edit, move and delete documentation (wiki pages and folders). Use whenever the user says things like "ponme esto como tarea", "créame una user story con tasks y asígnasela a María", "agéndame una reunión el jueves a las 3 con …", "abre un ticket CS0001234", "actualiza el GCI del CS0001234", "agrega una nota al caso …", "documenta esto en el wiki", "¿qué dice la página de …?", "¿qué tengo en el sprint?", or /negentropix-tasks — instead of driving the website in a browser.
---

# Negentropix from the chat

Everything goes through `scripts/nx.py` in this skill's folder (Python 3.8+, standard library only;
macOS, Windows and Linux). Below, `nx` means `python3 <this skill's folder>/scripts/nx.py`
(on Windows `py` or `python` instead of `python3`).

## First: update the skill

**Before anything else in a session, run `nx update`** (a `git pull` of this skill's folder). It
prints a JSON `status`:

- `up-to-date` → go on.
- `updated` → if `reloadSkill` is `true`, **read this SKILL.md again** before going on: the
  instructions changed. Tell the user in one line that the skill was updated (`changes`).
- `offline`, `not-updated` or `skipped` → go on with the version already here and mention the
  `reason` in one line (e.g. no network, local changes in the folder, not a git clone). Never
  `git reset`, `stash` or discard anything in the skill folder to force the update.

Run it once per session, not before every command.

```bash
nx update                               # git pull this skill (first, once per session)
nx me                                   # who am I, my tenants and roles
nx context <tenant>                     # projects, open sprints, people of a tenant (JSON)
nx list <tenant> --sprint active --open # items, with who they're assigned to
nx create plan.json [--dry-run]         # work items
nx event event.json [--dry-run]         # a calendar event with attendees
nx events <tenant> [--from D] [--to D] [--search text]   # events with their ids
nx event-update update.json [--dry-run] # change an event: time, details, attendees, links
nx cases <tenant> [--open] [--mine] [--search text]   # tickets
nx case CS0001234                       # a ticket: status, GCI, latest notes
nx case-create ticket.json [--dry-run]  # a new ticket
nx case-update update.json [--dry-run]  # a ticket's fields, GCI, status, devices, notes, annotations
nx case-delete CS0001234 [--dry-run]    # delete a ticket for good
nx docs [tenant|shared|all] [--search text] [--content]   # wiki pages and folders
nx doc <id|Folder/Page> [--vault V]     # read a wiki page
nx doc-create page.json [--dry-run]     # a new wiki page or folder
nx doc-update change.json [--dry-run]   # rewrite, append to, rename or move a page
nx doc-delete <id|Folder/Page> [--vault V] [--dry-run]   # delete a page/folder for good
```

Answer in the user's language. **Titles, descriptions and notes follow what the user writes**
(Spanish is fine). Descriptions, notes and GCI sections are Markdown; a line `[ ] something` is a
to-do the user can tick in the app.

**Drafted messages** (an email or chat text put in a description, note or event — in any language)
**never end with a sign-off or the sender's name**: no "Thanks, David", "Best,", "Saludos, Angel".
Stop at the last line of content.

## Python (check before the first command)

`nx` needs Python 3.8+. Before the first `nx` command in a session, run the setup check from this
skill's folder — it only prints the command to use when Python is already there:

- macOS / Linux: `sh scripts/setup.sh --check`
- Windows (PowerShell): `powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -Check`

It ends with `Run nx with: <command>` — use exactly that command as `nx` (on Windows it is often
`py -3 …\nx.py`). If it says Python was not found:

1. Tell the user and ask to install it ("Python no está instalado; ¿lo instalo?"). Installing
   software changes their computer: wait for a yes.
2. Run the same script **without** `--check` / `-Check`. It installs Python with what the system has:
   winget on Windows (per user, no admin), Homebrew or Apple's Command Line Tools on macOS, and
   apt / dnf / yum / pacman / zypper / apk on Linux (may ask for the sudo password — let the user type it).
   On Windows it also installs `tzdata` (time zones for events).
3. If it says to open a new terminal or to finish an installer window (macOS Command Line Tools),
   tell the user, then run the check again.
4. If nothing works, point to https://www.python.org/downloads/ ("Add python.exe to PATH" on Windows).

## The token (first use)

`nx` acts as the user through a personal API token. If a command says "No API token" or "401", ask
the user to:

1. Open **negentropix.app → Settings → Integrations → API tokens → Create token**, and click **Copy**.
2. Run in their own terminal: `python3 <skill folder>/scripts/nx.py login`.
   It reads the token from the clipboard (or asks for it, hidden), checks it, and stores it:
   macOS Keychain, or a private file (`~/.config/negentropix/token`, `%APPDATA%\negentropix\token`).

Never ask for the token in the chat, never print it, never put it in a file, a command line or a URL.
`NEGENTROPIX_TOKEN` in the environment also works (e.g. a CI or a sandbox without a home folder).

## The flow for anything that writes

1. **Gather**: which tenant (ask if it isn't obvious), then `nx context <tenant>` for the real
   projects, sprints and **people** (names to assign or invite).
2. **Draft** from the conversation. Concrete, checkable tasks; commands, links and acceptance
   criteria in the descriptions. Effort in **minutes** (15, 30, 60…).
3. **Show the draft** in a few lines or a short table and ask "¿Lo creo así?". Writing to Negentropix
   is outward-facing: wait for a yes. If the user's message already said exactly what to do and
   where, that is the yes.
4. Write the JSON to a temporary file, run with `--dry-run` (catches unknown names), then for real.
5. **Report** what `nx` printed: numbers, links, who it's assigned to or who's invited.

## Work items — `nx create plan.json`

```json
{
  "tenant": "Acme",
  "sprint": "active",
  "assignee": "me",
  "tags": ["claude-code"],
  "priority": 3,
  "story": {
    "title": "Probar responsive web e iOS",
    "description": "Como desarrollador quiero…\n\n**Criterios de aceptación**\n- [ ] …",
    "effort": 180
  },
  "tasks": [
    {"title": "Instalar Playwright", "effort": 15, "project": "WEB"},
    {"title": "Probar en 3 simuladores", "effort": 60, "project": "IOS", "assignee": "Maria", "priority": 2},
    {"title": "Revisar logs del caso", "effort": 30, "case": "CS0001234"}
  ]
}
```

- **Assigning**: `assignee` is `"me"`, a person's full name, first name, part of it, or email
  (accents don't matter: "maria" = "María"), or `"none"`. Only people with access to that tenant;
  an ambiguous name stops with the candidates — ask the user which one.
- Top-level `sprint`, `project`, `assignee`, `tags`, `priority`, `status` are defaults; any item
  overrides them (tags are merged).
- `sprint`: `"active"`, `"next"`, `"backlog"` (or omit), or a sprint name.
- `project`: key, name or id. `priority`: 1 Critical, 2 High, 3 Medium, 4 Low.
  `status`: new, committed, inProgress, done, onHold (parked: off the board, listed apart). `effort`: minutes.
- `case`: links the item to a ticket by its number.
- `story.type` may be `"feature"` or `"bug"`. **Tasks under an existing item**: drop `story`, add
  `"parent": 161`. **Loose tasks**: only `tasks`.

## Calendar events — `nx event event.json`

```json
{
  "tenant": "Acme",
  "title": "Upgrade window",
  "kind": "maintenance",
  "start": "2026-12-11 22:00",
  "duration": 90,
  "timeZone": "America/Bogota",
  "attendees": ["me", "Maria"],
  "location": "Webex",
  "description": "- [ ] Backup\n- [ ] Upgrade",
  "case": "CS0001234"
}
```

- `kind`: meeting, maintenance, followUp, deadline, reminder.
- `start` is `YYYY-MM-DD HH:MM` in `timeZone` (an IANA name), or in this computer's local time when
  `timeZone` is missing. Give `end` or `duration` (minutes, default 30).
  All day: `"allDay": true`, `start`/`end` as `YYYY-MM-DD` (`end` = last day, inclusive).
- `attendees`: names like `assignee` (default `["me"]`). They get the invitation in the app
  (push notification) and in Google Calendar when they connected it.
- Optional: `case` (ticket number) or `item` (item number) links it — the ticket/item history gets
  "Event scheduled: …"; `reminders` in minutes before (e.g. `[15, 60]`).
- Relative dates ("el jueves a las 3"): work out the exact date first and say it back in the draft.

## Editing events — `nx events` and `nx event-update update.json`

`nx events rutgers --from 2026-12-10 --to 2026-12-11 --search touchpoint` lists events as
`ev-… [kind] title · when · attendees · → links`. Find the id there first.

```json
{
  "event": "ev-13dd35c1604041",
  "item": 190,
  "start": "2026-12-11 11:00",
  "duration": 45,
  "addAttendees": ["David"],
  "location": "Zoom"
}
```

- `event`: the id, or a unique part of the title; `"on": "YYYY-MM-DD"` keeps only events on that
  day, `"tenant"` only that tenant's.
- Only the fields given change: `title`, `kind`, `location`, `description`, `reminders`,
  `start` / `end` / `duration` / `allDay` / `timeZone` (a new start keeps the length).
- `attendees` replaces the list; `addAttendees` / `removeAttendees` adjust it.
- `case` / `item` link the event (their timeline gets "Event scheduled" / "Linked event");
  `unlinkCase` / `unlinkItem` remove a link ("Unlinked event"). A new time is logged as
  "Event rescheduled" on the items/tickets already linked.
- **Repeating events**: links and attendees apply to the series. Anything else needs
  `"scope": "all"` (whole series) or `"scope": "this"` + `"occurrence": "YYYY-MM-DD"` (that day is
  detached into its own event, like the web app). "This and following" is only in the web app.
- Always `--dry-run` first and show the changes; editing is outward-facing (attendees get the update
  and Google Calendar syncs).

## Tickets — `nx cases`, `nx case`, `nx case-create`, `nx case-update`, `nx case-delete`

`nx cases <tenant> --open` lists tickets as `NUMBER [status · severity] title → owner · customer`
(`--mine`, `--search amgen`). `nx case CS0001234` shows one: status, severity, owner, the three GCI
sections and the latest notes. Read it before rewriting the GCI, so a section is updated, not
overwritten blindly.

**Create** — `nx case-create ticket.json`:

```json
{
  "tenant": "Acme",
  "number": "CS0001234",
  "title": "Phones not registering in site B",
  "customer": "Acme Corp",
  "severity": 2,
  "owner": "David",
  "type": "case",
  "externalUrl": "https://acme.service-now.com/…",
  "devices": ["cucm-pub.acme.com", {"fqdn": "cucm-sub1.acme.com", "role": "Subscriber"}],
  "problemDescription": "Since 9:00 phones in site B show Registering…",
  "note": "Opened from the customer's email."
}
```

- Required: `tenant`, `number`, `title`. The number must be new in that tenant (it stops and links
  the existing one: use `case-update`).
- `type`: case, csTask, pagerDuty, ritm, incident, change. Omitted, it's guessed from the number
  (CSTASK…, RITM…, INC…, CHG…, otherwise case). `severity` 1–4 or "S2" (default 3). `status` default
  open. `owner` like `assignee` (default me). Optional `gci` (the three sections), `note(s)`,
  `annotation(s)`.

**Update** — `nx case-update update.json`:

```json
{
  "case": "CS0001234",
  "gci": {
    "currentStatus": "Escalated to the vendor (SR 12345).",
    "actionPlan": "[ ] Collect debugs\n[ ] Retest with the customer on Monday"
  },
  "status": "inProgress",
  "severity": 2,
  "owner": "Maria",
  "addDevices": ["cucm-sub2.acme.com"],
  "note": "Spoke with the customer: the issue persists after the reboot.",
  "annotation": "Root cause is likely the routing order."
}
```

- `case`: the number (a unique part of it works: `"1234"`); add `"tenant"` if two tenants share it.
- `gci`: any of `problemDescription`, `currentStatus`, `actionPlan`. Only the sections given change;
  the previous GCI is kept in the ticket's GCI history, and the timeline says "GCI updated".
- `status`: open, inProgress, waitingCustomer, monitoring, onHold, closed (logged like the web app).
  On Hold parks the ticket out of the list; the app's On Hold section brings it back.
- Fields: `title`, `customer`, `number` (renumber), `type`, `severity`, `owner`, `externalUrl`
  (`""` removes it), `addDevices` / `removeDevices` (by fqdn). Severity, owner, link and device
  changes are logged in the timeline like the web app.
- `note` / `annotation`: a string or a list. Notes are the working log; annotations are highlights.
- `--dry-run` shows the changes, the new GCI and the entries without saving.

**Delete** — `nx case-delete CS0001234`. **Permanent**: the ticket, its GCI history and notes are
gone. Always run `--dry-run` first, show what it prints (title, notes, linked items and events that
stay) and ask "¿Lo borro definitivamente?". Wait for a clear yes in the chat, even if the first
message asked for it. Suggest closing it instead (`"status": "closed"`) when the history matters.

## Documentation (wiki) — `nx docs`, `nx doc`, `nx doc-create`, `nx doc-update`, `nx doc-delete`

The wiki has one vault per tenant plus **Shared** (`"shared"`). Pages are Markdown (callouts like
`> [!tip]`, `[[Page name]]` links and `[ ]` to-dos work); drawings and files are only shown, not
edited, here.

- `nx docs rutgers --search cucm` lists `w-… [page|folder|drawing|file] Vault: Folder/Page`
  (`--content` also searches inside pages; no vault = all of them).
- `nx doc "Runbooks/CUCM upgrade" --vault rutgers` prints the page. A page is named by its id, its
  path or a unique part of its name. **Read a page before rewriting it.**

**Create** — `nx doc-create page.json`:

```json
{
  "vault": "Rutgers",
  "folder": "Runbooks/CUCM",
  "name": "Camden upgrade 15 SU5",
  "content": "# Camden upgrade 15 SU5\n\n## Steps\n- [ ] Backup\n- [ ] Switch version"
}
```

- `vault`: a tenant or `"shared"`. `folder`: a path; missing folders are created. `"kind": "folder"`
  makes just a folder. A long page can come from a file: `"contentFile": "/path/page.md"`.
  Without `content` the page starts with `# <name>`. A name already in that folder stops (use doc-update).

**Update** — `nx doc-update change.json` (only the fields given change):

```json
{ "doc": "Runbooks/CUCM/Camden upgrade 15 SU5", "vault": "Rutgers",
  "append": "## Result\nDone on 12/14, no issues." }
```

- `content` / `contentFile` replace the whole page; `append` adds at the end (safer for logs).
- `name` renames (the `# Title` follows when it matched the old name); `folder` moves it inside the
  vault (`""` = top level); `toVault` moves it, and what's inside a folder, to another vault.
- Rewriting a page someone wrote: show the `--dry-run` (characters before/after) and the new text
  first.

**Delete** — `nx doc-delete <page> --vault V`. **Permanent** (the wiki has no trash) and a folder
takes everything inside. Always `--dry-run` first, show the list it prints and wait for a clear yes.

## Reading

- `nx list <tenant> [--sprint active|next|backlog|<name>] [--mine] [--open] [--type story|task|bug|feature]`
  prints `#id [Type · status · estimate] title → assignee`. Summarise it; don't dump it.
- Links: items `https://negentropix.app/#/boards/<id>`, tickets `…/#/tickets/<id>`, wiki `…/#/wiki/<id>`, `…/#/calendar`.

## Limits

- The token has the user's roles: in a tenant where they're a viewer everything is read-only (403).
- Tokens can't manage tokens: that needs a real sign-in in the web app.
- Editing existing items or projects isn't in `nx` yet (use the web app). A 409 means
  someone saved the same thing meanwhile: run the command again.
- `NEGENTROPIX_URL=http://localhost:8011` points `nx` at a local development API.
