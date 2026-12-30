import {
  OcrTemplate,
  OcrTemplateTarget,
  OcrTemplateZone,
} from 'src/app/data/ocr-template'

const ZONE_TOKEN = /\{([^{}]+)\}/g

export function getTextZoneNames(text: string): string[] {
  const names = Array.from(text.matchAll(ZONE_TOKEN), (match) =>
    match[1].trim()
  )
  return [...new Set(names)]
}

export function hasInvalidBraces(text: string): boolean {
  return /\{\s*\}/.test(text) || /[{}]/.test(text.replace(ZONE_TOKEN, ''))
}

function templateUsesZone(text: string, name: string): boolean {
  // Check the two supported forms without interpreting or rewriting Jinja.
  for (const match of text.matchAll(/\bzones\s*\[\s*(['"])(.*?)\1\s*\]/g)) {
    if (match[2] === name) return true
  }
  for (const match of text.matchAll(/\bcombine\s*\([^[]*\[([^\]]*)\]/g)) {
    if (match[1].includes(`"${name}"`) || match[1].includes(`'${name}'`))
      return true
  }
  return false
}

export function isZoneUsed(
  zone: OcrTemplateZone,
  targets: OcrTemplateTarget[]
): boolean {
  const name = zone.name.trim()
  if (!name) return false
  return targets.some(
    (target) =>
      getTextZoneNames(target.combine_format).includes(name) ||
      (target.template_text && templateUsesZone(target.template_text, name))
  )
}

function joinZones(names: string[]): string {
  return names.map((name) => `{${name}}`).join(' ')
}

/** Editable fields store their full text in combine_format until saved. */
export function toEditorTemplate(template: OcrTemplate): OcrTemplate {
  return {
    ...template,
    zones: template.zones.map((zone) => ({ ...zone })),
    targets: template.targets.map((target) => {
      // Keep braced API text read-only so literal {names} never become tokens.
      const readOnly = /[{}]/.test(target.template_text)
      return {
        ...target,
        source_zones: [...target.source_zones],
        combine_format:
          target.combine_format ||
          joinZones(target.source_zones) ||
          (readOnly ? '' : target.template_text),
        template_text: readOnly ? target.template_text : '',
      }
    }),
  }
}

export function toApiTemplate(template: OcrTemplate): OcrTemplate {
  return {
    ...template,
    zones: template.zones.map((zone) => ({ ...zone })),
    targets: template.targets
      .filter((target) => target.template_text || target.combine_format.trim())
      .map((target) => {
        if (target.template_text) return { ...target }
        const text = target.combine_format
        const names = getTextZoneNames(text)
        return {
          ...target,
          source_zones: names,
          combine_format: names.length && text !== joinZones(names) ? text : '',
          template_text: names.length ? '' : text,
        }
      }),
  }
}
