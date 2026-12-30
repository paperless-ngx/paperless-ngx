# API tokens

Size: a project. Backend only, with a handoff for the frontend at the end.

## Intent

Today each user has exactly one API token. It has every permission the user has, never expires, is stored in plaintext, and is shared by every integration. Replacing it breaks all of them at once. Requests for something better keep coming in (discussions #12186, #14909, #15175), increasingly for AI agents and MCP servers.

Users should be able to give each integration its own token, and revoke, expire, or limit that token without affecting anything else.

## Goals

- Any number of named tokens per user, each revocable on its own.
- Optional expiry and a visible last-used time.
- Read-only tokens.
- Keys hashed at rest and shown once.
- Existing keys keep working after the upgrade with no client changes.
- `/api/token/` keeps its request and response format.

## Non-goals

- Limits by tag, document type, or individual permission. That would be a second permission system alongside guardian.
- OIDC bearer tokens (#8354) and delegated read scope (#15175).
- Websocket authentication by token (#12144).
- Revoking tokens when a password changes. That does not happen today either.
- Downgrades.
- Any change in `src-ui`.

## Anti-goals

- An upgrade that silently breaks a working integration.
- A read-only token that can be turned into a writable one.
- A script that logs in on every run pushing out another device's login.

## Approaches

1. **knox with our own model. Chosen.** `django-rest-knox` provides hashing, lookup, expiry, and several tokens per user. We extend its `AbstractAuthToken`. The cost is a dependency in the authentication path and one override of a private method.
2. **Our own model and authentication class.** No dependency, but we would own the security-sensitive code to save very little.
3. **Keep DRF tokens and use one account per integration.** No work, but permissions have to be kept in sync by hand, which is the complaint.

A spike of option 1 passed on SQLite, Postgres 18, and MariaDB 12.3: legacy keys resolved to the right users, read-only blocked writes, and upgrades and fresh installs both migrated cleanly.

## Design

### Model

`paperless.ApiToken` extends knox's `AbstractAuthToken`, which supplies `digest` (the primary key), `token_key`, `user`, `created`, and `expiry`. We add:

| Field       | Purpose                                                              |
| ----------- | -------------------------------------------------------------------- |
| `uuid`      | Public ID for the API. The digest and `token_key` are never exposed. |
| `name`      | Up to 128 characters. Not unique.                                    |
| `source`    | `manual`, `login`, or `legacy`.                                      |
| `read_only` | Defaults to false.                                                   |
| `last_used` | Null until first use.                                                |

Settings: add `knox` to `INSTALLED_APPS`, `KNOX_TOKEN_MODEL = "paperless.ApiToken"`, and `REST_KNOX = {"TOKEN_TTL": None}`. Without the last one, knox tokens expire after 10 hours. `KNOX_TOKEN_MODEL` must be present from the first release, because changing it after knox's migrations have run is painful.

knox's migrations still create an empty `knox_authtoken` table. It is unused and harmless.

### Authentication

`PaperlessTokenAuthentication` extends knox's class and replaces DRF's `TokenAuthentication` in the default authentication classes. The header stays `Authorization: Token <key>`. It differs from knox in three ways:

- **Expiry:** an expired token is rejected with a 401 but its row is kept, so the user can see what happened. This overrides `_cleanup_token`, which would otherwise delete the row and load all of the user's tokens on every request.
- **Last used:** updated at most once an hour per token, with a filtered `UPDATE` so concurrent requests do not pile up writes.
- **Read-only:** see below.

`drf-spectacular` matches authentication classes by exact name here, so the new class needs its own schema extension in `documents/schema.py`.

### Read-only tokens

A read-only token may use `GET`, `HEAD`, and `OPTIONS`. Any other method returns 403, whatever the user's permissions are. The check runs during authentication, so a new endpoint is covered by default.

Some reads use `POST`. A view can opt in with a class attribute, `allow_read_only_token_post = True`, which the authentication class reads from the request's view. Only these three get it:

- `SelectionDataView`
- `BulkDownloadView`
- `ChatStreamingView`

The attribute applies to the whole class, so it must only go on views where every `POST` is a read.

One `GET` changes data: the mail OAuth callback creates a mail account. It validates state held in the browser session, but it should also reject read-only tokens explicitly.

### Tokens cannot manage credentials

A request authenticated by an `ApiToken` of any kind gets a 403 from:

- the token management endpoints below
- `POST /api/profile/generate_auth_token/`
- `PATCH /api/profile/` when it sets a new password or changes the email address
- the TOTP endpoints under `/api/profile/`

Otherwise a leaked token with an expiry could create a permanent one, either directly or by setting a new password and logging in with it. Changing the email address counts too, because whoever controls it can reset the password. Sending the current address back unchanged is allowed, so a script can still update other profile fields. Session, basic, and remote-user authentication are unaffected.

This does not cover user administration. A writable token belonging to someone who can edit users can still change passwords and email addresses, including their own, through `/api/users/`. Blocking that would break legitimate automation.

### Management API

All endpoints act only on the caller's own tokens. Another user's token returns 404.

| Request                              | Result                                                                                       |
| ------------------------------------ | -------------------------------------------------------------------------------------------- |
| `GET /api/profile/tokens/`           | The user's tokens, newest first, not paginated                                               |
| `POST /api/profile/tokens/`          | Creates a `manual` token. This response is the only one that includes `token`, the full key. |
| `PATCH /api/profile/tokens/<uuid>/`  | Changes `name` only                                                                          |
| `DELETE /api/profile/tokens/<uuid>/` | Revokes immediately, returns 204                                                             |

A token looks like this:

```json
{
  "id": "0b0f3c1e-5d0b-4c39-9a0e-0f2f7c0f6a55",
  "name": "Home Assistant",
  "source": "manual",
  "read_only": true,
  "created": "2026-12-24T10:00:00Z",
  "expiry": null,
  "last_used": "2026-12-24T18:00:00Z"
}
```

Create accepts `name` (required), `read_only`, and `expiry` (a future datetime, or null). Permissions and expiry cannot be changed later: create a new token instead.

### Login tokens

`/api/token/` keeps its credential check, MFA check, throttle, and response. Since a hashed key cannot be read back, each successful call now creates a `login` token instead of returning the existing one. The allauth headless strategy (`DrfTokenStrategy`) does the same. It is only called when a user actually logs in, not on every request. Both use one shared helper.

The token is named after the client's `User-Agent`, truncated to fit, or "Unknown client".

Two limits stop these from piling up:

- **By age:** a daily task deletes login tokens not used for 90 days, counting from creation if they were never used.
- **By count:** creating one deletes the user's least recently used login tokens beyond 20 with the same name.

The count is per client name, not per user. With a per-user cap, a script that logs in every few minutes would fill all 20 places within hours and sign out the user's phone.

`manual` and `legacy` tokens are never deleted automatically.

The task sits beside `clear_expired_sessions` and is scheduled by `PAPERLESS_TOKEN_CLEANUP_TASK_CRON`, default `30 3 * * *`. The 90 days and 20 tokens are constants. Like session cleanup, it is not tracked as a `PaperlessTask`.

### Existing API behavior

- `auth_token` in `/api/profile/` is always `null`, in every API version. That is what a user without a token already gets. It has to go in the same release as read-only tokens: in the spike, a read-only token read the full key from here and used it to write.
- `POST /api/profile/generate_auth_token/` still returns a new key as a string and still invalidates the one it replaces. It deletes the user's `legacy` tokens and creates a new `legacy` one, leaving the others alone. It is deprecated, and removed when API v10 is dropped.

These are the same in API v9 and v10, so no new API version is needed.

### Migration

1. Create `ApiToken`.
2. Hash each DRF key into a `legacy` token named "Existing API token", keeping its creation date, then delete the DRF rows so no plaintext keys remain.

There is no reverse data migration. `rest_framework.authtoken` stays in `INSTALLED_APPS` because the migration reads its table, but nothing else uses it. The `Token` entry in the Django admin is unregistered.

### Django admin

`ApiToken` is registered so administrators can see and revoke tokens. There is no add form, since it could not show the key, and the digest and `token_key` are hidden. Only superusers can see or revoke a superuser's tokens.

### Documentation

- `docs/api.md`: the token section, read-only behavior, the new endpoints, and an API changelog note.
- `docs/configuration.md`: the new cron setting.
- Release notes: tokens can no longer change the password, email address, or TOTP through the profile endpoints, `/api/token/` returns a new token each time, existing keys can no longer be viewed, and scripts that call it on every run should use a token created by hand.

The exporter already leaves tokens out, so it does not change.

## Testing

Tests cover our own logic, not knox's:

- Migration: a legacy key still authenticates as its owner, including two keys that share their first 15 characters, and no DRF rows remain.
- Read-only: writes are refused, the three opted-in views work, and the OAuth callback is refused.
- Credential rule: each listed endpoint refuses a token and accepts a session. A token can still `PATCH` the profile with an unchanged email address.
- Management API: the key appears only on creation, and other users' tokens return 404.
- Login tokens: a new token per call, pruning by age and by count, no effect on other client names or on manual and legacy tokens.
- Expired tokens get a 401 and keep their row. `last_used` is written at most once an hour.
- Regenerating invalidates only the legacy token.
- Admin: a staff user cannot see or revoke a superuser's tokens.

The migration tests should also run on Postgres and MariaDB before merge.

## Frontend handoff

Nothing in `src-ui` changes here. This is a rough guide, and the design is up to whoever builds it.

**Until the frontend is updated,** the My Profile dialog keeps working in a reduced form. The token field is empty on opening, and regenerating shows a new key that can be copied until the dialog closes. The backend can therefore merge first, but both should be in the same release.

**Probably needed:**

- A token management page, linked from My Profile, replacing the token field and regenerate button.
- A list showing name, source, read-only, created, last used, and expiry. Expired tokens should stand out. The list includes login tokens, so it may help to group or filter them.
- A create form with name, read-only, and optional expiry.
- A one-time display of the new key with a copy button and a warning that it cannot be shown again.
- Rename, and revoke with a confirmation.
- A new service and data type for the endpoints above, and removal of `auth_token` and `generateAuthToken()`.

`last_used` is accurate to about an hour, so avoid showing it more precisely than that.

## Calls to check

These were not discussed, or differ from what was:

- The cap of 20 login tokens is per client name instead of per user, for the reason above.
- Tokens cannot change the user's own password, email address, or TOTP through the profile endpoints. This could affect a script that does that today.
- Login tokens are named from the `User-Agent`.
- Token permissions and expiry are fixed at creation.
- The limits are constants instead of settings.

## Left to the builder

File layout, helper names, and serializer structure. Whether this is one PR or several, as long as read-only tokens never ship while `/api/profile/` still returns a key.
