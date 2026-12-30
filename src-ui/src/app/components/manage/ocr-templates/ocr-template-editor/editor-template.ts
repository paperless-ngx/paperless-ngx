import {
  OcrTemplate,
  OcrTemplateTarget,
  OcrTemplateZone,
} from 'src/app/data/ocr-template'

/**
 * Converts between API and editor representations of OCR templates.
 * In the editor combine_format holds the full text of every field and
 * source_zones is only worked out from it when saving.
 */

export function getTextZoneNames(text: string): string[] {
  const names = (text.match(/\{[^{}]+\}/g) ?? []).map((token) =>
    token.slice(1, -1).trim()
  )
  return [...new Set(names)]
}

export function isZoneUsed(
  zone: OcrTemplateZone,
  targets: OcrTemplateTarget[]
): boolean {
  const name = zone.name.trim()
  return targets.some(
    (target) =>
      getTextZoneNames(target.combine_format).includes(name) ||
      // good enough for Jinja templates, which can't be edited here
      target.template_text.includes(name)
  )
}

function joinZones(names: string[]): string {
  return names.map((name) => `{${name}}`).join(' ')
}

export function toEditorTemplate(template: OcrTemplate): OcrTemplate {
  return {
    ...template,
    zones: template.zones.map((zone) => ({ ...zone })),
    targets: template.targets.map((target) => {
      const isPlainText = !target.template_text.includes('{')
      return {
        ...target,
        source_zones: [...target.source_zones],
        combine_format:
          target.combine_format ||
          joinZones(target.source_zones) ||
          (isPlainText ? target.template_text : ''),
        template_text: isPlainText ? '' : target.template_text,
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
