import {
  OcrTemplate,
  OcrZoneTarget,
  OcrZoneTransform,
} from 'src/app/data/ocr-template'
import { toApiTemplate, toEditorTemplate } from './editor-template'

function template(): OcrTemplate {
  return {
    id: 1,
    name: 'Invoices',
    sample_document: null,
    source_width: 800,
    source_height: 1000,
    enabled: true,
    zones: ['Vendor', 'Number'].map((name, order) => ({
      name,
      x: 10,
      y: 100 * order,
      width: 200,
      height: 50,
      ocr_language: 'eng',
      transform: OcrZoneTransform.Strip,
      validation_regex: '',
      order,
    })),
    targets: [
      {
        target: OcrZoneTarget.Title,
        custom_field: null,
        source_zones: ['Number', 'Vendor'],
        combine_format: '{Number} - {Vendor}',
        template_text: '',
        order: 0,
      },
      {
        target: OcrZoneTarget.CustomField,
        custom_field: 7,
        source_zones: ['Number'],
        combine_format: '',
        template_text: '',
        order: 1,
      },
    ],
  }
}

describe('OCR editor template conversions', () => {
  it('shares the editor zone across targets without changing the original', () => {
    const original = template()
    const editor = toEditorTemplate(original)
    const number = editor.zones[1]
    expect(editor.targets[0].source_zones[0]).toBe(number)
    expect(editor.targets[1].source_zones[0]).toBe(number)

    number.name = 'Vendor'
    editor.zones[0].name = 'Supplier'
    number.name = 'Invoice ID'
    const saved = toApiTemplate(editor)
    expect(saved.targets[0].source_zones).toEqual(['Invoice ID', 'Supplier'])
    expect(saved.targets[1].source_zones).toEqual(['Invoice ID'])
    expect(original).toEqual(template())
  })

  it('round-trips source order, combined values and template text', () => {
    const original = template()
    original.targets[1].source_zones = []
    original.targets[1].template_text = 'Invoice {{ zones["Number"] }}'
    expect(toApiTemplate(toEditorTemplate(original))).toEqual(original)
  })

  it('rejects missing sources instead of dropping them', () => {
    const original = template()
    original.targets[0].source_zones.push('Missing')
    expect(() => toEditorTemplate(original)).toThrow(
      'Unknown OCR zone: Missing'
    )
  })
})
