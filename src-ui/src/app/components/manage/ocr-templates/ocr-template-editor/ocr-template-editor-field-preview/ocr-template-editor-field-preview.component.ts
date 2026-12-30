import { Component, computed, inject, input } from '@angular/core'
import { toObservable, toSignal } from '@angular/core/rxjs-interop'
import {
  catchError,
  debounceTime,
  forkJoin,
  map,
  Observable,
  of,
  switchMap,
} from 'rxjs'
import {
  OcrTargetTestResult,
  OcrTemplateZone,
  OcrZoneTestResult,
} from 'src/app/data/ocr-template'
import { OcrTemplateService } from 'src/app/services/rest/ocr-template.service'
import {
  EditorTarget,
  getTemplateZoneNames,
  toApiTarget,
} from '../editor-template'

interface FieldPreview {
  value?: string
  message?: string
}

/** Shows what a field would write for the sample document. */
@Component({
  selector: 'pngx-ocr-template-field-preview',
  templateUrl: './ocr-template-editor-field-preview.component.html',
})
export class OcrTemplateEditorFieldPreviewComponent {
  private readonly templateService = inject(OcrTemplateService)

  readonly target = input.required<EditorTarget>()
  readonly zones = input.required<OcrTemplateZone[]>()
  readonly documentId = input.required<number>()
  /** Reads a zone with OCR, or returns what was read before. */
  readonly readZone =
    input.required<(zone: OcrTemplateZone) => Observable<OcrZoneTestResult>>()

  readonly preview = toSignal(
    toObservable(
      computed(() => ({ target: this.target(), id: this.documentId() }))
    ).pipe(
      debounceTime(500),
      switchMap(({ target }) => this.load(target))
    )
  )

  private load(target: EditorTarget): Observable<FieldPreview> {
    const apiTarget = toApiTarget(target)
    const names = target.advanced
      ? getTemplateZoneNames(target.template_text)
      : apiTarget.source_zones
    const zones = this.zones().filter((z) => names.includes(z.name.trim()))
    const reads = zones.map((zone) => this.readZone()(zone))

    return (reads.length ? forkJoin(reads) : of([])).pipe(
      switchMap((results) => {
        const error = results.find((result) => result.error)?.error
        if (error) return of({ message: error })
        return this.templateService
          .testTarget(
            apiTarget,
            zones.map((zone, order) => {
              const { raw_text, value, regex_match } = results[order]
              return {
                name: zone.name.trim(),
                value_type: zone.value_type,
                ocr_language: zone.ocr_language,
                date_format: zone.date_format,
                order,
                value: value ?? null,
                failed: regex_match === false || (!!raw_text && !value),
              }
            })
          )
          .pipe(map((result) => this.toPreview(result)))
      }),
      catchError((err) => {
        // e.g. { target: { template_text: ['Invalid template: ...'] } }
        const [message] = Object.values(err.error?.target ?? {}).flat()
        return of({
          message: `${message ?? err.error?.error ?? $localize`Preview failed.`}`,
        })
      })
    )
  }

  private toPreview(result: OcrTargetTestResult): FieldPreview {
    if (result.error) return { message: result.error }
    switch (result.reason) {
      case null:
        return { value: result.value }
      case 'invalid_value':
        return {
          message: $localize`"${result.rendered}" can't be used for this field.`,
        }
      case 'incomplete':
        return { message: $localize`A zone could not be read correctly.` }
      default:
        return { message: $localize`Empty, nothing would be written.` }
    }
  }
}
