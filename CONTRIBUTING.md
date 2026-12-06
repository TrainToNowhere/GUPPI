# Contributing to GUPPI

Thanks for wanting to help. GUPPI is a local-first tool, and contributions — bug reports, fixes, docs, translations,
ideas — are welcome.

## Before you start

- **Bugs and small fixes:** open an issue or just send a pull request.
- **Larger features:** open an issue first so we can agree on the approach before you write a lot of code.
- **Security problems:** do **not** open a public issue — see [SECURITY.md](SECURITY.md).

## Setup

The README's *Install → Quick start* section gets you a working checkout (`make`). For development:

```bash
make setup     # venv + dependencies, no start
make test      # Python + frontend tests
make help      # all targets
```

The web UI is Vue 3 in `webui/`, the API is FastAPI in `guppi/`, the MCP server is in `mcp/` (its own project, see
`mcp/README.md`).

## Pull requests

- Keep the change focused; one concern per pull request.
- Run `make test` before you push.
- Match the surrounding style — comments explain *why*, not *what*.
- Describe in the PR **what** changed and **why**, and how you tested it.

## Sign-off (every commit)

Contributions are accepted under the project license (see [LICENSE](LICENSE), `FSL-1.1-ALv2`, and the Apache License
2.0 future license described there). By contributing you confirm you wrote the code or have the right to submit it,
and you agree to license it under those terms.

To make that explicit, sign off every commit — `git commit -s` adds the line for you:

```
This is my commit message

Signed-off-by: Your Name <your.email@example.com>
```

Use a name and address you are comfortable publishing. If you forget, `git commit --amend -s` fixes the last one.
