# matrix-grok

Runs as the operator's Matrix account. When that account mentions the
trigger, the bridge relays the text to the configured webhook and posts
the reply in the same room as that account.

Not an application service. No registration file. Nothing in the program
names a user. Each instance uses the account in its own config.

## Flow

1. Log in as `account.user_id` with `account.access_token` and call `/sync`.
2. Forward a message only when the sender is that same user id, the room
   is allowed, and the body contains `trigger.token`.
3. Remove the token. `POST` the remaining text to `webhook.url`.
4. The receiver `POST`s the answer to `/callback`.
5. Post that text as the configured account: `m.room.message` / `m.text`
   in an `m.thread`.

The posted text has the trigger removed, so it does not start another round.
With no stored sync token, events at or before process start are ignored.
A stored token continues from that point, including messages sent while the
process was stopped.

The trigger gate is `account.user_id`, the account the process is logged
in as. Replies use that account's token, so they are sent as the operator.
There is no sender built into the program.

## Configuration

The first start writes `config.yaml` in the data directory (mode `0600`)
and exits 0. The next start checks the file and syncs. Placeholders use
`example.com` and `replace-me`. Keep real values in the data directory.

| Key | Default | Meaning |
| --- | --- | --- |
| `homeserver.address` | `https://synapse.example.com` | Client-Server API base URL |
| `account.user_id` | `@user:example.com` | The operator's MXID. Login, trigger, and replies all use this account |
| `account.access_token` | `replace-me` | Token for a dedicated device |
| `account.device_id` | empty | Device that owns the token. Empty uses `whoami` |
| `trigger.token` | `@grok` | Case-insensitive, and not part of a longer word |
| `webhook.url` | `https://agent.example.com/webhook` | Where the bridge `POST`s |
| `webhook.secret` | `replace-me` | HMAC key for the outbound body |
| `webhook.authorization_bearer` | `false` | Also send `Authorization: Bearer` |
| `callback.bind` | `0.0.0.0:29400` | Listen address |
| `callback.secret` | `replace-me` | HMAC key the caller must use |
| `context.secret` | `replace-me` | HMAC key for `GET /context`. Placeholder keeps it off |
| `rooms.allow` | `[]` | Room ids. Empty means every joined room |
| `encryption.enabled` | `true` | `false` skips Olm and does not keep a sync token |
| `encryption.store_path` | `crypto` | Directory inside the data dir |
| `logging.level` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL` |

| Variable | Default | Meaning |
| --- | --- | --- |
| `MATRIX_GROK_DATA` | `./data`, or `/data` when `MATRIX_GROK_DOCKER=1` | Data directory |
| `MATRIX_GROK_DOCKER` | unset locally, `1` in the image | Prefer `/data` when set |

`-c` / `--config` selects a config file (its parent is the data directory).
`-d` / `--data-dir` selects the data directory. Credentials are config keys,
not environment variables.

`MATRIX_GROK_IMAGE` is read by Compose only. See Deployment.

## Webhook

`POST` body, compact JSON, these keys in this order and no others:

```json
{"room_id":"!room:example.com","event_id":"$event","room_name":"Room","sender":"@user:example.com","body":"hello","thread_root":"$event"}
```

`thread_root` is the existing thread root, or the triggering event id.
`body` is the text with the trigger removed.

Headers:

- `Content-Type: application/json`
- `User-Agent: matrix-grok/<version>`
- `X-Hub-Signature-256: sha256=<hex HMAC-SHA256 of the raw body>`
- `Authorization: Bearer <webhook.secret>` only when `webhook.authorization_bearer` is true

The signature covers those raw bytes. The body is compact JSON: a comma
between fields, a colon between each key and value, no extra whitespace.
Re-encoding the JSON breaks the signature. The call does not retry. The
same `event_id` is not sent twice.

## Callback

`POST /callback` uses the same header, keyed with `callback.secret`.
A missing or wrong signature is HTTP 401. Comparison is constant-time.

```json
{"room_id":"!room:example.com","event_id":"$event","thread_root":"$event","text":"the answer"}
```

All four fields are required non-empty strings. `text` is posted with the
trigger removed. `m.relates_to` is `rel_type=m.thread`, `event_id` is
`thread_root`, `is_falling_back` is true, and `m.in_reply_to.event_id` is
the triggering `event_id`. The message also carries an HTML `formatted_body`.

| Status | Meaning |
| --- | --- |
| 200 | Event sent. Body is `{"ok": true, "event_id": "$reply"}` |
| 400 | Bad JSON, a missing field, or empty text after the trigger is removed |
| 401 | Missing or wrong signature |
| 502 | The homeserver send failed |
| 503 | Sync is not ready |

`GET /health` has no auth. `{"status":"ok"}` at 200 after the first sync,
`{"status":"starting"}` at 503 before that.

## Room history

```text
GET /context?room_id=!room:example.com&limit=50
X-Hub-Signature-256: sha256=<hex>
```

Off until `context.secret` is something other than a placeholder. Sign with
`context.secret`, not `callback.secret`. The HMAC input is this text, with
no extra trailing newline:

```text
<room_id>\n<limit>
```

`<limit>` is the query value as sent, or empty when omitted. The text is
built from the decoded values, so percent-encoding does not change it.

`limit` defaults to 50 and is capped at 200. A value below 1 or not an
integer is HTTP 400. The bridge reads the room with its own Matrix session,
decrypts what it can, and returns messages oldest first. Only message
events are included, so the list can be shorter than `limit`.

```json
{
  "room_id": "!room:example.com",
  "messages": [
    {
      "event_id": "$abc",
      "sender": "@user:example.com",
      "timestamp": 1764691200000,
      "time": "2026-12-02T16:00:00Z",
      "body": "hello",
      "thread_root": null
    }
  ],
  "undecryptable": 2
}
```

`timestamp` is `origin_server_ts` in milliseconds. `time` is that instant
in UTC. `thread_root` is the thread root event id, or null. `undecryptable`
counts events in the window that have no session key. Those events are
left out of `messages`.

| Status | Meaning |
| --- | --- |
| 200 | History returned |
| 400 | `room_id` missing, or `limit` not a positive integer |
| 401 | Missing or wrong signature |
| 403 | Room is outside `rooms.allow`, or the account is not in it |
| 404 | Endpoint is off, or the room does not exist |
| 502 | The homeserver request failed |
| 503 | Sync is not ready |

A valid signature can be replayed. Serve this over TLS.

## Deployment

Compose joins an external Docker network named `homeserver`. Set `name` to
the network the homeserver container is already on, so the bridge can use
its internal URL (`http://synapse:8008`).

