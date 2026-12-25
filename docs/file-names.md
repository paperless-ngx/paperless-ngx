---
title: File Names
description: Control how Paperless-ngx names and organizes files on disk, using storage paths, placeholders and Jinja templates.
---

# File Names and Storage Paths {#file-name-handling}

By default, paperless names your files using the identifier which it has assigned to each document, e.g. `0000123.pdf`. This isn't necessarily a
bad thing, because you normally don't have to access these files manually. However, you can use the
[`PAPERLESS_FILENAME_FORMAT`](configuration.md#PAPERLESS_FILENAME_FORMAT) option or [storage paths](#storage-paths) to name your files differently and
organize them in folders. For example:

```bash
PAPERLESS_FILENAME_FORMAT={{ created_year }}/{{ correspondent }}/{{ title }}
```

will create a directory structure as follows:

```
2019/
  My bank/
    Statement January.pdf
    Statement February.pdf
2020/
  My bank/
    Statement January.pdf
    Letter.pdf
    Letter_01.pdf
  Shoe store/
    My new shoes.pdf
```

The file extension is added automatically. If two documents would have the same filename, `_01`, `_02`, etc is appended. The files of
[document versions](usage.md#document-file-versions) also get a suffix such as `_v1`.

Files are renamed automatically when you change a document or a storage path. After changing `PAPERLESS_FILENAME_FORMAT`, run the
[document renamer](management-commands.md#renamer) to move existing files.

!!! warning

    Do not manually move or rename files in the media folder. Paperless will report them as missing and won't be able to find them.

## Storage paths

Storage paths allow you to use different formats for different documents. Each storage path has its own format, which follows the same rules as
`PAPERLESS_FILENAME_FORMAT`, and can be assigned to documents manually or using [matching](matching.md).

Documents without a storage path use `PAPERLESS_FILENAME_FORMAT`.

For example, you could define the following two storage paths:

1.  Normal communications are put into a folder structure sorted by
    `year/correspondent`
2.  Communications with insurance companies are stored in a flat
    structure with longer file names, but containing the full date of
    the correspondence.

```
By Year = {{ created_year }}/{{ correspondent }}/{{ title }}
Insurances = Insurances/{{ correspondent }}/{{ created_year }}-{{ created_month }}-{{ created_day }} {{ title }}
```

This might give you the following result:

```text
2019/                                   # By Year
   My bank/
     Statement January.pdf
     Statement February.pdf

Insurances/                             # Insurances
   Healthcare 123/
     2022-01-01 Statement January.pdf
     2022-02-02 Letter.pdf
     2022-02-03 Letter.pdf
   Dental 456/
     2021-12-01 New Conditions.pdf
```

## Placeholders {#filename-format-variables}

| Placeholder      | Value                                            |
| ---------------- | ------------------------------------------------ |
| `title`          | Title of the document                            |
| `correspondent`  | Name of the correspondent                        |
| `document_type`  | Name of the document type                        |
| `tag_list`       | Comma separated list of all tags                 |
| `asn`            | Archive serial number                            |
| `owner_username` | Username of the document owner                   |
| `original_name`  | Original filename without the extension          |
| `doc_pk`         | The paperless identifier of the document         |
| `created`        | Date the document was created, e.g. `2024-03-14` |
| `added`          | Date the document was added to paperless         |

Parts of the `created` and `added` dates are available by adding `_year`, `_year_short`, `_month`, `_month_name`, `_month_name_short` or `_day`, e.g.
`{{ created_year }}` or `{{ added_month_name }}`.

Characters which are not allowed in filenames (such as `: \ /`) are replaced with dashes. If there is an error in the format, or it points
to a location outside the media directory, the default naming is used instead.

!!! warning

    Long filenames, in particular when using `{{ tag_list }}`, may run into the limits of your operating system's maximum path lengths. In that case,
    files will keep their previous path and the issue is logged.

### Empty placeholders

Empty placeholders are replaced with "none". With [`PAPERLESS_FILENAME_FORMAT_REMOVE_NONE`](configuration.md#PAPERLESS_FILENAME_FORMAT_REMOVE_NONE)
enabled they are removed instead, including any space before them and empty directories.

## Templates {#filename-templates}

Formats are [Jinja templates](https://jinja.palletsprojects.com/en/3.1.x/templates/), so you can also use
[logical structures](https://jinja.palletsprojects.com/en/3.1.x/templates/#list-of-control-structures)
and [filters](https://jinja.palletsprojects.com/en/3.1.x/templates/#id11). Templates can span multiple lines, and are rendered into a single line.

### Additional variables {#additional-variables}

- `tag_name_list`: A list of the tag names, ordered by name.
- `custom_fields`: The custom fields of the document by name, each with a `type` and `value`.
- `document`: An object with the fields `id`, `pk`, `title`, `content`, `page_count`, `created`, `added`, `modified`, `mime_type`,
  `checksum`, `archive_checksum`, `archive_serial_number`, `filename`, `archive_filename` and `original_filename`. The
  `correspondent`, `document_type`, `storage_path`, `owner` and `tags` are available as nested objects, e.g. `document.correspondent.name`.

### Custom fields {#custom-field-access}

If the name of the field has no spaces, you can access it directly:

```jinja
{% if "Invoice" in custom_fields %}
  invoices/{{ custom_fields.Invoice.value }}
{% else %}
  not-invoices/{{ title }}
{% endif %}
```

The `get_cf_value` filter works with any name, and can provide a default if the document does not have the field:

```jinja
invoices/{{ custom_fields | get_cf_value('Invoice Number', 'unknown') }}
```

### Formatting dates {#datetime-formatting}

The `datetime` filter formats a date using Python's
[format codes](https://docs.python.org/3/library/datetime.html#strftime-and-strptime-format-codes):

```jinja
{{ created | datetime('%B %d, %Y') }}
<!-- Output: "January 15, 2024" -->

{{ custom_fields | get_cf_value('Date Field', '2024-01-01') | datetime('%Y/%m') }}
<!-- Output: "2024/01" -->
```

### Localizing dates {#date-localization}

The `localize_date` filter formats a date in a specific language. It takes a format, either `short`, `medium`, `long`, `full` or a
[custom pattern](https://unicode.org/reports/tr35/tr35-dates.html#Date_Format_Patterns), and a locale:

```jinja
{{ document.created | localize_date('medium', 'en_US') }}
<!-- Output: "Jan 15, 2024" -->

{{ document.created | localize_date('full', 'en_US') }}
<!-- Output: "Monday, January 15, 2024" -->

{{ document.created | localize_date('medium', 'fr_FR') }}
<!-- Output: "15 janv. 2024" -->

{{ document.created | localize_date('MMMM yyyy', 'fr_FR') }}
<!-- Output: "janvier 2024" -->
```

### Simplifying text

The `slugify` filter converts text to lowercase letters, numbers and dashes:

```jinja
{{ title | slugify }}
```

### More examples

Folders by archive serial number:

```jinja
{% if document.archive_serial_number and document.archive_serial_number <= 200 %}
  asn-000-200
{% elif document.archive_serial_number and document.archive_serial_number <= 400 %}
  asn-201-400
{% else %}
  other
{% endif %}
/{{ title }}
```

Folders by file type:

```jinja
{% if document.mime_type == "application/pdf" %}
  pdfs
{% elif document.mime_type == "image/png" %}
  pngs
{% else %}
  others
{% endif %}
/{{ title }}
```
