import { OcrTemplateTarget, OcrTemplateZone } from 'src/app/data/ocr-template'

export const ZONE_TOKEN = /\{([^{}]+)\}/g

export function getTextZoneNames(text: string): string[] {
  return Array.from(text.matchAll(ZONE_TOKEN), ([, name]) => name.trim())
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
  const basic = text.replace(/\{\{ zones\["([^"]+)"\] \}\}/g, '{$1}')
  return toAdvancedText(basic) === text ? basic : null
}

export function isZoneUsed(
  zone: OcrTemplateZone,
  targets: OcrTemplateTarget[]
): boolean {
  const name = zone.name.trim()
  return targets.some(({ advanced, template_text }) =>
    advanced
      ? template_text.includes(`zones[${JSON.stringify(name)}]`) ||
        template_text.includes(`zones['${name}']`)
      : getTextZoneNames(template_text).includes(name)
  )
}
