import {
  OcrTemplate,
  OcrTemplateTarget,
  OcrTemplateZone,
} from 'src/app/data/ocr-template'

/**
 * Converts between API and editor representations of OCR templates.
 * EditorTemplate uses full zone objects for source_zones instead of just names so
 * that we dont have to track names across rename operations etc.
 */

export interface EditorTarget extends Omit<OcrTemplateTarget, 'source_zones'> {
  source_zones: OcrTemplateZone[]
}

export interface EditorTemplate extends Omit<OcrTemplate, 'targets'> {
  targets: EditorTarget[]
}

export function getZoneTargets(
  zone: OcrTemplateZone,
  targets: EditorTarget[]
): EditorTarget[] {
  return targets.filter((target) => target.source_zones.includes(zone))
}

export function getZoneTarget(
  zone: OcrTemplateZone,
  targets: EditorTarget[]
): EditorTarget | undefined {
  return targets.find((target) => target.source_zones.includes(zone))
}

export function toEditorTemplate(template: OcrTemplate): EditorTemplate {
  const zones = template.zones.map((zone) => ({ ...zone }))
  const zonesByName = new Map(zones.map((zone) => [zone.name, zone]))

  return {
    ...template,
    zones,
    targets: template.targets.map((target) => ({
      ...target,
      source_zones: target.source_zones.map((name) => {
        const zone = zonesByName.get(name)
        if (!zone) throw new Error(`Unknown OCR zone: ${name}`)
        return zone
      }),
    })),
  }
}

export function toApiTemplate(template: EditorTemplate): OcrTemplate {
  return {
    ...template,
    zones: template.zones.map((zone) => ({ ...zone })),
    targets: template.targets
      .filter((target) => target.source_zones.length || target.template_text)
      .map((target) => ({
        ...target,
        source_zones: target.source_zones.map((zone) => zone.name),
        combine_format:
          target.source_zones.length > 1 ? target.combine_format : '',
      })),
  }
}