```yaml
services:
  matrix-grok:
    image: ${MATRIX_GROK_IMAGE:-matrix-grok:local}
    build: .
    restart: on-failure
    volumes:
      - ./data:/data
    environment:
      MATRIX_GROK_DATA: /data
      MATRIX_GROK_DOCKER: "1"
    ports:
      - "29400:29400"
```

`restart: on-failure` keeps the first-run exit (code 0, config still a
placeholder) from looping. A later crash still restarts.

CI builds `linux/amd64` and `linux/arm64` and publishes the same tags to
`docker.io/<DOCKERHUB_USERNAME>/matrix-grok` and
`ghcr.io/helv-io/matrix-grok`. `:latest` moves only from the default
branch, not from a version tag. A `vX.Y.Z` tag publishes `X.Y.Z` to both
registries. Set `MATRIX_GROK_IMAGE` to either name.
`docker compose up --no-build` runs an image that is already present.
The image build copies the package, `README.md`, and `LICENSE`.
It does not copy `data/`, `config.yaml`, or `.env`.

Port `29400` is published on the host and on the Docker network
(`http://matrix-grok:29400`). `compose.yaml` has a commented Traefik
example for `matrix-grok.example.com`.

The process does not store a password. Create a dedicated device for the
operator's account and put its token in `account.access_token`. Do not
reuse a token from another client. The bridge uploads keys for the device
that owns the token, then sends as that user.

```bash
curl -sS -X POST "https://matrix.example.com/_matrix/client/v3/login" \
  -H "Content-Type: application/json" \
  -d '{"type":"m.login.password","identifier":{"type":"m.id.user","user":"user"},"password":"YOUR_PASSWORD","device_id":"MATRIXGROK","initial_device_display_name":"matrix-grok"}'
```

Copy `access_token` and `device_id` from the response. The password is
not stored.

## Data directory

```text
data/
  config.yaml
  crypto/                 # when encryption is on
    pickle.key
    @user:example.com_MATRIXGROK.db
```

Keep `crypto/`. Deleting it drops the Olm identity and the sync token.
The next start uploads new keys for the same device id and treats the
sync as a first sync.

## Encrypted rooms

`encryption.enabled` defaults to true. matrix-nio 0.26 uses vodozemac and
stores the account under `encryption.store_path`. Startup calls `whoami`,
then `restore_login`. `sync_forever` uploads device keys.

A new store is a new Olm identity. Other clients include it in Megolm
sessions only after they have seen the device. Until a session key is
shared, an encrypted event is a `MegolmEvent`: one warning, then skip.
The bridge asks the account's other devices for that key.

Sends pass `ignore_unverified_devices`, so unverified devices still get
keys. The account's other devices are marked verified in the local store
after each sync. `encryption.enabled: false` does not open the store and
does not upload keys.

## Local run

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export MATRIX_GROK_DATA=./data
python -m matrix_grok
```

Edit `data/config.yaml`, then start again.

```text
python -m matrix_grok -d /path/to/data
python -m matrix_grok -c /path/to/config.yaml
```

## Security

- Check `X-Hub-Signature-256` on the webhook body before trusting it.
- `/callback` and `/context` reject a bad signature with HTTP 401.
- Only the configured account can trigger a forward. Replies are posted
  with that account's access token. `rooms.allow` limits rooms for both
  forwarding and `/context`.
- Use a different `context.secret` from `callback.secret`. The context
  key can read room history.
- Signatures do not expire. Put the public listener behind TLS.
- A fresh device cannot decrypt history until other clients share keys
  with it. Keep the crypto store so that identity stays stable.

## Tests

```bash
python -m unittest discover -s tests -v
```

Tests mock the network and the Matrix client.

## License

MIT. See `LICENSE`.
