// Sections that have moved to another page, by the page they used to be on. The
// server never sees the "#section" part of a link, so old links have to be
// forwarded from here. The old FAQ page is served by the 404 page.
const moved = {
	setup: {
		'bare-metal': ['bare_metal'],
		migration: ['migrating-to-paperless-ngx', 'migration_ng', 'migration_paperless', 'migration_lsio'],
		'migration-v3': ['upgrading'],
	},
	administration: {
		'management-commands': ['management-commands', 'exporter', 'importer', 'retagger', 'managing-the-automatic-matching-algorithm', 'thumbnails', 'index', 'llm-index', 'clearing-the-database-read-cache', 'renamer', 'sanity-checker', 'fetching-e-mail', 'archiver', 'fuzzy_duplicate', 'prune-history', 'create-superuser'],
	},
	usage: {
		advanced_usage: ['remote-ocr'],
		development: ['architecture'],
		email: ['incoming-mail', 'processed-mail', 'oauth-email-setup'],
		permissions: ['permissions', 'default-permissions', 'users-and-groups', 'superusers', 'admin-status', 'global-permissions', 'object-permissions', 'password-reset', 'two-factor-authentication'],
		'ocr-templates': ['ocr-templates', 'creating-a-template', 'zone-settings', 'combining-zones', 'when-templates-run', 'running-templates-manually'],
		searching: ['basic-usage_searching', 'global-search', 'document-searches', 'combining-terms', 'searching-by-field', 'wildcards', 'searching-by-date', 'searching-custom-fields', 'searching-notes', 'searching-barcodes'],
		workflows: ['workflows', 'workflow-triggers', 'workflow-trigger-types', 'workflow-trigger-filters', 'running-a-workflow-manually', 'workflow-actions', 'workflow-action-types', 'workflow-action-assignment', 'workflow-action-removal', 'workflow-action-email', 'workflow-action-webhook', 'workflow-action-move-to-trash', 'workflow-action-password-removal', 'workflow-action-remote-ocr', 'workflow-action-apply-ai-suggestions', 'workflow-placeholders', 'examples', 'workflow-permissions'],
		ai: ['ai-features', 'ai-enhanced-suggestions', 'document-chat'],
	},
	advanced_usage: {
		matching: ['matching', 'automatic-matching'],
		'file-names': ['file-name-handling', 'filename-format-variables', 'empty-placeholders', 'storage-paths', 'filename-templates', 'custom-jinja2-filters', 'custom-field-access', 'datetime-formatting', 'date-localization', 'format-presets', 'additional-variables'],
		barcodes: ['barcodes', 'document-splitting', 'archive-serial-number-assignment', 'tag-assignment', 'splitting-on-tag-barcodes', 'barcode-contents', 'collate', 'summary', 'usage-example', 'things-that-could-go-wrong', 'interaction-with-subdirs-as-tags', 'interaction-with-document-splitting'],
		authentication: ['sso-and-third-party-authentication-with-paperless-ngx', 'remote-user-authentication', 'openid-connect-and-social-authentication', 'disabling-regular-login'],
		ai: ['ai-features', 'enabling-the-ai-features', 'ai-assisted-suggestions', 'the-llm-index-rag-and-similar-documents', 'document-chat', 'ai-security-notes'],
	},
}

const [, base, from] = location.pathname.match(/^(.*\/)([^/]+?)(?:\.html|\/)?$/) ?? []
const id = location.hash.slice(1)
const page = from === 'faq' ? 'troubleshooting' : Object.keys(moved[from] ?? {}).find((name) => moved[from][name].includes(id))
if (page) {
	location.replace(`${base}${page}/${location.hash}`)
}
