# negentropix-tasks

A skill for **Claude Code** and **OpenAI Codex** that works with [Negentropix](https://negentropix.app)
from the chat:

- create User Stories, Features and Tasks, and **assign them to someone by name**;
- schedule and edit **calendar events** and invite people;
- **tickets**: list, create, read, update (fields, GCI, status, devices, notes, annotations) and delete;
- **documentation**: list, read, create, edit, move and delete **wiki pages and folders**;
- list what's in a sprint.

The skill keeps itself up to date: the first thing the agent does in a session is `nx update`
(a `git pull` of the skill's folder).

It's a `SKILL.md`, which the agent reads, plus `scripts/nx.py`, which talks to the Negentropix API.
The script needs Python 3.8 or newer and only the standard library. If Python is missing,
`scripts/setup.sh` or `scripts/setup.ps1` installs it (see step 2).

## 1. Install

Clone it into the folder your agent reads skills from.

| Agent | macOS / Linux | Windows (PowerShell) |
|---|---|---|
| Codex (current) | `~/.agents/skills/negentropix-tasks` | `$HOME\.agents\skills\negentropix-tasks` |
| Codex (older) | `~/.codex/skills/negentropix-tasks` | `$HOME\.codex\skills\negentropix-tasks` |
| Claude Code | `~/.claude/skills/negentropix-tasks` | `$HOME\.claude\skills\negentropix-tasks` |

```bash
# Codex on macOS / Linux
git clone https://github.com/angel-crack/negentropix-tasks ~/.agents/skills/negentropix-tasks
```

```powershell
# Codex on Windows
git clone https://github.com/angel-crack/negentropix-tasks "$HOME\.agents\skills\negentropix-tasks"
```

Restart Codex (or Claude Code) so it finds the skill. In Codex, `/skills` lists it.

## 2. Python

The script needs Python 3.8 or newer. The agent checks for it on its own and offers to install it,
or you can do it yourself from the skill's folder:

```bash
sh scripts/setup.sh                                           # macOS / Linux
```

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1     # Windows
```

If Python is already there, it just confirms it. If not, it installs it:

- **Windows:** with winget, for your user only, no admin needed. It also installs `tzdata`.
- **macOS:** with Homebrew, or with Apple's Command Line Tools.
- **Linux:** with apt, dnf, pacman or your distro's package manager.

It ends by printing the command to run `nx` with.

## 3. Your token (once per computer)

1. Sign in at **negentropix.app** → **Settings → Integrations → API tokens → Create token**.
   Give it a name like "Codex · my laptop", then click **Copy**.
2. In a terminal, from the skill's folder, run:

   ```bash
   python3 scripts/nx.py login      # Windows: py scripts\nx.py login
   ```

   It reads the token from the clipboard; if the clipboard doesn't hold one, it asks for it with hidden
   input. It checks the token against the server and saves it:
   - **macOS:** in the Keychain.
   - **Windows:** in `%APPDATA%\negentropix\token`.
   - **Linux:** in `~/.config/negentropix/token`, readable only by you.
3. Check it works: `python3 scripts/nx.py me` shows your name and your tenants.

Never paste the token into the chat. To stop using it on a computer, run `nx.py logout`. To revoke it
everywhere, do it in **Settings → API tokens**.

## 4. Use it

Talk to the agent normally:

- "Créame una user story en Acme para el upgrade de CUCM con 4 tasks, asígnale las de pruebas a María"
- "Agéndame una ventana de mantenimiento el viernes 22:00–23:30 con María, ligada al CS0001234"
- "Actualiza el GCI del CS0001234: current status escalado al vendor, action plan recolectar logs"
- "Agrega una nota al caso 1234: el cliente confirma que persiste"
- "Abre el ticket CS0001234 en Acme, severidad 2, para David: los teléfonos del sitio B no registran"
- "Documenta en el wiki de Rutgers, en Runbooks/CUCM, los pasos del upgrade de Camden"
- "¿Qué tengo abierto en el sprint activo?"

The agent shows you a draft first and only writes to Negentropix after you say yes.
Every action uses your account and your roles: in a tenant where you're a viewer, everything is read-only.

## Update

The agent runs `nx update` (a `git pull` of the skill's folder) at the start of every session, and
re-reads `SKILL.md` when it changed. To do it by hand:

```bash
python3 ~/.agents/skills/negentropix-tasks/scripts/nx.py update
```

## Commands (reference)

```text
nx login | logout | me
nx context <tenant>
nx list <tenant> [--sprint active|next|backlog|<name>] [--mine] [--open] [--type story|task|bug|feature]
nx create <plan.json> [--dry-run]
nx event <event.json> [--dry-run]
nx events <tenant> [--from D] [--to D] [--search text]
nx event-update <update.json> [--dry-run]
nx update
nx cases <tenant> [--open] [--mine] [--search text]
nx case <number> [--tenant T]
nx case-create <ticket.json> [--dry-run]
nx case-update <update.json> [--dry-run]
nx case-delete <number> [--tenant T] [--dry-run]
nx docs [tenant|shared|all] [--search text] [--content]
nx doc <id|Folder/Page> [--vault V]
nx doc-create <page.json> [--dry-run]
nx doc-update <change.json> [--dry-run]
nx doc-delete <id|Folder/Page> [--vault V] [--dry-run]
```

The JSON formats are in [SKILL.md](SKILL.md).
