import { Component, EventEmitter, Input, Output } from '@angular/core'
import { BootstrapIconComponent } from 'src/app/components/common/bootstrap-icon/bootstrap-icon.component'
import { OcrTemplateTarget, OcrTemplateZone } from 'src/app/data/ocr-template'
import { isZoneUsed } from '../editor-template'
import { getZoneColor } from '../zone-geometry'

@Component({
  selector: 'pngx-ocr-template-zone-list',
  imports: [BootstrapIconComponent],
  templateUrl: './ocr-template-editor-zone-list.component.html',
})
export class OcrTemplateEditorZoneListComponent {
  @Input() zones: OcrTemplateZone[] = []
  @Input() targets: OcrTemplateTarget[] = []

  @Output() public readonly zoneSelected = new EventEmitter<number>()
  @Output() public readonly zoneRemoved = new EventEmitter<number>()

  public readonly zoneColor = getZoneColor
  protected readonly isZoneUsed = isZoneUsed
}
