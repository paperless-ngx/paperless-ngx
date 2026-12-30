import {
  OcrTemplate,
  OcrZoneTarget,
  OcrZoneTransform,
} from 'src/app/data/ocr-template'
import {
  isZoneUsed,
  toAdvancedText,
  toApiTemplate,
  toBasicText,
  toEditorTemplate,
} from './editor-template'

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
  it('shows every field as text without changing the original', () => {
    const original = template()
    const editor = toEditorTemplate(original)
    expect(editor.targets.map((target) => target.combine_format)).toEqual([
      '{Number} - {Vendor}',
      '{Number}',
    ])
    editor.zones[0].name = 'Supplier'
    editor.targets[1].source_zones.push('Supplier')
    expect(original).toEqual(template())
  })

  it.each([
    ['No. {Number}', ['Number'], 'No. {Number}', ''],
    ['{Number}', ['Number'], '', ''],
    ['{Vendor} {Number}', ['Vendor', 'Number'], '', ''],
    ['{ Number }/{Number}', ['Number'], '{ Number }/{Number}', ''],
    ['Monthly Statement', [], '', 'Monthly Statement'],
  ])(
    'saves and reloads the text %j',
    (text, source_zones, combine_format, template_text) => {
      const editor = toEditorTemplate(template())
      editor.targets[1].combine_format = text
      const saved = toApiTemplate(editor)
      expect(saved.targets[1]).toMatchObject({
        source_zones,
        combine_format,
        template_text,
      })
      expect(toEditorTemplate(saved).targets[1].combine_format).toBe(text)
    }
  )

  it('drops blank fields and finds zones used in text or templates', () => {
    const editor = toEditorTemplate(template())
    const [vendor, number] = editor.zones
    editor.targets[0].combine_format = ' '
    expect(toApiTemplate(editor).targets).toHaveLength(1)
    expect(isZoneUsed(number, editor.targets)).toBe(true)
    expect(isZoneUsed(vendor, editor.targets)).toBe(false)
    editor.targets[0].template_text = '{{ zones["Vendor"] }}'
    expect(isZoneUsed(vendor, editor.targets)).toBe(true)
  })

  it.each([
    ['{{ zones["Account Number"] }}', false],
    ['Number: {{ zones["Vendor"] }}', false],
    ['{{ zones["Vendor"]|default("Number") }}', false],
    ['{{ combine("", ["Account Number", "Vendor"]) }}', false],
    ["{{ zones['Number'] }}", true],
    ['{{ zones[ "Number" ] }}', true],
    ['{{ combine("", ["Vendor", "Number"]) }}', true],
    ['{{ zones["The \\"Number\\""] }}', false],
  ])('checks references to the Number zone in %s', (template_text, used) => {
    const { zones, targets } = template()
    const target = {
      ...targets[0],
      source_zones: [],
      combine_format: '',
      template_text,
    }
    expect(isZoneUsed(zones[1], [target])).toBe(used)
  })

  it('preserves literal braces in API text without turning them into zone references', () => {
    const original = template()
    original.targets[1].source_zones = []
    original.targets[1].template_text = 'Statement {Vendor}'
    const editor = toEditorTemplate(original)
    expect(editor.targets[1].combine_format).toBe('')
    expect(toApiTemplate(editor)).toEqual(original)
  })

  it.each([
    ['No. {Number}', 'No. {{ zones["Number"] }}'],
    ['{A} - {B}', '{{ zones["A"] }} - {{ zones["B"] }}'],
    ['Monthly Statement', 'Monthly Statement'],
  ])('converts %j to advanced text and back', (basic, advanced) => {
    expect(toAdvancedText(basic)).toBe(advanced)
    expect(toBasicText(advanced)).toBe(basic)
  })

  it.each([
    '{{ zones["Number"]|upper }}',
    'Statement {Vendor}',
    '{% if zones["Number"] %}No. {{ zones["Number"] }}{% endif %}',
  ])('does not simplify %s', (text) => {
    expect(toBasicText(text)).toBeNull()
  })

  it('round-trips source order, combined values and template text', () => {
    const original = template()
    original.targets[1].source_zones = []
    original.targets[1].template_text = 'Invoice {{ zones["Number"] }}'
    expect(toApiTemplate(toEditorTemplate(original))).toEqual(original)
  })
})
