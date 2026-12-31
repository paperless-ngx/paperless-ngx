import { OcrTemplateTarget, OcrTemplateZone } from 'src/app/data/ocr-template'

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

/** The zones named as zones["name"]. */
export function getTemplateZoneNames(text: string): string[] {
  return Array.from(
    text.matchAll(
      /\bzones\s*\[\s*(?:"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)')\s*\]/g
    ),
    ([, double, single]) => (double ?? single).replace(/\\(.)/g, '$1')
  )
}

export function getTargetZoneNames(target: OcrTemplateTarget): string[] {
  return target.advanced
    ? getTemplateZoneNames(target.template_text)
    : getTextZoneNames(target.template_text)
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
  return (
    !!name &&
    targets.some((target) => getTargetZoneNames(target).includes(name))
  )
}
