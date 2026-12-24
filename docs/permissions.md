---
title: Permissions
---

# Permissions

Paperless-ngx has two kinds of permissions. [Global permissions](#global-permissions) determine which parts of the
application a user can access (e.g. Documents, Tags, Settings) and [object permissions](#object-permissions) determine which
objects are visible or editable. All objects have an owner, and 'view' and 'edit' permissions which
can be granted to other users or groups.

!!! tip

    Object-level permissions only apply to the object itself. In other words, setting permissions
    for a Tag will _not_ affect the permissions of documents that have the Tag.

Object permissions can be set using the "Permissions" tab when editing documents, or by selecting documents
in the document list and choosing the "Permissions" button.

## Default permissions

Objects created via the web UI (tags, doc types, etc.) are owned by the current user with no extra permissions. You can change
this under Settings > Permissions.

Documents consumed via the consumption directory do not have an owner by default, which makes them visible to all users. Use
[workflows](workflows.md) to control the owner and permissions of new documents.

## Users and Groups

Users and groups can be managed under Administration > Users & Groups. New users are not granted any permissions, except those
inherited from any groups of which they are a member.

### Superusers

Superusers can access all parts of the front and backend application as well as any and all objects. Superuser status can only be granted by another superuser.

!!! tip

    You may want to use a regular account for day-to-day use. The first superuser can be created via
    [cli](management-commands.md#create-superuser).

### Admin Status

Admin status (Django 'staff status') grants access to viewing the paperless logs and the system status dialog
as well as accessing the Django backend.

## Global permissions {#global-permissions}

Global permissions define what areas of the app and API endpoints users can access. For example, they
determine if a user can create, edit, delete or view _any_ documents, but individual documents themselves
still have "object-level" permissions.

| Type             | Details                                                                                                                                                                                                                                                                                              |
| ---------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| AppConfig        | _Change_ or higher permissions grants access to the "Application Configuration" area.<br/>:warning: **This is a trusted, admin-level permission.** Application configuration applies instance-wide and some settings, such as OCR arguments, are passed directly to the underlying processing tools. |
| Correspondent    | Add, edit, delete or view Correspondents.                                                                                                                                                                                                                                                            |
| CustomField      | Add, edit, delete or view Custom Fields.                                                                                                                                                                                                                                                             |
| Document         | Add, edit, delete or view Documents.                                                                                                                                                                                                                                                                 |
| DocumentType     | Add, edit, delete or view Document Types.                                                                                                                                                                                                                                                            |
| Group            | Add, edit, delete or view Groups.                                                                                                                                                                                                                                                                    |
| GlobalStatistics | View aggregate object counts and statistics. This does not grant access to view individual documents.                                                                                                                                                                                                |
| History          | View the history of documents.                                                                                                                                                                                                                                                                       |
| MailAccount      | Add, edit, delete or view Mail Accounts.                                                                                                                                                                                                                                                             |
| MailRule         | Add, edit, delete or view Mail Rules.                                                                                                                                                                                                                                                                |
| Note             | Add, edit, delete or view Notes.                                                                                                                                                                                                                                                                     |
| OcrTemplate      | Add, edit, delete or view OCR Templates.                                                                                                                                                                                                                                                             |
| PaperlessTask    | View or dismiss (_Change_) File Tasks.                                                                                                                                                                                                                                                               |
| ProcessedMail    | View or delete processed mail entries.                                                                                                                                                                                                                                                               |
| SavedView        | Add, edit, delete or view Saved Views.                                                                                                                                                                                                                                                               |
| ShareLink        | Add, delete or view Share Links.                                                                                                                                                                                                                                                                     |
| ShareLinkBundle  | Add, delete or view share link bundles.                                                                                                                                                                                                                                                              |
| StoragePath      | Add, edit, delete or view Storage Paths.                                                                                                                                                                                                                                                             |
| SystemMonitoring | View the system status dialog, tasks summary and their API endpoints. Admin users also retain system status access.                                                                                                                                                                                  |
| Tag              | Add, edit, delete or view Tags.                                                                                                                                                                                                                                                                      |
| UISettings       | Add, edit, delete or view the UI settings that are used by the web app.<br/>:warning: **Users that will access the web UI must be granted at least _View_ permissions.**                                                                                                                             |
| User             | Add, edit, delete or view other user accounts via Administration > Users & Groups and `/api/users/`. These permissions are not needed for users to edit their own profile via "My Profile" or `/api/profile/`.                                                                                       |
| Workflow         | Add, edit, delete or view Workflows.<br/>Note that Workflows are global; all users who can access workflows see the same set. Workflows have other permission implications — see [Workflow permissions](workflows.md#workflow-permissions).                                                          |

## Object permissions {#object-permissions}

| Type  | Details                                                                                                                                                                                                                                                                                                           |
| ----- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Owner | By default objects are only visible and editable by their owner.<br/>Only the object owner can grant permissions to other users or groups.<br/>Additionally, only document owners can add / remove custom fields.<br/>For backwards compatibility objects can have no owner which makes them visible to any user. |
| View  | Confers the ability to view (not edit) a document, tag, etc.<br/>Users without 'view' (or higher) permissions will be shown _'Private'_ in place of the object name for example when viewing a document with a tag for which the user doesn't have permissions.                                                   |
| Edit  | Confers the ability to edit (and view) a document, tag, etc.                                                                                                                                                                                                                                                      |

For related metadata such as tags, correspondents, document types, and storage paths, object visibility and document assignment are intentionally distinct. A user may still retain or submit a known object ID when editing a document even if that related object is displayed as _Private_ or omitted from search and selection results. This allows documents to preserve existing assignments that the current user cannot necessarily inspect in detail.

## Password reset

In order to enable the password reset feature you will need to setup an SMTP backend, see
[`PAPERLESS_EMAIL_HOST`](configuration.md#PAPERLESS_EMAIL_HOST). You should also set
[`PAPERLESS_URL`](configuration.md#PAPERLESS_URL) and / or its corresponding configuration settings.

## Two-factor authentication

Users can enable two-factor authentication (2FA) for their accounts from the 'My Profile' dialog. Opening the dropdown reveals a QR code that can be scanned by a 2FA app (e.g. Google Authenticator) to generate a code. The code must then be entered in the dialog to enable 2FA. If the code is accepted and 2FA is enabled, the user will be shown a set of 10 recovery codes that can be used to login in the event that the 2FA device is lost or unavailable. These codes should be stored securely and cannot be retrieved again. Once enabled, users will be required to enter a code from their 2FA app when logging in.

Should a user lose access to their 2FA device and all recovery codes, a superuser can disable 2FA for the user from the 'Users & Groups' management screen.

If users log in via an OpenID Connect provider which already enforces multi-factor authentication, see [`PAPERLESS_SOCIAL_ACCOUNT_MFA_TRUSTED_AMR`](configuration.md#PAPERLESS_SOCIAL_ACCOUNT_MFA_TRUSTED_AMR) to skip the Paperless-ngx prompt for those logins.
