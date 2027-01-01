import { CurrencyPipe, DatePipe } from '@angular/common'
import { Component, computed, inject, input, output } from '@angular/core'
import { NgbTooltip } from '@ng-bootstrap/ng-bootstrap'
import { CustomField, CustomFieldDataType } from 'src/app/data/custom-field'
import { CustomFieldSuggestion } from 'src/app/data/document-suggestions'
import { CustomDatePipe } from 'src/app/pipes/custom-date.pipe'

@Component({
  selector: 'pngx-custom-field-suggestion',
  imports: [NgbTooltip],
  providers: [CurrencyPipe, CustomDatePipe, DatePipe],
  templateUrl: './custom-field-suggestion.component.html',
})
export class CustomFieldSuggestionComponent {
  readonly field = input.required<CustomField>()
  readonly add = input(false)
  readonly suggestion = input.required<CustomFieldSuggestion>()
  readonly accepted = output<void>()

  private readonly currencyPipe = inject(CurrencyPipe)
  private readonly datePipe = inject(CustomDatePipe)

  protected readonly formattedValue = computed(() => {
    const value = this.suggestion().value.toString()
    switch (this.field().data_type) {
      case CustomFieldDataType.Monetary:
        return this.currencyPipe.transform(
          value.slice(3),
          value.slice(0, 3),
          'symbol',
          '1.2-2'
        )
      case CustomFieldDataType.Date:
        return this.datePipe.transform(value)
      default:
        return value
    }
  })
}
