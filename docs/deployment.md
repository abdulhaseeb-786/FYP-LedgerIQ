# Deploying LedgerIQ

Written for the person who installs it, which in a small practice is usually
the same person who will use it.

## What it needs

| | Minimum | Comfortable |
|---|---|---|
| Windows | 10 (64-bit) | 11 |
| Memory | 8 GB | 16 GB |
| Disk | 2 GB, plus room for client documents | 20 GB |
| Network | none | none |

A GPU is needed only for reading scans. Everything else — spreadsheets, PDFs
with a text layer, every solver, the whole statutory compiler — runs on the
processor. On-device scanning wants an NVIDIA card with 4 GB of memory or more.

**No internet connection is required, at install or afterwards.** That is the
point of the product, not an accident of it.

## Day one

### 1. Install

Run the installer. It does not need administrator rights unless you change the
install location to a protected folder.

Data is kept in `%LOCALAPPDATA%\LedgerIQ` — the database, uploaded
documents, exports and logs. That folder is what gets backed up.

### 2. Create the first account

Open a Command Prompt in the installation folder:

```
ledgeriq-backend.exe bootstrap --email you@firm.pk --name "Your Name"
```

It prints a one-time password. That is the only time it is shown; it must be
replaced at first sign-in.

`bootstrap` refuses to run once any account exists. Otherwise it would be a
permanent way into every installation for anyone who can run the binary.

### 3. Install the licence

```
ledgeriq-backend.exe licence path\to\licence.json
```

The application runs unlicensed, with a banner. Nothing is disabled. That is
deliberate: locking a firm out mid-audit over a renewal delay costs more than
it protects.

### 4. Check the installation

```
ledgeriq-backend.exe doctor
```

Reports the version, reference data versions, disk space, licence state and
anything wrong, and exits non-zero if there is a problem. Run it after every
upgrade.

### 5. Set up backups

```
ledgeriq-backend.exe backup D:\backups
```

Writes one dated archive containing the database and every uploaded document.
The database is copied through SQLite's own backup interface rather than by
copying the file — a live SQLite file in WAL mode copied naively restores to a
state that never existed.

Schedule it daily with Task Scheduler. Keep the archives somewhere that is not
the machine they came from.

To restore:

```
ledgeriq-backend.exe restore D:\backups\ledgeriq-backup-20250630-020000.tar.gz
```

The current state is moved aside rather than deleted, so a restore run against
the wrong installation is recoverable.

## Adding people

Sign in, then **Users** (administrators only). Creating an account issues a
one-time password shown once; give it to the person directly. You never choose
a password on someone else's behalf.

Two role systems, answering different questions:

**Installation role** — may this person administer the software?

| | |
|---|---|
| `member` | ordinary staff |
| `admin` | manages users and the licence |

**Engagement role** — may this person touch this client's file?

| | Can |
|---|---|
| `viewer` | read the file and export the pack; change nothing |
| `preparer` | upload, map the chart, correct figures, run reconciliations |
| `reviewer` | everything a preparer can, plus clear exceptions and staff the engagement |
| `partner` | everything, plus sign the file off and reopen it |

**An administrator is not automatically on any engagement.** Managing the
installation and being cleared to read a client file are different things, and
firms have conflict-of-interest walls that conflating them would breach. An
administrator who needs access adds themselves, and that appears in the audit
trail.

Someone with no role on an engagement is told it does not exist. A firm's
client list is itself confidential.

## Upgrading

1. Take a backup.
2. Run the new installer over the old one.
3. Run `doctor`.

The database is migrated automatically on first start, and a copy of the
previous database is kept alongside it before anything is changed. A database
written by a *newer* version is refused rather than downgraded — install the
newer version, or restore the backup taken before the upgrade.

## Where things are

| | |
|---|---|
| Database | `%LOCALAPPDATA%\LedgerIQ\ledgeriq.db` |
| Uploaded documents | `…\uploads\<engagement id>\` |
| Exported packs | `…\exports\` |
| Logs | `…\logs\ledgeriq.log` (rotating, 5 × 10 MB) |
| Licence | `…\licence.json` |

Move the lot with `LEDGERIQ_STORAGE_DIR`.

## Configuration

Environment variables, all optional.

| Variable | Default | |
|---|---|---|
| `LEDGERIQ_STORAGE_DIR` | per-user app data | Where everything is kept |
| `LEDGERIQ_DATABASE_URL` | SQLite in storage | Point at PostgreSQL if a firm wants a shared database |
| `LEDGERIQ_ALLOW_VISION` | `1` | On-device scanning |
| `LEDGERIQ_VISION_MODEL` | see `doctor` | Which checkpoint to load |
| `LEDGERIQ_SEMANTIC_MATCHING` | `1` | Sentence embeddings for account mapping |
| `LEDGERIQ_TAXONOMY` | `fifth_schedule` | Reporting standard |
| `LEDGERIQ_JURISDICTION` | `pakistan` | Tax rate tables |
| `LEDGERIQ_LOG_LEVEL` | `INFO` | |
| `LEDGERIQ_EXPOSE_DOCS` | `0` | Interactive API documentation |
| `LEDGERIQ_ALLOW_NETWORK_BINDING` | `0` | See below |

## Putting it on a network

The default is loopback only, and the launcher refuses to bind anything else
until you set `LEDGERIQ_ALLOW_NETWORK_BINDING=1`. That flag is not a security
control — it is an acknowledgement that from that point TLS and access to the
port are your responsibility.

If you do it:

- Put it behind a reverse proxy that terminates TLS. The application speaks
  plain HTTP and has no certificate handling of its own.
- Set `LEDGERIQ_CORS_ORIGINS` to the exact origin the interface is served from.
- Consider PostgreSQL rather than SQLite once more than a handful of people are
  working at once.

## When something goes wrong

Every error the interface shows carries a reference code. Quote it — it appears
in the logs against the request that produced it.

```
ledgeriq-backend.exe support-bundle D:\
```

Collects the logs and the configuration. **It deliberately contains no client
data**: not the database, not uploaded documents, not exports. A support bundle
gets emailed, and a ledger must not leave the building inside one.

Common things:

| | |
|---|---|
| "another operation is running on this engagement" | Someone else is compiling or uploading. Locks expire after five minutes. |
| "this engagement has been finalised" | Reopen it — a partner can, with a reason. |
| "the columns in this document could not be identified" | The working file needs a header row naming its columns. |
| Backend will not start | Another copy is running, or port 8000 is taken. Check with `doctor`. |
