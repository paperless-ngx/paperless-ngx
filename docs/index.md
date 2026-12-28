---
title: Open-source, self-hosted document management system
description: Free, open-source and self-hosted document management. Turn paper into a searchable online archive with OCR, automatic tagging and workflows.
hide:
  - navigation
  - toc
---

<div class="home-hero" markdown>

# ![Paperless-ngx](assets/logo_full_black.svg#only-light){.no-lightbox} ![Paperless-ngx](assets/logo_full_eee.svg#only-dark){.no-lightbox}

**Paperless-ngx** is a _community-supported_ open-source document management system that transforms your
physical documents into a searchable online archive so you can keep, well, _less paper_.

[Get started](setup.md){ .md-button .md-button--primary }
[Demo](https://demo.paperless-ngx.com){ .md-button .md-button--secondary target=\_blank }

<div class="demo-sponsor">
  <span>Demo hosting by</span>
  <a href="https://fyrastack.com" target="_blank" rel="noopener">
    <img src="assets/sponsors/fyra-stack.svg" alt="" class="no-lightbox" width="20" height="20"> Fyra Stack
  </a>
</div>

<div class="home-hero-shot" markdown>
![The document list](assets/screenshots/documents-smallcards.png#only-light)
![The document list in dark mode](assets/screenshots/documents-smallcards-dark.png#only-dark)

<div class="home-phone" markdown>
![The document list on a phone](assets/screenshots/mobile2.png)
</div>

</div>

</div>

<div class="home-stats">
  <a href="#paperless-a-history"><strong>10+</strong> Years in development</a>
  <a href="https://github.com/paperless-ngx/paperless-ngx/pkgs/container/paperless-ngx"><strong>240M+</strong> Image downloads</a>
  <a href="https://github.com/paperless-ngx/paperless-ngx"><strong>50k+</strong> GitHub stars</a>
  <a href="https://github.com/paperless-ngx/paperless-ngx/graphs/contributors"><strong>450+</strong> Contributors</a>
</div>

<div class="home-ai" markdown>

## Document management with smarts { .home-heading }

<div class="home-showcase" markdown>
<div markdown>

### Suggestions

Get suggested titles, dates, tags, correspondents, document types and storage paths, informed by similar documents you already have. Workflows can apply them automatically.

</div>

<div class="home-demo">
<video class="home-demo-light" src="assets/screenshots/suggest-light.mp4" poster="assets/screenshots/suggest-light.webp" width="1400" height="868" aria-label="Accepting AI suggestions for the title, date, correspondent, document type, tags and amount of a scanned invoice" autoplay muted loop playsinline></video>
<video class="home-demo-dark" src="assets/screenshots/suggest-dark.mp4" poster="assets/screenshots/suggest-dark.webp" width="1400" height="868" aria-label="Accepting AI suggestions for the title, date, correspondent, document type, tags and amount of a scanned invoice" autoplay muted loop playsinline></video>
</div>

</div>

<div class="home-showcase" markdown>
<div markdown>

### Automation

[Workflows](workflows.md) run when documents are added, when they change or on a schedule. Assign tags and permissions, apply AI suggestions, send emails, call webhooks and more.

</div>

![A workflow which applies AI suggestions, assigns metadata and sends an email when a document is added](assets/screenshots/automation-light.webp#only-light){loading=lazy}
![A workflow which applies AI suggestions, assigns metadata and sends an email when a document is added](assets/screenshots/automation-dark.webp#only-dark){loading=lazy}

</div>

<div class="home-showcase" markdown>
<div markdown>

### Organization

Tags, correspondents, document types and your own custom fields, with saved views for the documents you need most. All in a beautiful, modern web application, in light or dark.

</div>

![A saved view of bills with their tags, amounts and payment status](assets/screenshots/organize-light.webp#only-light){loading=lazy}
![A saved view of bills with their tags, amounts and payment status](assets/screenshots/organize-dark.webp#only-dark){loading=lazy}

</div>

<div class="home-showcase" markdown>
<div markdown>

### Document chat

Ask questions about a single document or many at once. Answers include links to the source documents.

</div>

![Asking about recent electricity bills in the document chat](assets/screenshots/chat-light.webp#only-light){loading=lazy}
![Asking about recent electricity bills in the document chat](assets/screenshots/chat-dark.webp#only-dark){loading=lazy}

</div>

<div class="grid home-smart" markdown>

<div class="card" markdown>

### :lucide-brain-circuit: Learns from your documents

Paperless-ngx trains a neural network on the documents you have already filed, and uses it to assign tags, correspondents, document types and storage paths to new ones.

Set a tag or correspondent to _Auto_ and there are no rules to write. It's built in, with no LLM involved, and runs entirely on your own server.

[Automatic matching](matching.md#automatic-matching)

</div>

<div class="card" markdown>

### :lucide-sparkles: Works with your choice of LLM

AI suggestions and chat use a local model with Ollama, or any OpenAI-compatible API.

Opt-in and disabled by default. With a local model, your documents are never sent to an outside provider.

[AI features](ai.md)

</div>

</div>

</div>

## Features { .home-heading }

<div class="grid home-features" markdown>

<div class="card" markdown>
:lucide-scan-text: **OCR**

Adds searchable and selectable text to your documents, even those scanned with only images. Uses the open-source Tesseract engine to recognize more than 100 languages.
</div>

<div class="card" markdown>
:lucide-search: **Full text search**

Auto completion, highlighting and results sorted by relevance, plus searching for similar documents.
</div>

<div class="card" markdown>
:lucide-text-cursor-input: **Custom fields**

Add your own fields of various data types to documents, then search and filter by them.
</div>

<div class="card" markdown>
:lucide-scan-line: **Zone OCR**

Draw zones on a sample document, and [OCR templates](ocr-templates.md) fill in fields such as an account number on every new one like it.
</div>

<div class="card" markdown>
:lucide-mail: **Email processing**[^1]

Import documents from multiple email accounts, with rules for each account, then mark messages as read, move or delete them.
</div>

<div class="card" markdown>
:lucide-users: **Multi-user permissions**

Supports 'global' permissions as well as permissions per document or object.
</div>

<div class="card" markdown>
:lucide-hard-drive: **Your data, on your server**

Your data is stored locally and is never transmitted or shared in any way, unless you explicitly choose to do so.
</div>

<div class="card" markdown>
:lucide-folder-tree: **Plain files on disk**

Unaltered originals are stored alongside PDF/A versions designed for long-term storage. Filenames and folders can be configured freely.
</div>

<div class="card" markdown>
:lucide-history: **Document versions**

Keep multiple versions of a document's file under a single entry, sharing one set of metadata.
</div>

</div>

Paperless-ngx also includes:

- Support for PDF documents, images, plain text files, Office documents (Word, Excel, PowerPoint, and LibreOffice equivalents)[^1] and more.
- Bulk editing of tags, correspondents, types and more.
- Shareable public links with optional expiration.
- Remote OCR with Azure AI (opt-in).
- Parallel processing of documents on multi core systems.
- A sanity checker that makes sure your document archive is in good health.

[^1]: Office document and email consumption support is optional and provided by Apache Tika (see [configuration](configuration.md#tika))

## Ecosystem { .home-heading }

<div class="grid home-features" markdown>

<div class="card" markdown>
:lucide-smartphone: **Mobile and desktop apps**

Scan, upload, search and manage your documents with [community apps](https://github.com/paperless-ngx/paperless-ngx/wiki/Related-Projects#mobile--desktop-apps) for iOS, Android, macOS, Windows and Linux.
</div>

<div class="card" markdown>
:lucide-puzzle: **Add-ons and plugins**

Extend Paperless-ngx with [add-ons](https://github.com/paperless-ngx/paperless-ngx/wiki/Related-Projects#add-ons), [scripts](https://github.com/paperless-ngx/paperless-ngx/wiki/Related-Projects#scripts) and [parser plugins](https://github.com/paperless-ngx/paperless-ngx/wiki/Related-Projects#parser-plugins) for more file types.
</div>

<div class="card" markdown>
:lucide-braces: **REST API**

Connect your own tools with the [REST API](api.md), or start from an existing [API client](https://github.com/paperless-ngx/paperless-ngx/wiki/Related-Projects#api-clients).
</div>

</div>

The apps, add-ons and clients are built and maintained by the community. See [the wiki](https://github.com/paperless-ngx/paperless-ngx/wiki/Related-Projects) for the full list, or to add your own.

## Screenshots { .home-heading }

<div class="home-showcase" markdown>
<div markdown>

### Dashboard

The dashboard shows saved views which can be sorted. Documents can be uploaded with the button or dropped anywhere in the application.

</div>

![The dashboard with saved views and statistics](assets/screenshots/dashboard.png){loading=lazy}

</div>

<div class="home-showcase" markdown>
<div markdown>

### Search

Results are sorted by relevance, and highlighting shows you which parts of the document matched the query.

</div>

![Search results with highlighted matches](assets/screenshots/search-results.png){loading=lazy}

</div>

<div class="home-showcase" markdown>
<div markdown>

### Editing

Edit a document's details, including custom fields, side by side with the document itself.

</div>

![Editing a document next to its preview](assets/screenshots/custom_field2.png){loading=lazy}

</div>

<div class="home-showcase" markdown>
<div markdown>

### Filtering and bulk editing

Quickly find documents with extensive filtering, then set tags, correspondents, permissions and more on all of them at once.

</div>

![Bulk editing the tags of selected documents](assets/screenshots/bulk-edit.png){loading=lazy}

</div>

## Paperless, a history

Paperless-ngx is the official successor to the original [Paperless](https://github.com/the-paperless-project/paperless) & [Paperless-ng](https://github.com/jonaswinkler/paperless-ng) projects and is designed to distribute the responsibility of advancing and supporting the project among a team of people. [Consider joining us!](https://github.com/paperless-ngx/paperless-ngx#community-support)

Further discussion of the transition between these projects can be found at
[ng#1599](https://github.com/jonaswinkler/paperless-ng/issues/1599) and [ng#1632](https://github.com/jonaswinkler/paperless-ng/issues/1632).

## Support

Community support is available via [GitHub Discussions](https://github.com/paperless-ngx/paperless-ngx/discussions/) and [the Matrix chat room](https://matrix.to/#/#paperless:matrix.org).

### Feature Requests

Feature requests can be submitted via [GitHub Discussions](https://github.com/paperless-ngx/paperless-ngx/discussions/categories/feature-requests) where you can search for existing ideas, add your own and vote for the ones you care about.

### Bugs

For bugs please [open an issue](https://github.com/paperless-ngx/paperless-ngx/issues) or [start a discussion](https://github.com/paperless-ngx/paperless-ngx/discussions/categories/support) if you have questions.

## Contributing

People interested in continuing the work on paperless-ngx are encouraged to reach out on [GitHub](https://github.com/paperless-ngx/paperless-ngx) or [the Matrix chat room](https://matrix.to/#/#paperless:matrix.org). If you would like to contribute to the project on an ongoing basis there are multiple teams (frontend, ci/cd, etc) that could use your help so please reach out!

### Translation

Paperless-ngx is available in many languages that are coordinated on [Crowdin](https://crowdin.com/project/paperless-ngx). If you want to help out by translating paperless-ngx into your language, please head over to the [Paperless-ngx project at Crowdin](https://crowdin.com/project/paperless-ngx), and thank you!

## Scanners & Software

Paperless-ngx is compatible with many different scanners and scanning tools. A user-maintained list of scanners and other software is available on [the wiki](https://github.com/paperless-ngx/paperless-ngx/wiki/Scanner-&-Software-Recommendations).
