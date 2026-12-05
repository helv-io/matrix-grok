# Contributing

## Checks

```bash
python -m unittest discover -s tests -v
python3 .agent-checks/bin/agent-checks local
```

## Commits

Work on a branch. The identity check allows one author, named in
`.agent-checks/checks/identity.py`. Set `user.name` and `user.email` in
this clone to those values.

A change under `matrix_grok/` updates `README.md` and `CHANGELOG.md` in
the same push, unless a commit message contains `Docs: skip <reason>`.

Do not commit `config.yaml`, `.env`, access tokens, or the crypto store.
