// Sections that have moved to another page, by the page they used to be on. The
// server never sees the "#section" part of a link, so old links have to be
// forwarded from here. The old FAQ page is served by the 404 page.
const moved = {
	setup: {
		'bare-metal': ['bare_metal'],
		migration: ['migrating-to-paperless-ngx', 'migration_ng', 'migration_paperless', 'migration_lsio'],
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
		workflows: ['workflows', 'workflow-triggers', 'workflow-trigger-types', 'workflow-trigger-filters', 'running-a-workflow-manually', 'workflow-action-types', 'workflow-action-assignment', 'workflow-action-removal', 'workflow-action-email', 'workflow-action-webhook', 'workflow-action-move-to-trash', 'workflow-action-password-removal', 'workflow-action-remote-ocr', 'workflow-action-apply-ai-suggestions', 'workflow-placeholders', 'examples', 'workflow-permissions'],
		ai: ['ai-features', 'document-chat'],
	},
	advanced_usage: {
		matching: ['matching', 'automatic-matching'],
		'file-names': ['file-name-handling', 'filename-format-variables', 'empty-placeholders', 'storage-paths', 'filename-templates', 'custom-field-access', 'datetime-formatting', 'date-localization', 'additional-variables'],
		barcodes: ['barcodes', 'document-splitting', 'archive-serial-number-assignment', 'tag-assignment', 'splitting-on-tag-barcodes', 'barcode-contents', 'collate', 'usage-example', 'things-that-could-go-wrong', 'interaction-with-subdirs-as-tags', 'interaction-with-document-splitting'],
		authentication: ['sso-and-third-party-authentication-with-paperless-ngx', 'remote-user-authentication', 'openid-connect-and-social-authentication', 'disabling-regular-login'],
		ai: ['ai-features', 'enabling-the-ai-features', 'ai-assisted-suggestions', 'the-llm-index-rag-and-similar-documents', 'document-chat', 'ai-security-notes'],
	},
}

// These sections changed their heading as well as their page.
const renamed = {
	'setup#upgrading': 'migration-v3/#v3-migration-guide',
	'usage#workflow-actions': 'workflows/#workflow-action-types',
	'usage#ai-enhanced-suggestions': 'ai/#ai-assisted-suggestions',
	'advanced_usage#custom-jinja2-filters': 'file-names/#filename-templates',
	'advanced_usage#format-presets': 'file-names/#date-localization',
	'advanced_usage#summary': 'barcodes/#collate',
	'faq#whats-the-general-plan-for-paperless-ngx': '#feature-requests',
	'faq#im-using-docker-where-are-my-documents': 'troubleshooting/#where-are-my-documents-stored',
	'faq#lets-say-i-want-to-switch-tools-in-a-year-can-i-easily-move-to-other-systems': 'troubleshooting/#can-i-easily-move-to-another-system',
	'faq#what-file-types-does-paperless-ngx-support': 'usage/#supported-file-types',
	'faq#are-duplicate-documents-rejected': 'usage/#duplicate-documents',
	'faq#will-paperless-ngx-run-on-raspberry-pi': 'setup/#less-powerful-devices',
	'faq#how-do-i-install-paperless-ngx-on-raspberry-pi': 'setup/#less-powerful-devices',
	'faq#how-do-i-run-this-on-unraid': 'setup/#docker',
	'faq#how-do-i-run-this-on-my-toaster': 'setup/#less-powerful-devices',
	'faq#does-paperless-ngx-use-ai-and-is-my-data-private': 'ai/#ai-features',
}

const [, path, from] = location.pathname.match(/^(.*\/)([^/]+?)(?:\.html|\/)?$/) ?? []
// Keep redirects on this origin even when the path starts with //.
const base = location.origin + path
const id = location.hash.slice(1)
const target = renamed[`${from}#${id}`]
if (target) {
	location.replace(base + target)
} else if (from === 'faq') {
	location.replace(`${base}troubleshooting/${location.hash || '#frequently-asked-questions'}`)
} else {
	const page = Object.keys(moved[from] ?? {}).find((name) => moved[from][name].includes(id))
	if (page) {
		location.replace(`${base}${page}/${location.hash}`)
	}
}
