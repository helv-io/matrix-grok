# matrix-grok

Personal bridge for one Matrix account. It logs in with that account's access token and syncs the rooms the account is already in. When you post a message that contains the trigger token (default `@grok`) the bridge:

1. Removes the token from the text.
2. POSTs the remaining text to a webhook.
3. Waits for the answer on `POST /callback`.
4. Sends that answer back into the same room, as you, in a thread under the message that triggered it.

Messages from anyone else are ignored. The answer is posted as you, with the trigger token removed, so it does not trigger another round.

Defaults in `config.yaml` use `example.com` and `replace-me`. Put real values only in the data directory, never in git.

## Docker image

GitHub Actions builds `linux/amd64` and `linux/arm64` and publishes:

```text
helvio/matrix-grok
```

```bash
docker pull helvio/matrix-grok:latest
```

## Docker

The compose file joins an external Docker network named `homeserver`. Rename that to the network your homeserver container is already on, so the bridge can call it by its internal name (`http://synapse:8008` is the usual shape).

```bash
mkdir -p data

# 1. First run writes /data/config.yaml and exits 0.
docker compose run --rm matrix-grok

# 2. Edit the file. The minimum is:
#      homeserver.address
#      account.user_id
#      account.access_token
#      account.device_id          (optional if whoami returns one)
#      webhook.url
#      webhook.secret
#      callback.secret
$EDITOR data/config.yaml

# 3. Second run validates the file and syncs.
docker compose up -d
docker compose logs -f
```

`restart: on-failure` is set so the first-run exit (code 0, "edit the config") does not restart in a loop. A later crash still restarts.

Callback port `29400` is published on the host and exposed on the Docker network. Other containers on that network reach it at `http://matrix-grok:29400`. `compose.yaml` has a commented Traefik example that routes `matrix-grok.example.com` to that port with TLS. Uncomment the labels and rename the entrypoint, the cert resolver, and the network to match the Traefik you already run.

## Access token

This is not an appservice. There is no `registration.yaml`. You create a dedicated Matrix device and paste its access token into `config.yaml`.

Do not reuse the access token from your daily client. The bridge uploads its own encryption keys for the device that owns the token, which would replace that client's keys.

```bash
curl -sS -X POST "https://synapse.example.com/_matrix/client/v3/login" \
  -H "Content-Type: application/json" \
  -d '{"type":"m.login.password","identifier":{"type":"m.id.user","user":"user"},"password":"YOUR_PASSWORD","device_id":"MATRIXGROK","initial_device_display_name":"matrix-grok"}'
```

From the JSON response, copy `access_token` into `account.access_token` and `device_id` into `account.device_id`. The password is not stored. Log in once and keep the crypto store (see below) so the same device keeps the same Olm identity.

`account.user_id` is the full MXID, for example `@user:example.com`. Only messages sent by that exact id are forwarded.

## What you edit

| Key | Role |
| --- | --- |
| `homeserver.address` | Client-Server API base URL |
| `account.user_id` | Your MXID. Other senders are ignored |
| `account.access_token` | Token for the dedicated device |
| `account.device_id` | That device. Empty uses the id from `whoami` |
| `trigger.token` | Default `@grok`, matched without case sensitivity |
| `webhook.url` | Where the bridge POSTs |
| `webhook.secret` | HMAC secret for the outbound body |
| `webhook.authorization_bearer` | Also send `Authorization: Bearer <secret>`. Default `false` |
| `callback.bind` | Default `0.0.0.0:29400` |
| `callback.secret` | HMAC secret the caller must use |
| `context.secret` | HMAC secret for `GET /context`. `replace-me` keeps the endpoint off |
| `rooms.allow` | Room ids. Empty means every joined room |
| `encryption.enabled` | Default `true`. `false` turns Olm off |
| `encryption.store_path` | Directory inside the data dir. Default `crypto` |

## Webhook and callback

Outbound `POST` body, exactly these keys, compact JSON:

```json
{"room_id":"!room:example.com","event_id":"$trigger","room_name":"Room","sender":"@user:example.com","body":"hello","thread_root":"$trigger"}
```

`thread_root` is the thread root if your message was already in a thread, otherwise the triggering event id. `body` is the text with the trigger token removed.

Headers:

- `Content-Type: application/json`
- `X-Hub-Signature-256: sha256=<hex HMAC-SHA256 of the raw body>`
- `Authorization: Bearer <webhook.secret>` only when `webhook.authorization_bearer` is true

The signature is over the raw bytes, not a re-encoded JSON object. The call is fire-and-forget. A replayed sync does not send the same `event_id` twice.

The first sync has no stored token, so messages with `origin_server_ts` at or before process start are ignored. That is what stops history being replayed. Later starts keep the sync token in the crypto store and forward events since that token, including ones sent while the process was stopped.

Inbound `POST /callback` uses the same signature header and `callback.secret`. A mismatch is HTTP 401. Body:

```json
{"room_id":"!room:example.com","event_id":"$trigger","thread_root":"$trigger","text":"the answer"}
```

