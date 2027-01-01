# REST API

Paperless-ngx now ships with a fully-documented REST API and a browsable
web interface to explore it. The API browsable interface is available at
`/api/schema/view/`.

Further documentation is provided here for some endpoints and features.

## Authorization

The REST api provides five different forms of authentication.

1.  Basic authentication

    Authorize by providing a HTTP header in the form

    ```
    Authorization: Basic <credentials>
    ```

    where `credentials` is a base64-encoded string of
    `<username>:<password>`

2.  Session authentication

    When you're logged into paperless in your browser, you're
    automatically logged into the API as well and don't need to provide
    any authorization headers.

3.  Token authentication

    You can create (or re-create) an API token by opening the "My Profile"
    link in the user dropdown found in the web UI and clicking the circular
    arrow button.

    Paperless also offers an endpoint to acquire authentication tokens.

    POST a username and password as a form or json string to
    `/api/token/` and paperless will respond with a token, if the login
    data is correct. This token can be used to authenticate other
    requests with the following HTTP header:

    ```
    Authorization: Token <token>
    ```

    Tokens can also be managed in the [Django admin](configuration.md#PAPERLESS_ENABLE_DJANGO_ADMIN) when enabled.

4.  Remote User authentication

    If enabled (see
    [configuration](configuration.md#PAPERLESS_ENABLE_HTTP_REMOTE_USER_API)),
    you can authenticate against the API using Remote User auth.

5.  Headless OIDC via [`django-allauth`](https://codeberg.org/allauth/django-allauth)

    `django-allauth` exposes API endpoints under `api/auth/` which enable tools
    like third-party apps to authenticate with social accounts that are
    configured. See
    [here](authentication.md#openid-connect-and-social-authentication) for more
    information on social accounts.

## Model Context Protocol (MCP) {#mcp}

The optional MCP server lets a client search and read documents using the
same permissions as the REST API. It works without Paperless AI.

1. Set `PAPERLESS_MCP_ENABLED=true` and set `PAPERLESS_URL` to your instance's
   origin, for example `https://paperless.example.com`. Restart the web server.
2. Create an [API token](#authorization) for a user with permission to view
   the documents you want to share.
3. Connect your client using Streamable HTTP at
   `https://paperless.example.com/mcp/`. Include any configured path prefix
   before `/mcp/`. Send either `Authorization: Bearer <token>` or
   `Authorization: Token <token>`. OAuth sign-in is not supported.

!!! warning

    All current MCP tools are read-only, but the token retains all of the user's
    REST API permissions. Consider using a dedicated account with limited access
    and connect only to clients you trust. Document text may be sent to the
    client's model provider.

For the local client examples below, set `PAPERLESS_API_TOKEN` in the
client's environment to the token value alone. Replace the example URL
with your own.

### Codex

Add the following to [Codex's configuration](https://developers.openai.com/codex/config-reference/)
in `~/.codex/config.toml` and restart Codex.

```toml
[mcp_servers.paperless]
url = "https://paperless.example.com/mcp/"
bearer_token_env_var = "PAPERLESS_API_TOKEN"
```

### Claude Code

Register the server with [Claude Code](https://code.claude.com/docs/en/mcp).
In a POSIX shell, the single quotes keep the token reference in the
configuration so Claude Code can expand it at runtime.

```sh
claude mcp add --transport http paperless https://paperless.example.com/mcp/ \
  --header 'Authorization: Bearer ${PAPERLESS_API_TOKEN}'
```

### Claude Desktop and web

Add a [custom connector](https://support.claude.com/en/articles/11176164-use-connectors-to-extend-claude-s-capabilities)
with the MCP URL. Under **Request headers**, add `Authorization` with the
value `Bearer <token>`, replacing `<token>` with your API token. Remote
connectors run from Anthropic's cloud, so a server reachable only from
your local network requires a supported tunnel.

### Using the tools

Try asking “What are my newest untagged documents?” or “Find my
electricity bills from 2025 and link to each document.”

`search_documents` lists documents when called without arguments. Combine
the following filters to narrow the results.

| Argument                                | Behavior                                                                                                   |
| --------------------------------------- | ---------------------------------------------------------------------------------------------------------- |
| `query`                                 | Run a [full-text search](searching.md#basic-usage_searching) with match highlights.                        |
| `correspondent`, `document_type`, `tag` | Match a complete name, ignoring case.                                                                      |
| `created_after`, `created_before`       | Filter by document date in `YYYY-MM-DD` format. Both dates are inclusive.                                  |
| `inbox`, `untagged`                     | Set either to `true` or `false` to include or exclude matching documents.                                  |
| `ordering`                              | Sort by `created`, `added` or `title`. Prefix with `-` for descending order. Omit for full-text relevance. |
| `more_like_id`                          | Find documents similar to a document ID, ranked by relevance. Omit `query` and `ordering`.                 |

Results include links to Paperless, archive serial numbers and metadata
names the user can view. For example, `search_documents(inbox=true,
ordering="-added")` lists the most recently added inbox documents first.

Use `get_document(document_id)` to read a result's extracted text and
custom field values. To read long documents in parts, pass a zero-based
character `offset` and a character `limit`. For example,
`get_document(document_id=42, offset=1000, limit=500)` returns up to 500
characters starting at character 1001. `content_length` gives the full
text length.

Use `list_tags`, `list_correspondents`, `list_document_types`,
`list_custom_fields` and `list_storage_paths` to discover IDs and names.
Each requires the corresponding view permission and accepts an optional
`name` substring, ignoring case. Custom fields include their type and
available select options.

Search and list tools accept `page` (starting at 1) and `page_size`
(1–50). The defaults are 10 documents or 25 metadata items per page.
Check `count` for the total and `has_more` before requesting the next page.

## Searching for documents

Full text searching is available on the `/api/documents/` endpoint. The
following query parameters cause the API to return Tantivy-backed search
results:

- `/api/documents/?text=your%20search%20query`: Search title and content
  using simple substring-style search.
- `/api/documents/?title_search=your%20search%20query`: Search title only
  using simple substring-style search.
- `/api/documents/?query=your%20search%20query`: Search for a document
  using a full text query. For details on the syntax, see [Searching](searching.md#basic-usage_searching).
- `/api/documents/?more_like_id=1234`: Search for documents similar to
  the document with id 1234.

Pagination works exactly the same as it does for normal requests on this
endpoint.

Furthermore, each returned document has an additional `__search_hit__`
attribute with various information about the search results:

```
{
    "count": 31,
    "next": "http://localhost:8000/api/documents/?page=2&query=test",
    "previous": null,
    "results": [

        ...

        {
            "id": 123,
            "title": "title",
            "content": "content",

            ...

            "__search_hit__": {
                "score": 0.343,
                "highlights": "text <span class="match">Test</span> text",
                "rank": 23
            }
        },

        ...

    ]
}
```

- `score` is an indication how well this document matches the query
  relative to the other search results.
- `highlights` is an excerpt from the document content and highlights
  the search terms with `<span>` tags as shown above.
- `rank` is the index of the search results. The first result will
  have rank 0.

### Filtering by custom fields

You can filter documents by their custom field values by specifying the
`custom_field_query` query parameter. Here are some recipes for common
use cases:

1. Documents with a custom field "due" (date) between Aug 1, 2024 and
   Sept 1, 2024 (inclusive):

   `?custom_field_query=["due", "range", ["2024-08-01", "2024-09-01"]]`

2. Documents with a custom field "customer" (text) that equals "bob"
   (case sensitive):

   `?custom_field_query=["customer", "exact", "bob"]`

3. Documents with a custom field "answered" (boolean) set to `true`:

   `?custom_field_query=["answered", "exact", true]`

4. Documents with a custom field "favorite animal" (select) set to either
   "cat" or "dog":

   `?custom_field_query=["favorite animal", "in", ["cat", "dog"]]`

5. Documents with a custom field "address" (text) that is empty:

   `?custom_field_query=["OR", [["address", "isnull", true], ["address", "exact", ""]]]`

6. Documents that don't have a field called "foo":

   `?custom_field_query=["foo", "exists", false]`

7. Documents that have document links "references" to both document 3 and 7:

   `?custom_field_query=["references", "contains", [3, 7]]`

All field types support basic operations including `exact`, `in`, `isnull`,
and `exists`. String, URL, and monetary fields support case-insensitive
substring matching operations including `icontains`, `istartswith`, and
`iendswith`. Integer, float, and date fields support arithmetic comparisons
including `gt` (>), `gte` (>=), `lt` (<), `lte` (<=), and `range`.
Lastly, document link fields support a `contains` operator that behaves
like a "is superset of" check.

Date fields also accept relative expressions supported by
[dateparser](https://dateparser.readthedocs.io/en/stable/), such as `today`,
`in 30 days`, or `1 month ago`. For example, dates within the next 30 days:

```json
["expiry", "range", ["today", "in 30 days"]]
```

Expressions resolve each time the query runs, using `PAPERLESS_TIME_ZONE` and
`PAPERLESS_DATE_PARSER_LANGUAGES` (automatic language detection when unset).

### `/api/search/autocomplete/`

Get auto completions for a partial search term.

Query parameters:

- `term`: The incomplete term.
- `limit`: Amount of results. Defaults to 10.

Results are ordered by how many of the user's visible documents contain
each matching word. The first result is the word that appears in the most documents.

```json
["term1", "term3", "term6", "term4"]
```

## POSTing documents {#file-uploads}

The API provides a special endpoint for file uploads:

`/api/documents/post_document/`

POST a multipart form to this endpoint, where the form field `document`
contains the document that you want to upload to paperless. The filename
is sanitized and then used to store the document in a temporary
directory, and the consumer will be instructed to consume the document
from there.

The endpoint supports the following optional form fields:

- `title`: Specify a title that the consumer should use for the
  document.
- `created`: Specify a DateTime where the document was created (e.g.
  "2016-04-19" or "2016-04-19 06:15:00+02:00").
- `correspondent`: Specify the ID of a correspondent that the consumer
  should use for the document.
- `document_type`: Similar to correspondent.
- `storage_path`: Similar to correspondent.
- `tags`: Similar to correspondent. Specify this multiple times to
  have multiple tags added to the document.
- `archive_serial_number`: An optional archive serial number to set.
- `custom_fields`: Either an array of custom field ids to assign (with an empty
  value) to the document or an object mapping field id -> value.

The endpoint will immediately return HTTP 200 if the document consumption
process was started successfully, with the UUID of the consumption task
as the data. No additional status information about the consumption process
itself is available immediately, since that happens in a different process.
However, querying the tasks endpoint with the returned UUID e.g.
`/api/tasks/?task_id={uuid}` will provide information on the state of the
consumption including the ID of a created document if consumption succeeded.

## Document Versions

Document versions are file-level versions linked to one root document.

- Root document metadata (title, tags, correspondent, document type, storage path, custom fields, permissions) remains shared.
- Version-specific file data (file, mime type, checksums, archive info, extracted text content) belongs to the selected/latest version.

Version-aware endpoints:

- `GET /api/documents/{id}/`: returns root document data; `content` resolves to latest version content by default. Use `?version={version_id}` to resolve content for a specific version.
- `PATCH /api/documents/{id}/`: content updates target the selected version (`?version={version_id}`) or latest version by default; non-content metadata updates target the root document.
- `GET /api/documents/{id}/download/`, `GET /api/documents/{id}/preview/`, `GET /api/documents/{id}/thumb/`, `GET /api/documents/{id}/metadata/`: accept `?version={version_id}`.
- `POST /api/documents/{id}/update_version/`: uploads a new version using multipart form field `document` and optional `version_label`.
- `POST /api/documents/merge_as_versions/`: merges existing top-level documents as versions of a selected root. The JSON body must contain `documents` (at least two document IDs) and `root_document_id` (one of those IDs). When merging one source document, an optional `version_label` may be provided.
- `PATCH /api/documents/{id}/versions/{version_id}/`: updates the `version_label` of a specific version.
- `DELETE /api/documents/{root_id}/versions/{version_id}/`: deletes a non-root version.

## Permissions

All objects (documents, tags, etc.) allow setting object-level permissions
with optional `owner` and / or a `set_permissions` parameters which are of
the form:

```
"owner": ...,
"set_permissions": {
    "view": {
        "users": [...],
        "groups": [...],
    },
    "change": {
        "users": [...],
        "groups": [...],
    },
}
```

!!! note

    Arrays should contain user or group ID numbers.

If these parameters are supplied the object's permissions will be overwritten,
assuming the authenticated user has permission to do so (the user must be
the object owner or a superuser).

### Retrieving full permissions

By default, the API will return a truncated version of object-level
permissions, returning `user_can_change` indicating whether the current user
can edit the object (either because they are the object owner or have permissions
granted). You can pass the parameter `full_perms=true` to API calls to view the
full permissions of objects in a format that mirrors the `set_permissions`
parameter above.

## Bulk Editing

The API supports various bulk-editing operations which are executed asynchronously.

### Documents

Document bulk operations, including the dedicated document action endpoints, return
`{"result":"OK","task_id":"…"}` when queued. Use `/api/tasks/?task_id={uuid}`
to check the task outcome. Actions that create or reprocess files may start further
consumption or reprocessing tasks and completion of the bulk task means those tasks
were scheduled, not that their file processing has finished.

For bulk operations on documents, use the endpoint `/api/documents/bulk_edit/` which accepts
a json payload of the format:

```json
{
  "documents": [LIST_OF_DOCUMENT_IDS],
  "method": METHOD, // see below
  "parameters": args // see below
}
```

The following methods are supported:

| Method                 | Parameters                                                            |
| ---------------------- | --------------------------------------------------------------------- |
| `set_correspondent`    | `{ "correspondent": CORRESPONDENT_ID }`                               |
| `set_document_type`    | `{ "document_type": DOCUMENT_TYPE_ID }`                               |
| `set_storage_path`     | `{ "storage_path": STORAGE_PATH_ID }`                                 |
| `add_tag`              | `{ "tag": TAG_ID }`                                                   |
| `remove_tag`           | `{ "tag": TAG_ID }`                                                   |
| `modify_tags`          | `{ "add_tags": [LIST_OF_TAG_IDS], "remove_tags": [LIST_OF_TAG_IDS] }` |
| `delete`               | None                                                                  |
| `reprocess`            | Optional: `{ "remote_ocr": true }`                                    |
| `set_permissions`      | `set_permissions` and / or `owner`, and optionally `merge`            |
| `modify_custom_fields` | `add_custom_fields` and `remove_custom_fields`                        |

For `reprocess`, `remote_ocr` sends the documents to the remote OCR engine, see [Remote OCR](advanced_usage.md#remote-ocr). Defaults to false.

For `set_permissions`:

- `"set_permissions": PERMISSIONS_OBJ` (see format [above](#permissions))
- `"owner": OWNER_ID or null`
- `"merge": true or false` determines if the supplied permissions will be merged with existing permissions, or overwrite them (including
  removing them). Defaults to false.

For `modify_custom_fields`:

- `"add_custom_fields": { CUSTOM_FIELD_ID: VALUE }`: JSON object consisting of custom field id:value pairs to add to the document, can also be a list of custom field IDs
  to add with empty values.
- `"remove_custom_fields": [CUSTOM_FIELD_ID]`: custom field ids to remove from the document.

#### Document-editing operations

Beginning with version 10+, the API supports individual endpoints for document-editing operations (`merge`, `rotate`, `edit_pdf`, etc), thus their documentation can be found in the API spec / viewer. Legacy document-editing methods via `/api/documents/bulk_edit/` are still supported for compatibility, are deprecated and clients should migrate to the individual endpoints before they are removed in a future version.

### Objects

Bulk editing for objects (tags, document types etc.) currently supports set permissions or delete
operations, using the endpoint: `/api/bulk_edit_objects/`, which requires a json payload of the format:

```json
{
  "objects": [LIST_OF_OBJECT_IDS],
  "object_type": "tags", "correspondents", "document_types" or "storage_paths",
  "operation": "set_permissions" or "delete",
  "owner": OWNER_ID, // optional
  "permissions": { "view": { "users": [] ... }, "change": { ... } }, // (see 'set_permissions' format above)
  "merge": true / false // defaults to false, see above
}
```

## API Versioning

The REST API is versioned.

- Versioning ensures that changes to the API don't break older
  clients.
- Clients specify the specific version of the API they wish to use
  with every request and Paperless will handle the request using the
  specified API version.
- Even if the underlying data model changes, supported older API
  versions continue to serve compatible data.
- If no version is specified, Paperless serves the configured default
  API version (currently `10`).
- Supported API versions are currently `9` and `10`.

API versions are specified by submitting an additional HTTP `Accept`
header with every request:

```
Accept: application/json; version=10
```

If an invalid version is specified, Paperless responds with
`406 Not Acceptable` and an error message in the body.

If a client wishes to verify whether it is compatible with any given
server, the following procedure should be performed:

1.  Perform an _authenticated_ request against any API endpoint. The
    server will add two custom headers to the response:

    ```
    X-Api-Version: 10
    X-Version: <server-version>
    ```

2.  Determine whether the client is compatible with this server based on
    the presence/absence of these headers and their values if present.

### API Version Deprecation Policy

Older API versions are guaranteed to be supported for at least one year
after the release of a new API version. After that, support for older
API versions may be (but is not guaranteed to be) dropped.

### API Changelog

#### Version 1

Initial API version.

#### Version 2

- Added field `Tag.color`. This read/write string field contains a hex
  color such as `#a6cee3`.
- Added read-only field `Tag.text_color`. This field contains the text
  color to use for a specific tag, which is either black or white
  depending on the brightness of `Tag.color`.
- Removed field `Tag.colour`.

#### Version 3

- Permissions endpoints have been added.
- The format of the `/api/ui_settings/` has changed.

#### Version 4

- Consumption templates were refactored to workflows and API endpoints
  changed as such.

#### Version 5

- Added bulk deletion methods for documents and objects.

#### Version 6

- Moved acknowledge tasks endpoint to be under `/api/tasks/acknowledge/`.

#### Version 7

- The format of select type custom fields has changed to return the options
  as an array of objects with `id` and `label` fields as opposed to a simple
  list of strings. When creating or updating a custom field value of a
  document for a select type custom field, the value should be the `id` of
  the option whereas previously was the index of the option.

#### Version 8

- The user field of document notes now returns a simplified user object
  rather than just the user ID.

#### Version 9

- The document `created` field is now a date, not a datetime. The
  `created_date` field is considered deprecated and will be removed in a
  future version.

#### Version 10

- The `show_on_dashboard` and `show_in_sidebar` fields of saved views have been
  removed. Relevant settings are now stored in the UISettings model. Compatibility is maintained
  for versions < 10 until support for API v9 is dropped.
- Document-editing operations such as `merge`, `rotate`, and `edit_pdf` have been
  moved from the bulk edit endpoint to their own individual endpoints. Using these methods via
  the bulk edit endpoint is still supported for compatibility with versions < 10 until support
  for API v9 is dropped.
- The `all` parameter of list endpoints is now deprecated and will be removed in a future version.
- The bulk edit objects endpoint now supports `all` and `filters` parameters to avoid having to send
  large lists of object IDs for operations affecting many objects.
- The legacy `title_content` document search parameter is deprecated and will be removed in a future version.
  Clients should use `text` for simple title-and-content search and `title_search` for title-only search.
- The task tracking system was redesigned. The tasks list (`/api/tasks/`) is now paginated, and the
  task object exposes `task_type` (formerly `task_name`) and `trigger_source` (formerly `type`). New
  read-only endpoints `/api/tasks/summary/`, `/api/tasks/status_counts/`, and `/api/tasks/active/`
  provide aggregate views, and `POST /api/tasks/run/` lets privileged users dispatch supported tasks.
  API v9 continues to serve the unpaginated list with the legacy field names until support for v9 is
  dropped.
