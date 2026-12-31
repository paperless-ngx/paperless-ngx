import {
  OcrTemplateTarget,
  OcrTemplateZone,
  OcrZoneTarget,
} from 'src/app/data/ocr-template'
import { isZoneUsed, toAdvancedText, toBasicText } from './editor-template'

describe('OCR editor field text', () => {
  it.each([
    ['No. {Number}', false, true],
    ['{ Number }', false, true],
    ['Number: {Account Number}', false, false],
    ['{{ zones["Number"] }}', true, true],
    ["{{ zones['Number']|upper }}", true, true],
    ['{{ zones[ "Number" ] }}', true, true],
    ['{% if zones["Number"] %}Paid{% endif %}', true, true],
    ['{{ zones["Account Number"] }}', true, false],
    ['{{ zones["Vendor"]|default("Number") }}', true, false],
    ['{{ zones["The \\"Number\\""] }}', true, false],
    ['Statement {Number}', true, false],
  ])(
    'checks if %j (advanced: %s) uses the Number zone',
    (template_text, advanced, used) => {
      const target: OcrTemplateTarget = {
        target: OcrZoneTarget.Title,
        custom_field: null,
        template_text,
        advanced,
        order: 0,
      }
      const zone = { name: 'Number' } as OcrTemplateZone
      expect(isZoneUsed(zone, [target])).toBe(used)
      expect(isZoneUsed({ ...zone, name: ' ' }, [target])).toBe(false)
    }
  )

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
})
