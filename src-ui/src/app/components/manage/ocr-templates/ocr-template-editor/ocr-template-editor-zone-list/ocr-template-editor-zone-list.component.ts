import { Component, EventEmitter, Input, Output } from '@angular/core'
import { BootstrapIconComponent } from 'src/app/components/common/bootstrap-icon/bootstrap-icon.component'
import { CustomField } from 'src/app/data/custom-field'
import {
  OCR_BUILTIN_TARGETS,
  OcrTemplateZone,
  OcrZoneTarget,
} from 'src/app/data/ocr-template'
import { EditorTarget, getZoneTarget } from '../editor-template'
import { getZoneColor } from '../zone-geometry'

@Component({
  selector: 'pngx-ocr-template-zone-list',
  imports: [BootstrapIconComponent],
  templateUrl: './ocr-template-editor-zone-list.component.html',
})
export class OcrTemplateEditorZoneListComponent {
  @Input() zones: OcrTemplateZone[] = []
  @Input() targets: EditorTarget[] = []
  @Input() customFields: CustomField[] = []

  @Output() public readonly zoneSelected = new EventEmitter<number>()
  @Output() public readonly zoneRemoved = new EventEmitter<number>()

  public readonly zoneColor = getZoneColor

  hasField(zone: OcrTemplateZone): boolean {
    return !!getZoneTarget(zone, this.targets)
  }

  isCombined(zone: OcrTemplateZone): boolean {
    return getZoneTarget(zone, this.targets)?.source_zones.length > 1
  }

  getZoneTargetName(zone: OcrTemplateZone): string {
    const assignment = getZoneTarget(zone, this.targets)
    if (assignment?.target === OcrZoneTarget.CustomField) {
      return (
        this.customFields.find((field) => field.id === assignment.custom_field)
          ?.name ?? ''
      )
    }
    return (
      OCR_BUILTIN_TARGETS.find((target) => target.id === assignment?.target)
        ?.name ?? ''
    )
  }
}
