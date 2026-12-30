# Private deployment and recovery

Keep the running checkout, containers, volume and routes intact. Build from a
separate checkout with any local feature branches merged and tested. The web
image now contains a snapshot of the source. Rebuild after static edits.
Do not run a new build in the original Compose project during staging.

## Identity and dependencies

Use a private mode-0600 env file outside the checkout. The following placeholders
describe a second Compose project. Use unused loopback ports and a fresh project
name. Ensure the shell does not override these settings.

```dotenv
WEB_PORT=18765
VOICEVOX_PORT=50022
ACCESS_MODE=cloudflare
ACCESS_TEAM=your-team-slug
ACCESS_AUD=your-application-audience
ACCESS_EMAIL=owner@example.org
ACCESS_ORIGIN=https://reader.example.org
```

Require the owner's passkey at the identity provider and enforce Access for all
paths. The server verifies the signed assertion against the team JWKS, audience,
issuer, expiry and email. Allow outbound HTTPS to that issuer. Direct LAN,
Serve, unauthenticated CLI and service-token requests without owner identity
will fail. Migrate any required clients before cutover. Never deploy local mode
behind a proxy. Its hostname and browser origin checks are developer conveniences,
not authentication. Run tests with Python and `PyJWT[crypto]>=2.10.1,<3`.

Codex and DeepSeek are disabled by default. For required features append
`-f compose.codex.yaml` or `-f compose.deepseek.yaml` after the base file below.
Supply a dedicated, absolute `CODEX_AUTH_FILE` readable by UID 1000 or a scoped
`DEEPSEEK_API_KEY` respectively. Enabling these makes credentials readable by the
web process again. Do not reuse a personal login. If credentials cannot be
isolated, defer migration of the agent feature.

## Stage and verify

1. Check disk and memory headroom for a second copy and any model processes.
   Record the current image IDs, checkout and local changes, project and volume
   names, proxy targets, and a working recovery login. Freeze publishing, progress
   updates and rendering during the copy. Take and verify an independent backup.
2. In a Bash shell set OLD_WEB to the original web container name, ENV_FILE to
   the private file path and STAGE to a new Compose project name. Confirm no
   existing volumes use that project and check the ports are free. Copy the
   existing data into a private temporary directory on encrypted storage.

```bash
set -eu
umask 077
snapshot=$(mktemp -d)
docker cp "${OLD_WEB:?}:/content" "$snapshot/content"
mkdir -p "$snapshot/content/state" "$snapshot/content/videos"
for file in voice-settings.json flashcard-progress.json; do
  if docker exec "$OLD_WEB" test -f "/app/data/$file"; then
    docker cp "$OLD_WEB:/app/data/$file" "$snapshot/content/state/$file"
  fi
done
if docker exec "$OLD_WEB" test -d /app/videos; then
  docker cp "$OLD_WEB:/app/videos/." "$snapshot/content/videos/"
fi
stage=(docker compose -p "${STAGE:?}" --env-file "${ENV_FILE:?}" -f docker-compose.yml)
"${stage[@]}" config -q
"${stage[@]}" build web
"${stage[@]}" run --rm --no-deps --user 0 --cap-add CHOWN --cap-add DAC_OVERRIDE \
  -v "$snapshot/content:/import:ro" web sh -ec '
    cp -R /import/. /content/
    chown -R 1000:1000 /content
  '
"${stage[@]}" run --rm --no-deps web python -c '
from server.local_tts_server import Access, os, tempfile
Access(os.environ["ACCESS_MODE"])
for path in ["/content/articles", "/content/state", "/content/videos"]:
    with tempfile.TemporaryFile(dir=path):
        pass
'
"${stage[@]}" up -d web
```

3. Verify the staged database of articles, settings, flashcards and video files
   against the backup. Start any optional TTS dependencies needed for this
   deployment. Confirm a direct request returns 403. Use a temporary Access-
   protected hostname with the same policy and correct audience and origin to
   test the owner login, archive, playback, publishing, rendering and downloads.
   Repeat with the production audience and origin at cutover. Check backups,
   existing clients and credentials before switching the Tunnel upstream to
   the new loopback port. Keep the original site frozen during validation.
   If any preflight fails, leave the original route untouched.

## Rollback

Restore the original upstream port and Access application settings while keeping
Access enforced. Verify the original login, article count, playback and settings
before resuming writes. If writes have resumed on the new project, freeze them
first and back up the new volume. Reconcile new articles, progress, settings and
videos with the old paths before reverting. Stop only the staged project with
`"${stage[@]}" stop`. Keep both volumes and the snapshot until recovery is proven.
Never use `down -v` during migration.
