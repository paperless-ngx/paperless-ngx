import { ComponentFixture, TestBed } from '@angular/core/testing'
import { of, throwError } from 'rxjs'
import { OcrTemplateZone, OcrZoneTarget } from 'src/app/data/ocr-template'
import { OcrTemplateService } from 'src/app/services/rest/ocr-template.service'
import { EditorTarget } from '../editor-template'
import { OcrTemplateEditorFieldPreviewComponent } from './ocr-template-editor-field-preview.component'

const RESULT = { rendered: null, value: null, reason: null, error: null }

function field(overrides: Partial<EditorTarget>): EditorTarget {
  return {
    target: OcrZoneTarget.Title,
    custom_field: null,
    source_zones: [],
    combine_format: '',
    template_text: '',
    advanced: false,
    order: 0,
    ...overrides,
  }
}

describe('OcrTemplateEditorFieldPreviewComponent', () => {
  let fixture: ComponentFixture<OcrTemplateEditorFieldPreviewComponent>
  const testTarget = jest.fn()
  const readZone = jest.fn()

  beforeEach(() => {
    jest.useFakeTimers()
    testTarget.mockReset().mockReturnValue(of({ ...RESULT, value: 'Bill 5' }))
    readZone.mockReset().mockReturnValue(of({ raw_text: '5', value: '5' }))
    TestBed.configureTestingModule({
      providers: [{ provide: OcrTemplateService, useValue: { testTarget } }],
    })
    fixture = TestBed.createComponent(OcrTemplateEditorFieldPreviewComponent)
    fixture.componentRef.setInput('zones', [
      { name: 'Date' },
      { name: 'Total' },
    ] as OcrTemplateZone[])
    fixture.componentRef.setInput('readZone', readZone)
    fixture.componentRef.setInput('documentId', 1)
  })

  afterEach(() => jest.useRealTimers())

  function show(target: Partial<EditorTarget>): string {
    fixture.componentRef.setInput('target', field(target))
    fixture.detectChanges()
    jest.advanceTimersByTime(500)
    fixture.detectChanges()
    return fixture.nativeElement.textContent
  }

  it('reads only the used zones and shows the value', () => {
    expect(show({ combine_format: 'Bill {Total}' })).toContain('Bill 5')
    expect(readZone).toHaveBeenCalledTimes(1)
    expect(testTarget).toHaveBeenCalledWith(
      expect.objectContaining({
        source_zones: ['Total'],
        combine_format: 'Bill {Total}',
      }),
      [expect.objectContaining({ name: 'Total', value: '5', failed: false })]
    )
    show({ advanced: true, template_text: '{{ zones["Date"] }}' })
    expect(testTarget.mock.lastCall[1]).toEqual([
      expect.objectContaining({ name: 'Date' }),
    ])
    show({ combine_format: 'Monthly' })
    expect(testTarget.mock.lastCall[1]).toEqual([])
  })

  it('updates when the sample document changes', () => {
    show({ combine_format: '{Total}' })
    fixture.componentRef.setInput('documentId', 2)
    fixture.detectChanges()
    jest.advanceTimersByTime(500)
    expect(readZone).toHaveBeenCalledTimes(2)
  })

  it('waits until typing stops', () => {
    fixture.componentRef.setInput('target', field({ combine_format: 'B' }))
    fixture.detectChanges()
    jest.advanceTimersByTime(300)
    show({ combine_format: 'Bill' })
    expect(testTarget).toHaveBeenCalledTimes(1)
  })

  it.each([
    [{ raw_text: 'x', value: null }, true],
    [{ raw_text: 'x', value: 'x', regex_match: false }, true],
    [{ raw_text: '', value: null }, false],
  ])('passes on whether reading failed for %j', (result, failed) => {
    readZone.mockReturnValue(of(result))
    show({ combine_format: '{Total}' })
    expect(testTarget.mock.lastCall[1][0].failed).toBe(failed)
  })

  it.each([
    [{ error: 'No filter named x' }, 'No filter named x'],
    [{ reason: 'invalid_value', rendered: 'abc' }, '"abc" can\'t be used'],
    [{ reason: 'incomplete' }, 'could not be read'],
    [{ reason: 'no_value' }, 'nothing would be written'],
  ])('explains %j', (result, message) => {
    testTarget.mockReturnValue(of({ ...RESULT, ...result }))
    expect(show({ combine_format: '{Total}' })).toContain(message)
  })

  it('shows errors and recovers after an edit', () => {
    testTarget.mockReturnValueOnce(
      throwError(() => ({
        error: { target: { template_text: ['Invalid template: oops'] } },
      }))
    )
    expect(show({ advanced: true, template_text: '{{' })).toContain('oops')
    testTarget.mockReturnValueOnce(throwError(() => ({ status: 500 })))
    expect(show({ combine_format: 'Bill' })).toContain('Preview failed')
    readZone.mockReturnValueOnce(of({ error: 'File not found' }))
    expect(show({ combine_format: '{Total}' })).toContain('File not found')
    expect(show({ combine_format: 'Bill 5' })).toContain('Bill 5')
  })
})
