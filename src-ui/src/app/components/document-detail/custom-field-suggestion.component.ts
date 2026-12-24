import { CurrencyPipe } from '@angular/common'
import { Component, input, output } from '@angular/core'
import { RouterLink } from '@angular/router'
import { NgbTooltip } from '@ng-bootstrap/ng-bootstrap'
import { CustomField, CustomFieldDataType } from 'src/app/data/custom-field'
import { CustomFieldSuggestion } from 'src/app/data/document-suggestions'
import { CustomDatePipe } from 'src/app/pipes/custom-date.pipe'

@Component({
  selector: 'pngx-custom-field-suggestion',
  imports: [CurrencyPipe, CustomDatePipe, NgbTooltip, RouterLink],
  templateUrl: './custom-field-suggestion.component.html',
})
export class CustomFieldSuggestionComponent {
  readonly field = input.required<CustomField>()
  readonly add = input(false)
  readonly suggestion = input.required<CustomFieldSuggestion>()
  readonly accepted = output<void>()
  readonly CustomFieldDataType = CustomFieldDataType
}
