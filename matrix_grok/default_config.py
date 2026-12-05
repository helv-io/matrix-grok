"""Documented default config.yaml. Written on the first start, then left alone."""

from __future__ import annotations

# fmt: off
DEFAULT_CONFIG_YAML = """\
# matrix-grok configuration
#
# First start writes this file into the data directory and exits.
# Edit it, start again, and the bridge syncs the account below.
#
# Data directory (first match wins):
#   1. -c / --config path's parent
#   2. $MATRIX_GROK_DATA
#   3. /data   (Docker)
#   4. ./data  (local)
#
# Placeholders below use example.com. Replace every replace-me value and
# every example.com host before the second start. Nothing here is a secret
# that belongs in git.

# Homeserver the bridge talks to (Client-Server API).
homeserver:
    # On a shared Docker network this is the homeserver's internal name,
    # for example http://synapse:8008. From outside Docker use https://.
    address: https://synapse.example.com

# The operator's Matrix account. This process logs in as this user and
# posts replies as this user. Only messages from this user id are forwarded.
# Create a dedicated device for the bridge. Do not paste an access token
# from another client: the bridge uploads its own encryption keys for
# this device and would replace that client's keys.
account:
    # Full MXID.
    user_id: "@user:example.com"
    # Access token from POST /_matrix/client/v3/login (or an equivalent).
    access_token: replace-me
    # Device id that owns the token. Leave empty to use the id the
    # homeserver reports for the token (whoami). Set it when the device
    # was created for this bridge, for example MATRIXGROK.
    device_id: ""

# Which messages from this account to forward.
trigger:
    # Case-insensitive. The token must not be glued to a longer word.
    # Replies posted by the bridge have this token removed so they cannot
    # trigger another round.
    token: "@grok"

# Outbound call: the bridge POSTs here when a message contains the trigger.
webhook:
    url: https://agent.example.com/webhook
    # HMAC-SHA256 secret. The raw JSON body is signed. Header:
    #   X-Hub-Signature-256: sha256=<hex>
    secret: replace-me
    # Also send "Authorization: Bearer <secret>". The signature header is
    # always sent. Leave false unless the receiver requires the bearer.
    authorization_bearer: false

# Inbound call: the receiver POSTs the answer here.
callback:
    # host:port this process listens on. 0.0.0.0 so Docker can publish it.
    bind: 0.0.0.0:29400
    # The caller must send X-Hub-Signature-256 over the raw body, using
    # this secret. A mismatch is HTTP 401.
    secret: replace-me

# Optional read endpoint: GET /context?room_id=!room:example.com&limit=50
# returns the last messages of a room, decrypted, oldest first. Limit is 1 to
# 200 (default 50). The caller sends X-Hub-Signature-256 over the room id,
# a newline, and the limit as sent (empty when omitted), using this secret.
# A mismatch is HTTP 401. The signed text is the decoded values, not the URL.
# Leave replace-me to keep the endpoint off. Use a different secret than the
# callback: this one can read room history.
context:
    secret: replace-me

# Optional room filter. An empty list means every room this account is in.
rooms:
    allow: []

# End-to-end encryption (matrix-nio / vodozemac).
# The crypto store (Olm account, Megolm sessions, sync token, device trust)
# lives under store_path inside the data directory. Keep that directory.
# Deleting it makes the next start look like a new device.
# encryption.enabled: false turns Olm off. Encrypted rooms are then skipped.
encryption:
    enabled: true
    store_path: crypto

# Logging.
logging:
    # DEBUG, INFO, WARNING, ERROR
    level: INFO
"""
# fmt: on
