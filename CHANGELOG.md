# Changelog

All notable changes to this project are documented in this file.

The format follows Keep a Changelog, and versions follow semantic versioning.

## [Unreleased]

### Added

- The same image tags are published to `ghcr.io/helv-io/matrix-grok` and to Docker Hub. `:latest` still moves only from the default branch. A version tag publishes `X.Y.Z` to both registries.

### Changed

- Docs describe each instance as the operator's configured Matrix account: that account is the only trigger, and replies are posted as that account.
- `LICENSE` copyright holder is Helvio Pedreschi. The license stays MIT.
- Examples, comments, and Compose use generic placeholders. The image name comes from `MATRIX_GROK_IMAGE` and defaults to a local build tagged `matrix-grok:local`.
- The generated `config.yaml` describes the `GET /context` signature as the room id, a newline, and the limit as sent.
- `.gitignore` and `.dockerignore` cover the crypto store, sqlite files, token files, `config.yaml`, and `.env` outside `data/` as well as inside it.

## [0.2.0] - 2026-12-03

### Added

- `GET /context?room_id=...&limit=N` returns the last messages of a room, decrypted, oldest first, with `event_id`, `sender`, `timestamp`, `time`, `body`, and `thread_root`, plus a count of events the bridge could not decrypt. It uses the bridge's own Matrix session, so the receiver of the webhook can fetch more conversation using the `room_id` it already gets.
- `context.secret` in `config.yaml`. Requests are signed with `X-Hub-Signature-256` over the room id, a newline, and the `limit` as sent. A bad or missing signature is HTTP 401. The endpoint stays off while the secret is `replace-me`. `rooms.allow` applies. `limit` is capped at 200 (default 50).

## [0.1.0] - 2026-12-02

First release. One Matrix account, a trigger token, an outbound webhook, and a callback that posts the answer back as that user.

### Added

- Config bootstrap: the first start writes a documented `config.yaml` into the data directory and exits. The next start checks it and syncs.
- Forwarding only when the sender is `account.user_id` and the body contains `trigger.token` (case-insensitive). The token is removed before the webhook call.
- Outbound `POST` with the six fields `room_id`, `event_id`, `room_name`, `sender`, `body`, `thread_root`, signed as `X-Hub-Signature-256`. `webhook.authorization_bearer` also sends `Authorization: Bearer`.
- `POST /callback` checks the same header against `callback.secret` and posts `m.text` in an `m.thread` under `thread_root`, with `is_falling_back` and `m.in_reply_to`.
- `GET /health` returns 200 after the first successful sync and 503 before that.
- Encrypted rooms use matrix-nio 0.26 (vodozemac) with a store under the data directory. The account's other devices are marked verified, sends pass `ignore_unverified_devices`, and an event that cannot be decrypted is logged once and skipped.
- The first sync (no stored token) ignores events from before the process started. A stored sync token is reused on later starts.
- Docker image for `linux/amd64` and `linux/arm64`, published as `docker.io/<DOCKERHUB_USERNAME>/matrix-grok`, and a compose file that joins an external homeserver network and publishes port 29400.
