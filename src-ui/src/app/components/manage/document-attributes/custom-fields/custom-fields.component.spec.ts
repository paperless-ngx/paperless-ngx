import { ComponentFixture, TestBed } from '@angular/core/testing'

import { provideHttpClient, withInterceptorsFromDi } from '@angular/common/http'
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing'
import { FormsModule, ReactiveFormsModule } from '@angular/forms'
import { By } from '@angular/platform-browser'
import { RouterTestingModule } from '@angular/router/testing'
import {
  NgbModal,
  NgbModalModule,
  NgbModalRef,
  NgbPopoverModule,
} from '@ng-bootstrap/ng-bootstrap'
import { of, throwError } from 'rxjs'
import { CustomField, CustomFieldDataType } from 'src/app/data/custom-field'
import {
  CustomFieldQueryLogicalOperator,
  CustomFieldQueryOperator,
} from 'src/app/data/custom-field-query'
import { FILTER_CUSTOM_FIELDS_QUERY } from 'src/app/data/filter-rule-type'
import { SETTINGS_KEYS } from 'src/app/data/ui-settings'
import { IfPermissionsDirective } from 'src/app/directives/if-permissions.directive'
import { DocumentListViewService } from 'src/app/services/document-list-view.service'
import {
  PermissionsService,
  PermissionType,
} from 'src/app/services/permissions.service'
import { CustomFieldsService } from 'src/app/services/rest/custom-fields.service'
import { SettingsService } from 'src/app/services/settings.service'
import { ToastService } from 'src/app/services/toast.service'
import { ConfirmDialogComponent } from '../../../common/confirm-dialog/confirm-dialog.component'
import { CustomFieldEditDialogComponent } from '../../../common/edit-dialog/custom-field-edit-dialog/custom-field-edit-dialog.component'
import { PageHeaderComponent } from '../../../common/page-header/page-header.component'
import { CustomFieldsComponent } from './custom-fields.component'

const fields: CustomField[] = [
  {
    id: 0,
    name: 'Field 1',
    data_type: CustomFieldDataType.String,
  },
  {
    id: 1,
    name: 'Field 2',
    data_type: CustomFieldDataType.Integer,
  },
]

