# Security Policy

GUPPI is a local-first application: it binds to `127.0.0.1`, keeps its data in a local SQLite file, and leaves the
machine only for the features you switch on (calendar subscription, Jira/Confluence, the cloud model, web research).
Still, reports about security are very welcome.

## Reporting a vulnerability

Please report privately — **not** as a public issue:

1. Use GitHub's **private vulnerability reporting**: on the repository, *Security* → *Report a vulnerability*.
   This keeps the report, the discussion and the fix private until a patch is out.
2. If that is not possible, contact the maintainer at
   [@TrainToNowhere](https://github.com/TrainToNowhere).

Please include:

- what the issue is and which part it affects (desktop, Android, MCP server),
- steps to reproduce, or a proof of concept,
- the version/commit you tested, and your OS/Python where relevant.

## What to expect

- An acknowledgement as soon as possible, usually within a few days.
- A coordinated fix and release, with credit in the changelog if you want it.
- Please give us reasonable time to fix before publishing details.

## Scope

Anything that lets data leak off the machine, bypass the local-only bind or the Android access token, execute code
from entries or imported files, or escape the sandbox of the models.
