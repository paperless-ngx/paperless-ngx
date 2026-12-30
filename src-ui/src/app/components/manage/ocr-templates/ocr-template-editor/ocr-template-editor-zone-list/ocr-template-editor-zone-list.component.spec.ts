import { ComponentFixture, TestBed } from '@angular/core/testing'
import { BootstrapIconComponent } from 'src/app/components/common/bootstrap-icon/bootstrap-icon.component'
import {
  OcrTemplateZone,
  OcrZoneTarget,
  OcrZoneTransform,
} from 'src/app/data/ocr-template'
import { OcrTemplateEditorZoneListComponent } from './ocr-template-editor-zone-list.component'

function zone(overrides: Partial<OcrTemplateZone> = {}): OcrTemplateZone {
  return {
    name: 'Zone 1',
    x: 10,
    y: 20,
    width: 30,
    height: 40,
    page: 1,
    ocr_language: 'eng',
    transform: OcrZoneTransform.Strip,
    validation_regex: '',
    order: 0,
    ...overrides,
  }
}

describe('OcrTemplateEditorZoneListComponent', () => {
  let fixture: ComponentFixture<OcrTemplateEditorZoneListComponent>
  let component: OcrTemplateEditorZoneListComponent

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [OcrTemplateEditorZoneListComponent, BootstrapIconComponent],
    }).compileComponents()

    fixture = TestBed.createComponent(OcrTemplateEditorZoneListComponent)
    component = fixture.componentInstance
    component.targets = [
      {
        target: OcrZoneTarget.CustomField,
        custom_field: 7,
        source_zones: [],
        combine_format: '',
        template_text: '',
        order: 0,
      },
    ]
  })

  it('shows empty state when no zones are defined', () => {
    fixture.detectChanges()

    expect(fixture.nativeElement.textContent).toContain('No zones yet')
  })

  it('renders zone names and pages, and marks unused zones', () => {
    component.zones = [zone(), zone({ name: 'Zone 2', page: -1 })]
    component.targets[0].combine_format = 'No. {Zone 1}'
    fixture.detectChanges()

    const text = fixture.nativeElement.textContent
    expect(text).toContain('Zone 1')
    expect(text).toContain('Page 1')
    expect(text).toContain('Last page')
    expect(text.match(/Not used/g)).toHaveLength(1)
  })

  it('emits select and remove events', () => {
    component.zones = [zone()]
    const selectSpy = jest.spyOn(component.zoneSelected, 'emit')
    const removeSpy = jest.spyOn(component.zoneRemoved, 'emit')
    fixture.detectChanges()

    fixture.nativeElement.querySelector('.stretched-link').click()
    fixture.nativeElement.querySelector('[title="Delete zone"]').click()

    expect(selectSpy).toHaveBeenCalledWith(0)
    expect(removeSpy).toHaveBeenCalledWith(0)
  })
})
