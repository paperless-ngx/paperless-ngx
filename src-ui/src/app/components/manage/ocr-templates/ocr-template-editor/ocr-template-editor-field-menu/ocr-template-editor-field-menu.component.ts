import { Component, EventEmitter, Input, Output } from '@angular/core'
import { NgbDropdownModule } from '@ng-bootstrap/ng-bootstrap'
import { BootstrapIconComponent } from 'src/app/components/common/bootstrap-icon/bootstrap-icon.component'
import { OcrZoneTarget } from 'src/app/data/ocr-template'

export type FieldId = OcrZoneTarget | number

export interface FieldItem {
  id: FieldId
  name: string
}

export interface AvailableFields {
  builtin: FieldItem[]
  custom: FieldItem[]
}

@Component({
  selector: 'pngx-ocr-template-field-menu',
  imports: [BootstrapIconComponent, NgbDropdownModule],
  templateUrl: './ocr-template-editor-field-menu.component.html',
})
export class OcrTemplateEditorFieldMenuComponent {
  @Input() fields: AvailableFields = { builtin: [], custom: [] }

  @Output() public readonly fieldSelected = new EventEmitter<FieldId>()
  @Output() public readonly createField = new EventEmitter<void>()
}
