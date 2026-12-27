import { ComponentFixture, TestBed } from '@angular/core/testing'

import { provideHttpClient, withInterceptorsFromDi } from '@angular/common/http'
import { provideHttpClientTesting } from '@angular/common/http/testing'
import { ElementRef, QueryList } from '@angular/core'
import { FormsModule, ReactiveFormsModule } from '@angular/forms'
import { NgbActiveModal, NgbModule } from '@ng-bootstrap/ng-bootstrap'
import { NgSelectModule } from '@ng-select/ng-select'
import { CustomFieldDataType } from 'src/app/data/custom-field'
import { SETTINGS_KEYS } from 'src/app/data/ui-settings'
import { IfOwnerDirective } from 'src/app/directives/if-owner.directive'
import { IfPermissionsDirective } from 'src/app/directives/if-permissions.directive'
import { SettingsService } from 'src/app/services/settings.service'
import { SelectComponent } from '../../input/select/select.component'
import { TextComponent } from '../../input/text/text.component'
import { EditDialogMode } from '../edit-dialog.component'
import { CustomFieldEditDialogComponent } from './custom-field-edit-dialog.component'

describe('CustomFieldEditDialogComponent', () => {
  let component: CustomFieldEditDialogComponent
  let settingsService: SettingsService
  let fixture: ComponentFixture<CustomFieldEditDialogComponent>

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [
        FormsModule,
        ReactiveFormsModule,
        NgSelectModule,
        NgbModule,
        CustomFieldEditDialogComponent,
        IfPermissionsDirective,
        IfOwnerDirective,
        SelectComponent,
        TextComponent,
      ],
      providers: [
        NgbActiveModal,
        provideHttpClient(withInterceptorsFromDi()),
        provideHttpClientTesting(),
      ],
    }).compileComponents()

    fixture = TestBed.createComponent(CustomFieldEditDialogComponent)
    settingsService = TestBed.inject(SettingsService)
    settingsService.currentUser.set({ id: 99, username: 'user99' })
    component = fixture.componentInstance

    fixture.detectChanges()
  })

  it('should support create and edit modes', () => {
    component.dialogMode.set(EditDialogMode.CREATE)
    const createTitleSpy = jest.spyOn(component, 'getCreateTitle')
    const editTitleSpy = jest.spyOn(component, 'getEditTitle')
    fixture.detectChanges()
    expect(createTitleSpy).toHaveBeenCalled()
    expect(editTitleSpy).not.toHaveBeenCalled()
    component.dialogMode.set(EditDialogMode.EDIT)
    fixture.detectChanges()
    expect(editTitleSpy).toHaveBeenCalled()
  })

  it('only offers AI opt-in for supported types when AI is enabled', () => {
    const toggle = () =>
      fixture.nativeElement.querySelector('[formControlName="ai_suggestions"]')
    const type = component.objectForm.get('data_type')
    type.setValue(CustomFieldDataType.String)
    settingsService.set(SETTINGS_KEYS.AI_ENABLED, false)
    fixture.detectChanges()
    expect(toggle()).toBeNull()

    settingsService.set(SETTINGS_KEYS.AI_ENABLED, true)
    fixture.detectChanges()
    expect(toggle()).toBeTruthy()
    const suggestions = component.objectForm.get('ai_suggestions')
    const hint = 'Recommended when AI suggestions are enabled.'
    expect(suggestions.value).toBe(false)
    expect(fixture.nativeElement.textContent).not.toContain(hint)

    suggestions.setValue(true)
    fixture.detectChanges()
    expect(fixture.nativeElement.textContent).toContain(hint)

    type.setValue(CustomFieldDataType.Boolean)
    fixture.detectChanges()
    expect(toggle()).toBeNull()
    expect(fixture.nativeElement.textContent).not.toContain(hint)
  })

  it('should disable data type select on edit', () => {
    component.dialogMode.set(EditDialogMode.EDIT)
    fixture.detectChanges()
    component.ngOnInit()
    expect(component.objectForm.get('data_type').disabled).toBeTruthy()
  })

  it('should initialize select options on edit', () => {
    component.dialogMode.set(EditDialogMode.EDIT)
    component.object = {
      id: 1,
      name: 'Field 1',
      data_type: CustomFieldDataType.Select,
      extra_data: {
        select_options: [
          { label: 'Option 1', id: '123-xyz' },
          { label: 'Option 2', id: '456-abc' },
          { label: 'Option 3', id: '789-123' },
        ],
      },
    }
    fixture.detectChanges()
    component.ngOnInit()
    expect(
      component.objectForm.get('extra_data').get('select_options').value.length
    ).toBe(3)
  })

  it('should support add / remove select options', () => {
    component.dialogMode.set(EditDialogMode.CREATE)
    fixture.detectChanges()
    component.ngOnInit()
    expect(
      component.objectForm.get('extra_data').get('select_options').value.length
    ).toBe(0)
    component.addSelectOption()
    expect(
      component.objectForm.get('extra_data').get('select_options').value.length
    ).toBe(1)
    component.addSelectOption()
    expect(
      component.objectForm.get('extra_data').get('select_options').value.length
    ).toBe(2)
    component.removeSelectOption(0)
    expect(
      component.objectForm.get('extra_data').get('select_options').value.length
    ).toBe(1)
  })

  it('should focus on last select option input', () => {
    const selectOptionInputs = component[
      'selectOptionInputs'
    ] as QueryList<ElementRef>
    component.dialogMode.set(EditDialogMode.CREATE)
    component.objectForm.get('data_type').setValue(CustomFieldDataType.Select)
    component.ngOnInit()
    component.ngAfterViewInit()
    component.addSelectOption()
    fixture.detectChanges()
    expect(document.activeElement).toBe(selectOptionInputs.last.nativeElement)
  })

  it('should send all select options including those changed in form on save', () => {
    component.dialogMode.set(EditDialogMode.EDIT)
    component.object = {
      id: 1,
      name: 'Field 1',
      data_type: CustomFieldDataType.Select,
      extra_data: {
        select_options: Array.from({ length: 50 }, (_, i) => ({
          label: `Option ${i + 1}`,
          id: `${i + 1}-xyz`,
        })),
      },
    }
    fixture.detectChanges()
    component.ngOnInit()
    component.selectOptionsPage = 2
    fixture.detectChanges()
    component.objectForm
      .get('extra_data')
      .get('select_options')
      .get('0')
      .get('label')
      .setValue('Updated Option 9')
    const formValues = (component as any).getFormValues()
    // first item unchanged
    expect(formValues.extra_data.select_options[0]).toEqual({
      label: 'Option 1',
      id: '1-xyz',
    })
    // page 2 first item updated
    expect(
      formValues.extra_data.select_options[component.SELECT_OPTION_PAGE_SIZE]
    ).toEqual({
      label: 'Updated Option 9',
      id: '9-xyz',
    })
  })
})
