# AGENTS.md: matrix-grok

Handoff for agents working in this repo.

## Goal

Personal Matrix bridge. One user access token, `/sync`, a trigger token, an outbound webhook, and an inbound callback that posts the answer as that same user.

## Package

- Python: `matrix_grok` (`python -m matrix_grok`)
- Env: `MATRIX_GROK_DATA`, `MATRIX_GROK_DOCKER`
- Data dir: `config.yaml` is created on first start. The nio crypto store lives under `crypto/` when encryption is on.

## Architecture (do not regress)

- This is a user client (`nio.AsyncClient` plus an access token), not an appservice. Do not add a registration file or poll as an appservice user.
- Only events whose sender equals `account.user_id` and whose body contains `trigger.token` are forwarded.
- Outbound and inbound signatures are `X-Hub-Signature-256: sha256=<hex>` over the raw body. Do not switch that header.
- Replies are `m.room.message` / `m.text` with `m.relates_to.rel_type = m.thread`, `is_falling_back`, and `m.in_reply_to`.
- The text that is posted back has the trigger token removed.
- With no stored sync token, events at or before process start are ignored. A stored token means later starts continue from it.
- E2EE: vodozemac store in the data dir, `restore_login`, trust the account's other devices, `ignore_unverified_devices=True` on send. An undecryptable `MegolmEvent` logs one warning and is skipped.
- `GET /context` (room history for the receiver) is read-only, signed with `context.secret` (never `callback.secret`), and off while that secret is a placeholder. The signature is over `room_id`, a newline, and the `limit` as sent, so it does not depend on URL encoding. `limit` is capped at 200. It honors `rooms.allow`. The webhook body keys stay exactly the six in `OUTBOUND_KEYS`; the receiver already gets `room_id` and `event_id` from them.
- `encryption.enabled: false` does not load the Olm store.
- `restart: on-failure` in compose. The bootstrap exit is code 0.

## Layout

```
matrix_grok/       # application package (context.py is the GET /context history fetch)
tests/
Dockerfile
compose.yaml       # ./data:/data, external network, port 29400
data/              # gitignored runtime
AGENTS.md
README.md
CHANGELOG.md
```

## Local checks

```bash
python -m unittest discover -s tests -v
```

Before you push, run `.agent-checks/bin/agent-checks local` (the vendored copy of the shared checks) and the tests above.

## Rules and what enforces them

A rule that nothing enforces is a wish. Before you push, run the local checks above.

| Rule | Enforced by |
| --- | --- |
| Every commit is Helvio Pedreschi <helvio88@gmail.com>, nobody else | git refuses to guess an identity on the box; `identity` check on every push |
| No em dashes, no marketing words | `voice` check on added lines, whole tree weekly |
| README and CHANGELOG move with every user-facing change; otherwise `Docs: skip <reason>` in a commit message | `docs` check |
| No built-in model ids; no house names in shipped code | `model-ids` and `private` checks |
| `:latest` is published only from the default branch, never by a version tag | `tests/test_workflow_rules.py` |
| The tag matches the version in `pyproject.toml` and `matrix_grok/__init__.py` before images are published | `gate` job in `docker.yml` |
| Workflow files are valid | `actionlint` inside the `agent-checks` job |
| Tests and ruff pass | `CI` workflow on every branch push |
| Work on a branch. Never push to the default branch, never open a pull request unless asked | branch protection on the default branch; Helvio or Rook merges |
