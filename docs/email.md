---
title: Email
description: Import documents and attachments from your email accounts, with mail rules and support for Gmail and Outlook.
---

# Incoming Email {#incoming-mail}

Paperless-ngx can consume documents from your email accounts. Under "Mail" in the web UI, add a mail account and then
one or more mail rules, which define what paperless does with your mail:

1.  Connect to the mail server.
2.  Fetch all matching mails, as defined by the folder, maximum age and filters.
3.  Consume any attachments, the mail itself or both, using the metadata provided in the rule for the new documents.
4.  Perform the rule action on mails that documents were consumed from.

By default paperless checks for new mail every 10 minutes, see [`PAPERLESS_EMAIL_TASK_CRON`](configuration.md#PAPERLESS_EMAIL_TASK_CRON).
Rules are processed in order, so you can define catch-all rules and have them executed last. For example, such a rule
could assign an "Unknown mail document" tag so you can inspect them further.

File name filters for attachments can include wildcards and multiple patterns separated by a comma.

## Mail actions

Actions also ensure that the same mail is not consumed twice:

- **Delete:** Immediately deletes mail that paperless has consumed
  documents from. Use with caution.
- **Mark as read:** Mark consumed mail as read (the default). Paperless will not
  consume documents from already read mails. If you read a mail before
  paperless sees it, it will be ignored.
- **Flag:** Sets the 'important' flag on mails with consumed
  documents. Paperless will not consume flagged mails.
- **Move to folder:** Moves consumed mails out of the way so that
  paperless won't consume them again.
- **Add custom Tag:** Adds a custom tag to mails with consumed
  documents (the IMAP standard calls these "keywords"). Paperless
  will not consume mails already tagged. Not all mail servers support
  this feature!
  For colored tags in Apple Mail use `apple:<color>` (e.g. _apple:green_). Available colors are _red_, _orange_, _yellow_, _blue_, _green_, _violet_ and _grey_.

!!! warning

    Actions are performed on all mails paperless has consumed documents from, but the actual consumption
    process may still fail for some reason. Be careful with **Delete**, as this can leave you with missing documents.

!!! tip

    You can set up a special folder in your mail account for paperless, move mails into it automatically or manually,
    and tell paperless to move them to another folder after consumption.

!!! note

    Sub-folders are separated with different characters depending on the mail server, commonly ".", "/" or "\|". If a folder is
    not found, paperless will list all folders found in the account in the logs.

## Processed Mail

Paperless keeps track of emails it has processed in order to avoid processing them again. You can see these with "View Processed Mail" for
each mail rule. To re-process a message, delete its entry and it will be processed the next time mail is fetched.

## OAuth Email Setup

Gmail and Outlook accounts can be connected using OAuth2. You will need to create a 'developer' app with the respective provider and obtain the client ID and client secret and set the appropriate [configuration variables](configuration.md#email_oauth). You will also need to set either [`PAPERLESS_OAUTH_CALLBACK_BASE_URL`](configuration.md#PAPERLESS_OAUTH_CALLBACK_BASE_URL) or [`PAPERLESS_URL`](configuration.md#PAPERLESS_URL) to the correct value for the OAuth2 flow to work correctly.

User-maintained instructions for setting up the app with Google or Microsoft can be found in [the wiki](https://github.com/paperless-ngx/paperless-ngx/wiki/Email-OAuth-App-Setup).

Once set up, buttons to connect a Gmail or Outlook account appear on the "Mail" page. After authenticating, enter and save your email address for
the newly-created account. It will then work as any other email account, and refreshing tokens is handled automatically.
