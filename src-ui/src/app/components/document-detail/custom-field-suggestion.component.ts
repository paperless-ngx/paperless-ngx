import { CurrencyPipe } from '@angular/common'
import { Component, input, output } from '@angular/core'
import { NgbTooltip } from '@ng-bootstrap/ng-bootstrap'
import { CustomField, CustomFieldDataType } from 'src/app/data/custom-field'
import { CustomFieldSuggestion } from 'src/app/data/document-suggestions'
import { CustomDatePipe } from 'src/app/pipes/custom-date.pipe'
import { BootstrapIconComponent } from '../common/bootstrap-icon/bootstrap-icon.component'

@Component({
  selector: 'pngx-custom-field-suggestion',
  imports: [BootstrapIconComponent, CurrencyPipe, CustomDatePipe, NgbTooltip],
  templateUrl: './custom-field-suggestion.component.html',
})
export class CustomFieldSuggestionComponent {
  readonly field = input.required<CustomField>()
  readonly add = input(false)
  readonly suggestion = input.required<CustomFieldSuggestion>()
  readonly accepted = output<void>()
  readonly CustomFieldDataType = CustomFieldDataType
}
