# Security

What this product defends against, how, and — as importantly — what it does
not. A firm's IT reviewer should be able to read this and know where the edges
are without reading the source.

## Threat model

The data at risk is a client's complete financial position, before it is
public. The realistic threats, in the order they actually occur:

1. **A lost or stolen laptop.** The most likely breach by a wide margin.
2. **An unlocked workstation** in a shared office.
3. **Staff seeing an engagement they should be walled off from** — a conflict
   of interest, a colleague's own company's accounts.
4. **A malicious document.** Client files arrive by email and are opened
   without thought.
5. **A departing employee** retaining access.

Explicitly *not* in the model: a determined attacker with administrator rights
on the machine. Nothing running as an ordinary user process defends against
that, and pretending otherwise leads to worse decisions elsewhere.

## Design decisions and their reasons

### Nothing leaves the machine

There is no telemetry, no crash reporting, no licence check-in, no model
download at runtime. The application makes no outbound network connection at
all. That is verifiable: run it with the network cable out.

The backend binds to `127.0.0.1` and refuses anything else until an operator
sets `LEDGERIQ_ALLOW_NETWORK_BINDING=1`, which is an acknowledgement that TLS
has become their responsibility.

### Passwords

scrypt, n=2^16, r=8, p=1 — 64 MB of memory and about 0.2 s per hash on the
target machine. From the standard library, so the installer carries no
compiled cryptography dependency that a firm's IT would have to whitelist.

argon2id would be marginally better; the packaging cost was judged not worth
it, and `verify` already dispatches on a scheme prefix so a migration would be
transparent to stored hashes.

Passwords are NFKC-normalised before hashing. Without that, the same password
typed on two keyboards can fail to match and the user is locked out of their
own account with no explanation.

Five failed attempts locks an account for fifteen minutes. Failures are
recorded on the user row rather than in memory, so restarting the application
does not reset an attack in progress.

Sign-in takes the same time and returns the same message whether the account
exists or the password was wrong. Distinguishing them hands an attacker a list
of valid accounts.

### Sessions

Opaque random tokens, not JWTs. A JWT cannot be revoked without building the
revocation list the JWT was meant to avoid, and this application needs
revocation: staff leave, laptops go missing, and a password change must end
every other session immediately.

Only the SHA-256 of a token is stored. A stolen database yields no working
sessions — which matters, because that database goes home in a bag.

Sessions expire after twelve hours absolutely and two hours idle. An unlocked
workstation left overnight is not still signed in.

### Authorisation

Checked in the service layer, not in the HTTP routes. A route that forgets is a
vulnerability; a service function that forgets is caught by its own test. Every
engagement operation resolves the caller's role on *that* engagement, not their
role in general.

Someone with no role on an engagement receives "not found", not "forbidden".
"Forbidden" would confirm the client exists to anyone who can guess an id.

An administrator is not implicitly on any engagement. See
[`deployment.md`](deployment.md).

The interface hides actions the user cannot perform. That is a courtesy, not a
control — the server checks every request regardless.

### Uploaded documents

Every upload is validated before anything expensive touches it
(`backend/ledgeriq/safety.py`):

| Attack | Defence |
|---|---|
| Path traversal in the filename | Reduced to a bare name; the resolved path is proved to be inside the storage root |
| Windows reserved names (`CON.csv`) | Renamed |
| An executable named `.csv` | Refused on its leading bytes |
| Type spoofing (a PDF named `.csv`) | Content and extension must agree |
| Zip bomb in an `.xlsx` | Declared expansion ratio and absolute size are checked before the archive is opened |
| Path traversal *inside* an archive | Entry names are inspected |
| Oversized upload | Enforced as the bytes arrive, not from the `Content-Length` header the client controls |

None of this makes an untrusted document safe to *execute*. It makes it safe to
parse, which is all the application ever does with one.

### Resource limits

Every ceiling is in `backend/ledgeriq/limits.py`. They exist because without
them some input makes the application hang or exhaust memory:

- Upload size, archive expansion, page counts, row counts.
- The error localiser uses a closed form when one constraint has failed and a
  capped mixed-integer model when several have. Before that, a ten thousand row
  chart built a model with thirty thousand variables and never returned.
- Subset-sum in reconciliation walks a pruned tree under a node budget that
  bounds the whole run, not merely each target within it. The obvious
  implementation — every combination of every size — is C(1000,4) on a month
  of bank activity, which appears to the user as a hang; so, for a subtler
  reason, is a per-target budget, because a thousand entries is nineteen
  hundred targets and the two ceilings multiply.

### Audit trail

Append-only by construction: no update path, and nothing deletes from it. Every
entry records who, when, what, and the correlation id of the request. A trail
that can be edited is a log file.

Corrections keep the original extracted figure alongside the corrected one
forever. An auditor asked to justify a figure has to be able to show what the
document actually said.

### Signing off

A partner finalises an engagement; everything that changes a figure is refused
afterwards, whatever the caller's role. Reopening requires a partner *and* a
reason, and the reason goes in the trail.

Review work — reconciliation, tax, analytics — remains available on a signed
file. It reads and reports; it posts nothing. Blocking it would mean reopening
a signed engagement in order to look at it.

### Logging

Structured JSON, rotating. Identifiers, counts, durations and outcomes are
logged; **values are not**. Account codes appear, balances do not. Filenames
are logged only as their extension and size, because a filename can be as
confidential as its contents ("Project Falcon due diligence.xlsx").

A redaction filter over anything that looks like an amount or a long digit run
is a backstop against a careless f-string, not the primary mechanism.

Stack traces never reach the client. An unhandled error returns a correlation
id; the trace goes to the log.

### Licensing

Ed25519-signed licence files, verified offline. This stops a licence being
edited or forged. It does **not** stop someone patching the check out of the
binary — nothing running on the customer's machine can, and offline licensing
is a commercial control rather than a technical one.

## What is deliberately not done

- **The database is not encrypted at rest.** Full-disk encryption (BitLocker,
  FileVault) is the right layer for this, is already deployed in most firms,
  and does not require the application to hold a key it would have to store
  somewhere on the same disk. If a customer requires application-level
  encryption, SQLCipher is the migration path.
- **No two-factor authentication.** On a single-user offline desktop
  application the second factor would live on the same machine as the first.
  It becomes worthwhile the moment the application is put on a network, and
  would be added with that.
- **No password expiry.** Forced rotation produces `Password1`, `Password2`.
  Length and a breach-list check do more.
- **No rate limiting on the API beyond the sign-in lockout.** The socket is
  loopback; the attacker who can reach it can already read the database file.

## Reporting a vulnerability

Send it to the address in your support agreement. Please include the version
from `doctor`, what you did, and what happened. Do not include client data.
