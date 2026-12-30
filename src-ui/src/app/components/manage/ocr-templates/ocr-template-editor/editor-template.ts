import {
  OcrTemplate,
  OcrTemplateTarget,
  OcrTemplateZone,
} from 'src/app/data/ocr-template'

/** Basic fields keep their full text in combine_format until saved, advanced ones in template_text. */
export interface EditorTarget extends OcrTemplateTarget {
  advanced: boolean
}

export interface EditorTemplate extends OcrTemplate {
  targets: EditorTarget[]
}

export const ZONE_TOKEN = /\{([^{}]+)\}/g

export function getTextZoneNames(text: string): string[] {
  const names = Array.from(text.matchAll(ZONE_TOKEN), (match) =>
    match[1].trim()
  )
  return [...new Set(names)]
}

export function hasInvalidBraces(text: string): boolean {
  return /\{\s*\}/.test(text) || /[{}]/.test(text.replace(ZONE_TOKEN, ''))
}

/** The zones named in zones["name"] and combine(format, ["name"]). */
export function getTemplateZoneNames(text: string): string[] {
  const lists = [
    ...text.matchAll(/\bzones\s*\[([^\]]*)\]/g),
    ...text.matchAll(/\bcombine\s*\([^[]*\[([^\]]*)\]/g),
  ]
  return lists.flatMap(([, list]) =>
    Array.from(
      list.matchAll(/"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)'/g),
      ([, double, single]) => (double ?? single).replace(/\\(.)/g, '$1')
    )
  )
}

export function getZonePlaceholder(name: string): string {
  return `{{ zones[${JSON.stringify(name)}] }}`
}

export function toAdvancedText(text: string): string {
  return text.replace(ZONE_TOKEN, (_, name: string) =>
    getZonePlaceholder(name.trim())
  )
}

/** Returns null if the text does more than insert zones. */
export function toBasicText(text: string): string | null {
  const names: string[] = []
  const rest = text.replace(
    /\{\{\s*zones\[(?:"([^"\\{}]+)"|'([^'\\{}]+)')\]\s*\}\}/g,
    (_, double: string, single: string) => {
      names.push(double ?? single)
      return '\0'
    }
  )
  if (/[{}]/.test(rest)) return null
  return rest.replace(/\0/g, () => `{${names.shift()}}`)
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
      getTemplateZoneNames(target.template_text).includes(name)
  )
}

function joinZones(names: string[]): string {
  return names.map((name) => `{${name}}`).join(' ')
}

export function toEditorTemplate(template: OcrTemplate): EditorTemplate {
  return {
    ...template,
    zones: template.zones.map((zone) => ({ ...zone })),
    targets: template.targets.map((target) => {
      // Literal {names} in template text must never become tokens.
      const advanced = /[{}]/.test(target.template_text)
      return {
        ...target,
        source_zones: [...target.source_zones],
        combine_format:
          target.combine_format ||
          joinZones(target.source_zones) ||
          (advanced ? '' : target.template_text),
        template_text: advanced ? target.template_text : '',
        advanced,
      }
    }),
  }
}

export function toApiTarget({
  advanced,
  ...target
}: EditorTarget): OcrTemplateTarget {
  if (advanced) return target
  const text = target.combine_format
  const names = getTextZoneNames(text)
  return {
    ...target,
    source_zones: names,
    combine_format: names.length && text !== joinZones(names) ? text : '',
    template_text: names.length ? '' : text,
  }
}

export function isBlank(target: EditorTarget): boolean {
  return !(
    target.advanced ? target.template_text : target.combine_format
  ).trim()
}

export function toApiTemplate(template: EditorTemplate): OcrTemplate {
  return {
    ...template,
    zones: template.zones.map((zone) => ({ ...zone })),
    targets: template.targets
      .filter((target) => !isBlank(target))
      .map(toApiTarget),
  }
}