The bridge posts `text` (trigger token removed) as `m.room.message` / `m.text`, with an HTML `formatted_body`, and an `m.relates_to` of type `m.thread` pointing at `thread_root`. `is_falling_back` is true and `m.in_reply_to` points at `event_id`, so clients without threads still show a reply. HTTP 200 means the event was sent. HTTP 503 means sync is not ready yet. `GET /health` has no auth: 200 when synced, 503 before that.

Point the webhook's callback at `https://matrix-grok.example.com/callback` (Traefik) or `http://matrix-grok:29400/callback` on the Docker network.

## Room context

The webhook body already carries `room_id` and `event_id`, so the receiver knows which room and which message triggered the call. When it needs more of the conversation it can read that room's recent history from the bridge:

```text
GET /context?room_id=!room:example.com&limit=50
X-Hub-Signature-256: sha256=<hex>
```

The bridge fetches the last `limit` messages of the room with its own Matrix session, decrypts them with the keys in its crypto store, and returns them oldest first:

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

- `timestamp` is `origin_server_ts` in milliseconds. `time` is the same instant in UTC. `thread_root` is the thread root event id when the message is in a thread.
- `undecryptable` counts events in the window that the bridge has no session key for. They are left out of `messages`. Only message events are returned, so the list can be shorter than `limit`.
- `limit` defaults to 50 and is capped at 200. A value below 1 or not an integer is HTTP 400.

The endpoint is off until `context.secret` is set to something other than `replace-me`. Use a different secret than `callback.secret`, because this one lets the caller read your messages. Then every request needs the header above, computed with that secret over this exact text, with no trailing newline:

```text
<room_id>\n<limit>
```

`<limit>` is the `limit` value as you send it, or empty when you leave it out. The text is built from the decoded values, not the URL, so it does not matter how the client percent-encodes `!` and `:`.

```bash
ROOM='!room:example.com'
LIMIT=50
SIG=$(printf '%s\n%s' "$ROOM" "$LIMIT" | openssl dgst -sha256 -hmac "$CONTEXT_SECRET" | sed 's/^.* //')
curl -sS -G "https://matrix-grok.example.com/context" \
  --data-urlencode "room_id=$ROOM" --data-urlencode "limit=$LIMIT" \
  -H "X-Hub-Signature-256: sha256=$SIG"
```

| Status | Meaning |
| --- | --- |
| 200 | History returned |
| 400 | `room_id` missing, or `limit` not a positive integer |
| 401 | Missing or wrong signature |
| 403 | The room is not in `rooms.allow`, or the account is not in it |
| 404 | The room does not exist, or the endpoint is off |
| 502 | The homeserver request failed |
| 503 | Sync is not ready yet |

A signed request can be replayed, so serve this behind TLS and keep the secret private.

## Data directory

```text
data/                          # bind-mounted to /data
  config.yaml                  # you edit this (mode 0600)
  crypto/                      # nio sqlite store when encryption is on
    pickle.key                 # passphrase for the Olm account
    @user:example.com_MATRIXGROK.db
    @user:example.com_MATRIXGROK.trusted_devices
```

| Variable | Default | Meaning |
| --- | --- | --- |
| `MATRIX_GROK_DATA` | `/data` in Docker, `./data` locally | Data directory |
| `MATRIX_GROK_DOCKER` | `1` in the image | Prefer `/data` when set |

Keep `crypto/`. Deleting it drops the Olm identity and the sync token. The next start uploads new keys for the same device id and treats the sync as a first sync.

## Encrypted rooms

`encryption.enabled` defaults to true. matrix-nio 0.26 does Olm and Megolm through vodozemac and stores the account in `encryption.store_path`. On startup the bridge calls `whoami`, then `restore_login`, which loads that store. `sync_forever` uploads the device keys and queries other devices.

The bridge is a new device, so it has not done interactive verification with the room. Two things keep sends from getting stuck:

- Your other devices are marked verified in the local store after each sync.
- Every send passes `ignore_unverified_devices`, so other people's unverified devices still receive keys. nio records them as ignored for that session rather than aborting the send.

A message that cannot be decrypted (no Megolm session yet) logs one warning and is skipped. The bridge also asks your other devices for that session key. Later messages in a session that was shared can decrypt. The usual case is: after the first start, other clients see the new device and include it on the next send. A trigger sent before that may be skipped. Send it again.

`encryption.enabled: false` does not open the store and does not upload keys. Encrypted events are skipped. The sync token is not saved in that mode, so each start ignores messages older than the process.

## Local run

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export MATRIX_GROK_DATA=./data
python -m matrix_grok          # writes data/config.yaml and exits
# edit data/config.yaml
python -m matrix_grok          # syncs
```

```text
python -m matrix_grok -d /path/to/data
python -m matrix_grok -c /path/to/config.yaml
```

## Tests

```bash
python -m unittest discover -s tests -v
```

The tests mock the network and the Matrix client. They do not need a homeserver.