describe('CustomFieldsComponent', () => {
  let component: CustomFieldsComponent
  let fixture: ComponentFixture<CustomFieldsComponent>
  let customFieldsService: CustomFieldsService
  let modalService: NgbModal
  let toastService: ToastService
  let listViewService: DocumentListViewService
  let settingsService: SettingsService

  function listRequest(ordering: string | null) {
    const request = TestBed.inject(HttpTestingController).expectOne(
      (req) => req.method === 'GET' && req.url.endsWith('/custom_fields/')
    )
    expect(request.request.params.get('ordering')).toBe(ordering)
    return request
  }

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [
        FormsModule,
        ReactiveFormsModule,
        NgbModalModule,
        NgbPopoverModule,
        RouterTestingModule,
        CustomFieldsComponent,
        IfPermissionsDirective,
        PageHeaderComponent,
        ConfirmDialogComponent,
      ],
      providers: [
        {
          provide: PermissionsService,
          useValue: {
            currentUserCan: () => true,
            currentUserHasObjectPermissions: () => true,
            currentUserOwnsObject: () => true,
          },
        },
        provideHttpClient(withInterceptorsFromDi()),
        provideHttpClientTesting(),
      ],
    })

    customFieldsService = TestBed.inject(CustomFieldsService)
    jest.spyOn(customFieldsService, 'listAll').mockReturnValue(
      of({
        count: fields.length,
        all: fields.map((o) => o.id),
        results: fields,
      })
    )
    modalService = TestBed.inject(NgbModal)
    toastService = TestBed.inject(ToastService)
    listViewService = TestBed.inject(DocumentListViewService)
    settingsService = TestBed.inject(SettingsService)
    settingsService.currentUser.set({ id: 0, username: 'test' })

    fixture = TestBed.createComponent(CustomFieldsComponent)
    component = fixture.componentInstance
    fixture.detectChanges()
    listRequest(null).flush({ results: fields })
    fixture.detectChanges()
    jest.useFakeTimers()
    jest.advanceTimersByTime(100)
  })

  it('renders a striped table with full-width loading and empty states', () => {
    const table: HTMLTableElement = fixture.nativeElement.querySelector(
      'table.table-striped'
    )
    expect(table.tHead.rows[0].cells).toHaveLength(3)
    expect(table.tBodies[0].rows).toHaveLength(fields.length)

    component.fields.set([])
    component.loading.set(true)
    fixture.detectChanges()
    const rows = table.tBodies[0].rows
    expect(rows).toHaveLength(1)
    expect(rows[0].cells[0].colSpan).toBe(3)
    expect(rows[0].textContent).toContain('Loading...')

    component.loading.set(false)
    fixture.detectChanges()
    expect(rows).toHaveLength(1)
    expect(rows[0].cells[0].colSpan).toBe(3)
    expect(rows[0].textContent).toContain('No fields defined.')
  })

  it('shows descriptions independently of the AI opt-in indicator', () => {
    const description = 'Total including taxes and fees'
    component.fields.set([
      { ...fields[0], description, ai_suggestions: true },
      fields[1],
    ])
    settingsService.set(SETTINGS_KEYS.AI_ENABLED, false)
    fixture.detectChanges()
    const rows = fixture.debugElement.queryAll(By.css('tbody tr'))
    const detail = rows[0].query(By.css('.field-description'))
    expect(detail.nativeElement.textContent).toBe(description)
    expect(detail.classes['text-truncate']).toBe(true)
    expect(rows[1].query(By.css('.field-description'))).toBeNull()

    const stars = By.css('pngx-bs-icon[name="stars"]')
    expect(rows[0].query(stars)).toBeNull()
    settingsService.set(SETTINGS_KEYS.AI_ENABLED, true)
    fixture.detectChanges()
    expect(rows[0].query(stars)).toBeTruthy()
    expect(rows[1].query(stars)).toBeNull()
  })

  it('links each mobile actions menu to its own toggle', () => {
    const rows = Array.from<HTMLTableRowElement>(
      fixture.nativeElement.querySelectorAll('tbody tr')
    )
    const ids = rows.map((row) => {
      const toggle = row.querySelector('.dropdown-toggle')
      const menu = row.querySelector('.dropdown-menu')
      expect(menu.getAttribute('aria-labelledby')).toBe(toggle.id)
      return toggle.id
    })
    expect(new Set(ids).size).toBe(fields.length)
  })

  it('hides both document links without document view permission', () => {
    jest
      .spyOn(TestBed.inject(PermissionsService), 'currentUserCan')
      .mockImplementation((_, type) => type !== PermissionType.Document)
    component.fields.set([{ ...fields[0], document_count: 1 }])
    fixture.detectChanges()
    expect(fixture.nativeElement.querySelectorAll('tbody a')).toHaveLength(0)
  })

  it('requests API ordering by type and name and clears it on the third click', () => {
    const [name, type] =
      fixture.nativeElement.querySelectorAll('th.pngx-sortable')
    const names = () =>
      Array.from(
        fixture.nativeElement.querySelectorAll('tbody td:first-child button'),
        (button: HTMLButtonElement) => button.textContent.trim()
      )

    type.querySelector('button').click()
    listRequest('data_type').flush({ results: [...fields].reverse() })
    fixture.detectChanges()
    expect(names()).toEqual(['Field 2', 'Field 1'])
    expect(type.classList.contains('asc')).toBe(true)

    name.click()
    listRequest('name').flush({ results: fields })
    fixture.detectChanges()
    expect(names()).toEqual(['Field 1', 'Field 2'])
    name.click()
    listRequest('-name').flush({ results: [...fields].reverse() })
    fixture.detectChanges()
    expect(names()).toEqual(['Field 2', 'Field 1'])
    expect(name.classList.contains('des')).toBe(true)
    name.click()
    listRequest(null).flush({ results: fields })
    fixture.detectChanges()
    expect(names()).toEqual(['Field 1', 'Field 2'])
    expect(name.classList.contains('des')).toBe(false)
  })

  it('cancels stale requests and retains API ordering on reload', () => {
    component.reload({ column: 'name', reverse: false })
    const stale = listRequest('name')
    component.reload({ column: 'data_type', reverse: true })
    expect(stale.cancelled).toBe(true)
    listRequest('-data_type').flush({ results: fields })
    component.reload()
    listRequest('-data_type').flush({ results: fields })
    expect(component.fields()).toEqual(fields)
  })

  it('should support create, show notification on error / success', () => {
    let modal: NgbModalRef
    modalService.activeInstances.subscribe((m) => (modal = m[m.length - 1]))
    const toastErrorSpy = jest.spyOn(toastService, 'showError')
    const toastInfoSpy = jest.spyOn(toastService, 'showSuccess')
    const reloadSpy = jest.spyOn(component, 'reload')

    component.editField()

    expect(modal).not.toBeUndefined()
    const editDialog = modal.componentInstance as CustomFieldEditDialogComponent

    // fail first
    editDialog.failed.emit({ error: 'error creating item' })
    expect(toastErrorSpy).toHaveBeenCalled()
    expect(reloadSpy).not.toHaveBeenCalled()

    // succeed
    editDialog.succeeded.emit(fields[0])
    expect(toastInfoSpy).toHaveBeenCalled()
    expect(reloadSpy).toHaveBeenCalled()
    jest.advanceTimersByTime(100)
  })

  it('should support edit, show notification on error / success', () => {
    let modal: NgbModalRef
    modalService.activeInstances.subscribe((m) => (modal = m[m.length - 1]))
    const toastErrorSpy = jest.spyOn(toastService, 'showError')
    const toastInfoSpy = jest.spyOn(toastService, 'showSuccess')
    const reloadSpy = jest.spyOn(component, 'reload')

    const editButton = fixture.debugElement
      .queryAll(By.css('button'))
      .find((btn) =>
        btn.nativeElement.textContent.trim().includes(fields[0].name)
      )
    editButton.triggerEventHandler('click')

    expect(modal).not.toBeUndefined()
    const editDialog = modal.componentInstance as CustomFieldEditDialogComponent
    expect(editDialog.object).toEqual(fields[0])

    // fail first
    editDialog.failed.emit({ error: 'error editing item' })
    expect(toastErrorSpy).toHaveBeenCalled()
    expect(reloadSpy).not.toHaveBeenCalled()

    // succeed
    editDialog.succeeded.emit(fields[0])
    expect(toastInfoSpy).toHaveBeenCalled()
    expect(reloadSpy).toHaveBeenCalled()
  })

  it('should support delete, show notification on error / success', () => {
    let modal: NgbModalRef
    modalService.activeInstances.subscribe((m) => (modal = m[m.length - 1]))
    const toastErrorSpy = jest.spyOn(toastService, 'showError')
    const deleteSpy = jest.spyOn(customFieldsService, 'delete')
    const reloadSpy = jest.spyOn(component, 'reload')

    const deleteButton = fixture.debugElement
      .queryAll(By.css('button'))
      .find((btn) => btn.nativeElement.textContent.trim().includes('Delete'))
    deleteButton.triggerEventHandler('click')

    expect(modal).not.toBeUndefined()
    const editDialog = modal.componentInstance as ConfirmDialogComponent

    // fail first
    deleteSpy.mockReturnValueOnce(throwError(() => new Error('error deleting')))
    editDialog.confirmClicked.emit()
    expect(toastErrorSpy).toHaveBeenCalled()
    expect(reloadSpy).not.toHaveBeenCalled()

    // succeed
    deleteSpy.mockReturnValueOnce(of(true))
    editDialog.confirmClicked.emit()
    expect(reloadSpy).toHaveBeenCalled()
  })

  it('should provide document filter url', () => {
    const urlSpy = jest.spyOn(listViewService, 'getQuickFilterUrl')
    component.getDocumentFilterUrl(fields[0])
    expect(urlSpy).toHaveBeenCalledWith([
      {
        rule_type: FILTER_CUSTOM_FIELDS_QUERY,
        value: JSON.stringify([
          CustomFieldQueryLogicalOperator.Or,
          [[fields[0].id, CustomFieldQueryOperator.Exists, true]],
        ]),
      },
    ])
  })
})
