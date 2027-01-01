import { DatePipe } from '@angular/common'
import {
  HttpHeaders,
  HttpResponse,
  provideHttpClient,
  withInterceptorsFromDi,
} from '@angular/common/http'
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing'
import { ComponentFixture, TestBed } from '@angular/core/testing'
import { By } from '@angular/platform-browser'
import {
  ActivatedRoute,
  Router,
  RouterModule,
  convertToParamMap,
} from '@angular/router'
import {
  NgbDateStruct,
  NgbModal,
  NgbModalRef,
  NgbTooltip,
} from '@ng-bootstrap/ng-bootstrap'
import { DeviceDetectorService } from 'ngx-device-detector'
import { BehaviorSubject, Subject, of, throwError } from 'rxjs'
import { routes } from 'src/app/app-routing.module'
import { Correspondent } from 'src/app/data/correspondent'
import { CustomFieldDataType } from 'src/app/data/custom-field'
import { CustomFieldInstance } from 'src/app/data/custom-field-instance'
import { DataType } from 'src/app/data/datatype'
import { Document, DocumentVersionInfo } from 'src/app/data/document'
import { DocumentMetadata } from 'src/app/data/document-metadata'
import { DocumentType } from 'src/app/data/document-type'
import {
  FILTER_CORRESPONDENT,
  FILTER_CREATED_AFTER,
  FILTER_CREATED_BEFORE,
  FILTER_DOCUMENT_TYPE,
  FILTER_FULLTEXT_MORELIKE,
  FILTER_HAS_TAGS_ALL,
  FILTER_STORAGE_PATH,
} from 'src/app/data/filter-rule-type'
import { StoragePath } from 'src/app/data/storage-path'
import { PaperlessTaskStatus } from 'src/app/data/paperless-task'
import { Tag } from 'src/app/data/tag'
import { SETTINGS_KEYS, SuggestionSource } from 'src/app/data/ui-settings'
import { PermissionsGuard } from 'src/app/guards/permissions.guard'
import { CustomDatePipe } from 'src/app/pipes/custom-date.pipe'
import { DocumentTitlePipe } from 'src/app/pipes/document-title.pipe'
import { ComponentRouterService } from 'src/app/services/component-router.service'
import { DocumentListViewService } from 'src/app/services/document-list-view.service'
import { OpenDocumentsService } from 'src/app/services/open-documents.service'
import { PermissionsService } from 'src/app/services/permissions.service'
import { CorrespondentService } from 'src/app/services/rest/correspondent.service'
import { CustomFieldsService } from 'src/app/services/rest/custom-fields.service'
import { DocumentTypeService } from 'src/app/services/rest/document-type.service'
import { DocumentService } from 'src/app/services/rest/document.service'
import { StoragePathService } from 'src/app/services/rest/storage-path.service'
import { TagService } from 'src/app/services/rest/tag.service'
import { UserService } from 'src/app/services/rest/user.service'
import { SettingsService } from 'src/app/services/settings.service'
import { ToastService } from 'src/app/services/toast.service'
import { TaskNotificationService } from 'src/app/services/task-notification.service'
import { TrashService } from 'src/app/services/trash.service'
import { WebsocketStatusService } from 'src/app/services/websocket-status.service'
import { environment } from 'src/environments/environment'
import { ConfirmDialogComponent } from '../common/confirm-dialog/confirm-dialog.component'
import { PasswordRemovalConfirmDialogComponent } from '../common/confirm-dialog/password-removal-confirm-dialog/password-removal-confirm-dialog.component'
import { CustomFieldsDropdownComponent } from '../common/custom-fields-dropdown/custom-fields-dropdown.component'
import {
  PdfZoomLevel,
  PdfZoomScale,
} from '../common/pdf-viewer/pdf-viewer.types'
import { DocumentDetailComponent } from './document-detail.component'

const doc: Document = {
  id: 3,
  title: 'Doc 3',
  correspondent: 11,
  document_type: 21,
  storage_path: 31,
  tags: [41, 42, 43],
  content: 'text content',
  added: new Date('May 4, 2014 03:24:00').toISOString(),
  created: new Date('May 4, 2014 03:24:00').toISOString(),
  modified: new Date('May 4, 2014 03:24:00').toISOString(),
  archive_serial_number: null,
  original_file_name: 'file.pdf',
  owner: null,
  user_can_change: true,
  notes: [
    {
      created: new Date(),
      note: 'note 1',
      user: { id: 1, username: 'user1' },
    },
    {
      created: new Date(),
      note: 'note 2',
      user: { id: 2, username: 'user2' },
    },
  ],
  custom_fields: [
    {
      field: 0,
      value: 'custom foo bar',
    },
  ] as CustomFieldInstance[],
}

// Newest first, as the API returns them: 12 is the latest, 3 is the root
const docVersions: DocumentVersionInfo[] = [
  { id: 12, is_root: false },
  { id: 10, is_root: false },
  { id: doc.id, is_root: true },
]

const customFields = [
  {
    id: 0,
    name: 'Field 1',
    data_type: CustomFieldDataType.String,
    created: new Date(),
  },
  {
    id: 1,
    name: 'Custom Field 2',
    data_type: CustomFieldDataType.Integer,
    created: new Date(),
  },
]

describe('DocumentDetailComponent', () => {
  let component: DocumentDetailComponent
  let fixture: ComponentFixture<DocumentDetailComponent>
  let router: Router
  let activatedRoute: ActivatedRoute
  let documentService: DocumentService
  let openDocumentsService: OpenDocumentsService
  let modalService: NgbModal
  let toastService: ToastService
  let trashService: TrashService
  let documentListViewService: DocumentListViewService
  let settingsService: SettingsService
  let customFieldsService: CustomFieldsService
  let deviceDetectorService: DeviceDetectorService
  let httpTestingController: HttpTestingController
  let componentRouterService: ComponentRouterService

  let currentUserCan = true
  let currentUserHasObjectPermissions = true
  let currentUserOwnsObject = true

  beforeEach(async () => {
    TestBed.configureTestingModule({
      imports: [DocumentDetailComponent, RouterModule.forRoot(routes)],
      providers: [
        DocumentTitlePipe,
        {
          provide: TagService,
          useValue: {
            getCachedMany: (ids: number[]) =>
              of(
                ids.map((id) => ({
                  id,
                  name: `Tag${id}`,
                  is_inbox_tag: true,
                  color: '#ff0000',
                  text_color: '#000000',
                }))
              ),
            listAll: () =>
              of({
                count: 3,
                all: [41, 42, 43],
                results: [
                  {
                    id: 41,
                    name: 'Tag41',
                    is_inbox_tag: true,
                    color: '#ff0000',
                    text_color: '#000000',
                  },
                  {
                    id: 42,
                    name: 'Tag42',
                    is_inbox_tag: true,
                    color: '#ff0000',
                    text_color: '#000000',
                  },
                  {
                    id: 43,
                    name: 'Tag43',
                    is_inbox_tag: true,
                    color: '#ff0000',
                    text_color: '#000000',
                  },
                ],
              }),
          },
        },
        {
          provide: CorrespondentService,
          useValue: {
            listAll: () =>
              of({
                results: [
                  {
                    id: 11,
                    name: 'Correspondent11',
                  },
                ],
              }),
          },
        },
        {
          provide: DocumentTypeService,
          useValue: {
            listAll: () =>
              of({
                results: [
                  {
                    id: 21,
                    name: 'DocumentType21',
                  },
                ],
              }),
          },
        },
        {
          provide: StoragePathService,
          useValue: {
            listAll: () =>
              of({
                results: [
                  {
                    id: 31,
                    name: 'StoragePath31',
                  },
                ],
              }),
          },
        },
        {
          provide: UserService,
          useValue: {
            listAll: () =>
              of({
                results: [
                  {
                    id: 1,
                    username: 'user1',
                  },
                  {
                    id: 2,
                    username: 'user2',
                  },
                ],
              }),
          },
        },
        CustomFieldsService,
        {
          provide: PermissionsService,
          useValue: {
            currentUserCan: () => currentUserCan,
            currentUserHasObjectPermissions: () =>
              currentUserHasObjectPermissions,
            currentUserOwnsObject: () => currentUserOwnsObject,
          },
        },
        PermissionsGuard,
        CustomDatePipe,
        DatePipe,
        provideHttpClient(withInterceptorsFromDi()),
        provideHttpClientTesting(),
      ],
    }).compileComponents()

    router = TestBed.inject(Router)
    jest.spyOn(router, 'navigate').mockResolvedValue(true)
    activatedRoute = TestBed.inject(ActivatedRoute)
    openDocumentsService = TestBed.inject(OpenDocumentsService)
    documentService = TestBed.inject(DocumentService)
    modalService = TestBed.inject(NgbModal)
    toastService = TestBed.inject(ToastService)
    trashService = TestBed.inject(TrashService)
    documentListViewService = TestBed.inject(DocumentListViewService)
    settingsService = TestBed.inject(SettingsService)
    settingsService.currentUser.set({ id: 1 })
    customFieldsService = TestBed.inject(CustomFieldsService)
    deviceDetectorService = TestBed.inject(DeviceDetectorService)
    fixture = TestBed.createComponent(DocumentDetailComponent)
    httpTestingController = TestBed.inject(HttpTestingController)
    componentRouterService = TestBed.inject(ComponentRouterService)
    component = fixture.componentInstance
  })

  afterEach(() => {
    jest.useRealTimers()
  })

  function initNormally() {
    jest
      .spyOn(activatedRoute, 'paramMap', 'get')
      .mockReturnValue(of(convertToParamMap({ id: 3, section: 'details' })))
    jest
      .spyOn(documentService, 'get')
      .mockReturnValueOnce(of(Object.assign({}, doc)))
    jest.spyOn(openDocumentsService, 'getOpenDocument').mockReturnValue(null)
    jest
      .spyOn(openDocumentsService, 'openDocument')
      .mockReturnValueOnce(of(true))
    jest.spyOn(customFieldsService, 'listAll').mockReturnValue(
      of({
        count: customFields.length,
        all: customFields.map((f) => f.id),
        results: customFields,
      })
    )
    fixture.detectChanges()
  }

  it('should load four tabs via url params', () => {
    jest
      .spyOn(activatedRoute, 'paramMap', 'get')
      .mockReturnValue(of(convertToParamMap({ id: 3, section: 'notes' })))
    jest.spyOn(openDocumentsService, 'getOpenDocument').mockReturnValue(null)
    jest
      .spyOn(openDocumentsService, 'openDocument')
      .mockReturnValueOnce(of(true))
    fixture.detectChanges()
    expect(component.activeNavID()).toEqual(
      component.DocumentDetailNavIDs.Notes
    )
  })

  it('should switch from preview to details when pdf preview enters the DOM', () => {
    jest.useFakeTimers()
    component.nav = {
      activeId: component.DocumentDetailNavIDs.Preview,
      select: jest.fn(),
    } as any
    ;(component as any).pdfPreview = {
      nativeElement: { offsetParent: {} },
    }

    jest.advanceTimersByTime(0)
    expect(component.nav.select).toHaveBeenCalledWith(
      component.DocumentDetailNavIDs.Details
    )
  })

  it('should forward title key up value to titleSubject', () => {
    const subjectSpy = jest.spyOn(component.titleSubject, 'next')

    component.titleKeyUp({ target: { value: 'Updated title' } })

    expect(subjectSpy).toHaveBeenCalledWith('Updated title')
  })

  it('should change url on tab switch', () => {
    initNormally()
    const navigateSpy = jest.spyOn(router, 'navigate')
    component.nav.select(component.DocumentDetailNavIDs.Notes)
    component.nav.navChange.next({
      activeId: 1,
      nextId: component.DocumentDetailNavIDs.Notes,
      preventDefault: () => {},
    })
    fixture.detectChanges()
    expect(navigateSpy).toHaveBeenCalledWith(['documents', 3, 'notes'])
  })

  it('should forward id without section to details', () => {
    const navigateSpy = jest.spyOn(router, 'navigate')
    jest
      .spyOn(activatedRoute, 'paramMap', 'get')
      .mockReturnValue(of(convertToParamMap({ id: 3 })))
    fixture.detectChanges()
    expect(navigateSpy).toHaveBeenCalledWith(['documents', 3, 'details'], {
      replaceUrl: true,
    })
  })

  it('should update title after debounce', () => {
    jest.useFakeTimers()
    initNormally()
    component.titleInput.value = 'Foo Bar'
    component.titleSubject.next('Foo Bar')
    jest.advanceTimersByTime(1000)
    expect(component.documentForm.get('title').value).toEqual('Foo Bar')
  })

  it('should update the title form value without waiting for debounce or blur', () => {
    jest.useFakeTimers()
    initNormally()
    const input = component.titleInput.inputField.nativeElement
    input.value = 'Foo Bar'
    input.dispatchEvent(new Event('input'))
    expect(component.documentForm.get('title').value).toEqual('Foo Bar')
  })

  it('should load non-open document via param', () => {
    initNormally()
    expect(component.document()).toEqual(doc)
  })

  it('should redirect to root when opening a version document id', () => {
    const navigateSpy = jest.spyOn(router, 'navigate')
    jest
      .spyOn(activatedRoute, 'paramMap', 'get')
      .mockReturnValue(of(convertToParamMap({ id: 10, section: 'details' })))
    jest
      .spyOn(documentService, 'get')
      .mockReturnValueOnce(throwError(() => ({ status: 404 }) as any))
    const getRootSpy = jest
      .spyOn(documentService, 'getRootId')
      .mockReturnValue(of({ root_id: 3 }))
    jest.spyOn(openDocumentsService, 'getOpenDocument').mockReturnValue(null)
    jest
      .spyOn(openDocumentsService, 'openDocument')
      .mockReturnValueOnce(of(true))
    jest.spyOn(customFieldsService, 'listAll').mockReturnValue(
      of({
        count: customFields.length,
        all: customFields.map((f) => f.id),
        results: customFields,
      })
    )

    fixture.detectChanges()

    expect(getRootSpy).toHaveBeenCalledWith(10)
    expect(navigateSpy).toHaveBeenCalledWith(['documents', 3, 'details'], {
      replaceUrl: true,
    })
  })

  it('should navigate to 404 when root lookup fails', () => {
    const navigateSpy = jest.spyOn(router, 'navigate')
    jest
      .spyOn(activatedRoute, 'paramMap', 'get')
      .mockReturnValue(of(convertToParamMap({ id: 10, section: 'details' })))
    jest
      .spyOn(documentService, 'get')
      .mockReturnValueOnce(throwError(() => ({ status: 404 }) as any))
    jest
      .spyOn(documentService, 'getRootId')
      .mockReturnValue(throwError(() => new Error('boom')))
    jest.spyOn(openDocumentsService, 'getOpenDocument').mockReturnValue(null)
    jest
      .spyOn(openDocumentsService, 'openDocument')
      .mockReturnValueOnce(of(true))
    jest.spyOn(customFieldsService, 'listAll').mockReturnValue(
      of({
        count: customFields.length,
        all: customFields.map((f) => f.id),
        results: customFields,
      })
    )

    fixture.detectChanges()

    expect(navigateSpy).toHaveBeenCalledWith(['404'], { replaceUrl: true })
  })

  it('should not render a delete button for the root/original version', () => {
    const docWithVersions = {
      ...doc,
      versions: [
        {
          id: 10,
          added: new Date('2024-01-02T00:00:00Z'),
          version_label: 'Edited',
          checksum: 'bbbb',
          is_root: false,
        },
        {
          id: doc.id,
          added: new Date('2024-01-01T00:00:00Z'),
          version_label: 'Original',
          checksum: 'aaaa',
          is_root: true,
        },
      ],
    } as Document

    jest
      .spyOn(activatedRoute, 'paramMap', 'get')
      .mockReturnValue(of(convertToParamMap({ id: 3, section: 'details' })))
    jest.spyOn(documentService, 'get').mockReturnValueOnce(of(docWithVersions))
    jest
      .spyOn(documentService, 'getMetadata')
      .mockReturnValue(of({ has_archive_version: true } as any))
    jest.spyOn(openDocumentsService, 'getOpenDocument').mockReturnValue(null)
    jest
      .spyOn(openDocumentsService, 'openDocument')
      .mockReturnValueOnce(of(true))
    jest.spyOn(customFieldsService, 'listAll').mockReturnValue(
      of({
        count: customFields.length,
        all: customFields.map((f) => f.id),
        results: customFields,
      })
    )

    fixture.detectChanges()

    const deleteButtons = fixture.debugElement.queryAll(
      By.css('pngx-confirm-button')
    )
    expect(deleteButtons).toHaveLength(1)
  })

  it('should fall back to details tab when duplicates tab is active but no duplicates', () => {
    initNormally()
    component.activeNavID.set(component.DocumentDetailNavIDs.Duplicates)
    const noDupDoc = { ...doc, duplicate_documents: [] }

    component.updateComponent(noDupDoc)

    expect(component.activeNavID()).toEqual(
      component.DocumentDetailNavIDs.Details
    )
  })

  it('should load already-opened document via param', () => {
    initNormally()
    jest.spyOn(documentService, 'get').mockReturnValueOnce(of(doc))
    jest.spyOn(openDocumentsService, 'getOpenDocument').mockReturnValue(doc)
    jest.spyOn(customFieldsService, 'listAll').mockReturnValue(
      of({
        count: customFields.length,
        all: customFields.map((f) => f.id),
        results: customFields,
      })
    )
    fixture.detectChanges() // calls ngOnInit
    expect(component.document()).toEqual(doc)
  })

  it('should update cached open document duplicates when reloading an open doc', () => {
    const openDoc = { ...doc, duplicate_documents: [{ id: 1, title: 'Old' }] }
    const updatedDuplicates = [
      { id: 2, title: 'Newer duplicate', deleted_at: null },
    ]
    jest
      .spyOn(activatedRoute, 'paramMap', 'get')
      .mockReturnValue(of(convertToParamMap({ id: 3, section: 'details' })))
    jest.spyOn(documentService, 'get').mockReturnValue(
      of({
        ...doc,
        modified: '2024-01-02T00:00:00Z',
        duplicate_documents: updatedDuplicates,
      })
    )
    jest.spyOn(openDocumentsService, 'getOpenDocument').mockReturnValue(openDoc)
    const saveSpy = jest.spyOn(openDocumentsService, 'save')
    jest.spyOn(openDocumentsService, 'openDocument').mockReturnValue(of(true))
    jest.spyOn(customFieldsService, 'listAll').mockReturnValue(
      of({
        count: customFields.length,
        all: customFields.map((f) => f.id),
        results: customFields,
      })
    )

    fixture.detectChanges()

    expect(openDoc.duplicate_documents).toEqual(updatedDuplicates)
    expect(saveSpy).toHaveBeenCalled()
  })

  it('should disable form if user cannot edit', () => {
    currentUserHasObjectPermissions = false
    initNormally()
    expect(component.documentForm.disabled).toBeTruthy()
  })

  it('should not attempt to retrieve objects if user does not have permissions', () => {
    currentUserCan = false
    initNormally()
    expect(component.correspondents()).toBeUndefined()
    expect(component.documentTypes()).toBeUndefined()
    expect(component.storagePaths()).toBeUndefined()
    expect(component.users()).toBeUndefined()
    httpTestingController.expectNone(`${environment.apiBaseUrl}documents/tags/`)
    httpTestingController.expectNone(
      `${environment.apiBaseUrl}documents/correspondents/`
    )
    httpTestingController.expectNone(
      `${environment.apiBaseUrl}documents/document_types/`
    )
    httpTestingController.expectNone(
      `${environment.apiBaseUrl}documents/storage_paths/`
    )
    currentUserCan = true
  })

  it.each([
    ['tag', 'createTag'],
    ['document type', 'createDocumentType'],
    ['correspondent', 'createCorrespondent'],
    ['storage path', 'createStoragePath'],
  ] as const)(
    'should show a toast when creating a %s fails',
    (type, method) => {
      initNormally()
      const toastSpy = jest.spyOn(toastService, 'showError')
      let openModal: NgbModalRef
      modalService.activeInstances.subscribe((modal) => (openModal = modal[0]))
      component[method]('Example')
      const error = { error: { non_field_errors: ['Duplicate name'] } }
      openModal.componentInstance.failed.emit(error)
      expect(toastSpy).toHaveBeenCalledTimes(1)
      expect(toastSpy).toHaveBeenCalledWith(
        `Error occurred while creating ${type}.`,
        error
      )
    }
  )

  it('should support creating tag, remove from suggestions', () => {
    initNormally()
    component.suggestions.set({
      suggested_tags: ['Tag1', 'NewTag12'],
    })
    let openModal: NgbModalRef
    modalService.activeInstances.subscribe((modal) => (openModal = modal[0]))
    const modalSpy = jest.spyOn(modalService, 'open')
    component.createTag('NewTag12')
    expect(modalSpy).toHaveBeenCalled()
    openModal.componentInstance.succeeded.next({
      id: 12,
      name: 'NewTag12',
      is_inbox_tag: true,
      color: '#ff0000',
      text_color: '#000000',
    })
    expect(component.tagsInput.value).toContain(12)
    expect(component.suggestions().suggested_tags).not.toContain('NewTag12')
  })

  it('should support creating document type, remove from suggestions', () => {
    initNormally()
    component.suggestions.set({
      suggested_document_types: ['DocumentType1', 'NewDocType2'],
    })
    let openModal: NgbModalRef
    modalService.activeInstances.subscribe((modal) => (openModal = modal[0]))
    const modalSpy = jest.spyOn(modalService, 'open')
    component.createDocumentType('NewDocType2')
    expect(modalSpy).toHaveBeenCalled()
    openModal.componentInstance.succeeded.next({ id: 12, name: 'NewDocType12' })
    expect(component.documentForm.get('document_type').value).toEqual(12)
    expect(component.suggestions().suggested_document_types).not.toContain(
      'NewDocType2'
    )
  })

  it('should support creating correspondent, remove from suggestions', () => {
    initNormally()
    component.suggestions.set({
      suggested_correspondents: ['Correspondent1', 'NewCorrrespondent12'],
    })
    let openModal: NgbModalRef
    modalService.activeInstances.subscribe((modal) => (openModal = modal[0]))
    const modalSpy = jest.spyOn(modalService, 'open')
    component.createCorrespondent('NewCorrrespondent12')
    expect(modalSpy).toHaveBeenCalled()
    openModal.componentInstance.succeeded.next({
      id: 12,
      name: 'NewCorrrespondent12',
    })
    expect(component.documentForm.get('correspondent').value).toEqual(12)
    expect(component.suggestions().suggested_correspondents).not.toContain(
      'NewCorrrespondent12'
    )
  })

  it.each([
    ['tag', 'createTag', 'tags', 'suggested_tags'],
    [
      'document type',
      'createDocumentType',
      'document_type',
      'suggested_document_types',
    ],
    [
      'correspondent',
      'createCorrespondent',
      'correspondent',
      'suggested_correspondents',
    ],
  ])(
    'should create a %s after ML-only suggestions',
    (_, method, field, suggestedField) => {
      initNormally()
      component.suggestions.set({ tags: [1] })
      let openModal: NgbModalRef
      modalService.activeInstances.subscribe((modal) => (openModal = modal[0]))
      component[method]('New value')
      openModal.componentInstance.succeeded.next({
        id: 12,
        name: 'New value',
        is_inbox_tag: false,
        color: '#ff0000',
        text_color: '#000000',
      })

      if (field === 'tags') {
        expect(component.tagsInput.value).toContain(12)
      } else {
        expect(component.documentForm.get(field).value).toBe(12)
      }
      expect(component.suggestions()[suggestedField]).toEqual([])
    }
  )

  it('should support creating storage path', () => {
    initNormally()
    let openModal: NgbModalRef
    modalService.activeInstances.subscribe((modal) => (openModal = modal[0]))
    const modalSpy = jest.spyOn(modalService, 'open')
    component.createStoragePath('NewStoragePath12')
    expect(modalSpy).toHaveBeenCalled()
    openModal.componentInstance.succeeded.next({
      id: 12,
      name: 'NewStoragePath12',
    })
    expect(component.documentForm.get('storage_path').value).toEqual(12)
  })

  it('should allow dischard changes', () => {
    initNormally()
    component.title.set('Foo Bar')
    fixture.detectChanges()
    jest.spyOn(documentService, 'get').mockReturnValueOnce(of(doc))
    component.discard()
    fixture.detectChanges()
    expect(component.title()).toEqual(doc.title)
    expect(openDocumentsService.hasDirty()).toBeFalsy()
    // this time with error, mostly for coverage
    component.title.set('Foo Bar')
    fixture.detectChanges()
    const navigateSpy = jest.spyOn(router, 'navigate')
    jest
      .spyOn(documentService, 'get')
      .mockReturnValueOnce(throwError(() => new Error('unable to discard')))
    component.discard()
    fixture.detectChanges()
    expect(navigateSpy).toHaveBeenCalledWith(['404'], { replaceUrl: true })
  })

  it('discard should request the currently selected version', () => {
    initNormally()
    const getSpy = jest.spyOn(documentService, 'get')
    getSpy.mockClear()
    getSpy.mockReturnValueOnce(of(doc))

    component.selectedVersionId.set(10)
    component.discard()

    expect(getSpy).toHaveBeenCalledWith(component.documentId(), 10)
  })

  it('should 404 on invalid id', () => {
    const navigateSpy = jest.spyOn(router, 'navigate')
    jest
      .spyOn(activatedRoute, 'paramMap', 'get')
      .mockReturnValue(of(convertToParamMap({ id: 999, section: 'details' })))
    jest.spyOn(documentService, 'get').mockReturnValueOnce(of(null))
    fixture.detectChanges()
    expect(navigateSpy).toHaveBeenCalledWith(['404'], { replaceUrl: true })
  })

  it('should navigate to 404 if error on load', () => {
    jest
      .spyOn(activatedRoute, 'paramMap', 'get')
      .mockReturnValue(of(convertToParamMap({ id: 3, section: 'details' })))
    const navigateSpy = jest.spyOn(router, 'navigate')
    jest
      .spyOn(documentService, 'get')
      .mockReturnValue(throwError(() => new Error('not found')))
    fixture.detectChanges()
    expect(navigateSpy).toHaveBeenCalledWith(['404'], { replaceUrl: true })
  })

  it('should support save, close and show success toast', () => {
    initNormally()
    component.title.set('Foo Bar')
    const closeSpy = jest.spyOn(component, 'close')
    const patchSpy = jest.spyOn(documentService, 'patch')
    const toastSpy = jest.spyOn(toastService, 'showSuccess')
    patchSpy.mockImplementation((o) => of(doc))
    component.save(true)
    expect(patchSpy).toHaveBeenCalled()
    expect(closeSpy).toHaveBeenCalled()
    expect(toastSpy).toHaveBeenCalledWith(
      'Document "Doc 3" saved successfully.'
    )
  })

  it('should support save without close and show success toast', () => {
    initNormally()
    component.title.set('Foo Bar')
    const closeSpy = jest.spyOn(component, 'close')
    const patchSpy = jest.spyOn(documentService, 'patch')
    const toastSpy = jest.spyOn(toastService, 'showSuccess')
    patchSpy.mockImplementation((o) => of(doc))
    component.save()
    expect(patchSpy).toHaveBeenCalled()
    expect(closeSpy).not.toHaveBeenCalled()
    expect(toastSpy).toHaveBeenCalledWith(
      'Document "Doc 3" saved successfully.'
    )
  })

  it('save should target currently selected version', () => {
    initNormally()
    component.selectedVersionId.set(10)
    const patchSpy = jest.spyOn(documentService, 'patch')
    patchSpy.mockReturnValue(of(doc))

    component.save()

    expect(patchSpy).toHaveBeenCalled()
    expect(patchSpy.mock.calls[0][1]).toEqual(10)
  })

  it('should show toast error on save if error occurs', () => {
    currentUserHasObjectPermissions = true
    initNormally()
    component.title.set('Foo Bar')
    const closeSpy = jest.spyOn(component, 'close')
    const patchSpy = jest.spyOn(documentService, 'patch')
    const toastSpy = jest.spyOn(toastService, 'showError')
    const error = new Error('failed to save')
    patchSpy.mockImplementation(() => throwError(() => error))
    component.save()
    expect(patchSpy).toHaveBeenCalled()
    expect(closeSpy).not.toHaveBeenCalled()
    expect(toastSpy).toHaveBeenCalledWith(
      'Error saving document "Doc 3"',
      error
    )
  })

  it('should show error toast on save but close if user can no longer edit', () => {
    currentUserHasObjectPermissions = false
    initNormally()
    component.title.set('Foo Bar')
    const closeSpy = jest.spyOn(component, 'close')
    const patchSpy = jest.spyOn(documentService, 'patch')
    const toastSpy = jest.spyOn(toastService, 'showSuccess')
    patchSpy.mockImplementation(() =>
      throwError(() => new Error('failed to save'))
    )
    component.save(true)
    expect(patchSpy).toHaveBeenCalled()
    expect(closeSpy).toHaveBeenCalled()
    expect(toastSpy).toHaveBeenCalledWith(
      'Document "Doc 3" saved successfully.'
    )
  })

  it('should allow save and next', () => {
    initNormally()
    const nextDocId = 100
    component.title.set('Foo Bar')
    const patchSpy = jest.spyOn(documentService, 'patch')
    patchSpy.mockReturnValue(of(doc))
    const nextSpy = jest.spyOn(documentListViewService, 'getNext')
    nextSpy.mockReturnValue(of(nextDocId))
    const closeSpy = jest.spyOn(openDocumentsService, 'closeDocument')
    closeSpy.mockReturnValue(of(true))
    const navigateSpy = jest.spyOn(router, 'navigate')

    component.saveEditNext()
    expect(patchSpy).toHaveBeenCalled()
    expect(navigateSpy).toHaveBeenCalledWith(['documents', nextDocId])
    expect
  })

  it('should show toast error on save & next if error occurs', () => {
    currentUserHasObjectPermissions = true
    initNormally()
    component.title.set('Foo Bar')
    const closeSpy = jest.spyOn(component, 'close')
    const patchSpy = jest.spyOn(documentService, 'patch')
    const toastSpy = jest.spyOn(toastService, 'showError')
    const error = new Error('failed to save')
    patchSpy.mockImplementation(() => throwError(() => error))
    component.saveEditNext()
    expect(patchSpy).toHaveBeenCalled()
    expect(closeSpy).not.toHaveBeenCalled()
    expect(toastSpy).toHaveBeenCalledWith('Error saving document', error)
  })

  it('should show save button and save & close or save & next', () => {
    const nextSpy = jest.spyOn(component, 'hasNext')
    nextSpy.mockReturnValueOnce(false)
    fixture.detectChanges()
    expect(
      fixture.debugElement
        .queryAll(By.css('button.btn'))
        .find((b) => b.nativeElement.textContent.trim() === 'Save')
    ).not.toBeUndefined()
    expect(
      fixture.debugElement
        .queryAll(By.css('button.btn'))
        .find((b) => b.nativeElement.textContent.trim() === 'Save & close')
    ).not.toBeUndefined()
    expect(
      fixture.debugElement
        .queryAll(By.css('button.btn'))
        .find((b) => b.nativeElement.textContent.trim() === 'Save & next')
    ).toBeUndefined()
    nextSpy.mockReturnValue(true)
    component.networkActive.set(true)
    fixture.detectChanges()
    expect(
      fixture.debugElement
        .queryAll(By.css('button.btn'))
        .find((b) => b.nativeElement.textContent.trim() === 'Save & close')
    ).toBeUndefined()
    expect(
      fixture.debugElement
        .queryAll(By.css('button.btn'))
        .find((b) => b.nativeElement.textContent.trim() === 'Save & next')
    ).not.toBeUndefined()
  })

  it('should allow close and navigate to documents by default', () => {
    initNormally()
    const navigateSpy = jest.spyOn(router, 'navigate')
    component.close()
    expect(navigateSpy).toHaveBeenCalledWith(['documents'])
  })

  it('should allow close and navigate to the last view if available', () => {
    initNormally()
    jest
      .spyOn(componentRouterService, 'getComponentURLBefore')
      .mockReturnValue('dashboard')
    const navigateSpy = jest.spyOn(router, 'navigate')
    component.close()
    expect(navigateSpy).toHaveBeenCalledWith(['dashboard'])
  })

  it('should allow close and navigate to documents by default', () => {
    initNormally()
    jest
      .spyOn(documentListViewService, 'activeSavedViewId', 'get')
      .mockReturnValue(77)
    const navigateSpy = jest.spyOn(router, 'navigate')
    component.close()
    expect(navigateSpy).toHaveBeenCalledWith(['view', 77])
  })

  it('should close back to the dashboard even if a saved view is active', () => {
    initNormally()
    jest
      .spyOn(componentRouterService, 'getComponentURLBefore')
      .mockReturnValue('dashboard')
    jest
      .spyOn(documentListViewService, 'activeSavedViewId', 'get')
      .mockReturnValue(77)
    const navigateSpy = jest.spyOn(router, 'navigate')
    component.close()
    expect(navigateSpy).toHaveBeenCalledWith(['dashboard'])
    expect(navigateSpy).not.toHaveBeenCalledWith(['view', 77])
  })

  it('should not close if e.g. user-cancelled', () => {
    initNormally()
    jest.spyOn(openDocumentsService, 'closeDocument').mockReturnValue(of(false))
    const navigateSpy = jest.spyOn(router, 'navigate')
    component.close()
    expect(navigateSpy).not.toHaveBeenCalled()
  })

  it('should support delete, ask for confirmation', () => {
    initNormally()
    let openModal: NgbModalRef
    modalService.activeInstances.subscribe((modal) => (openModal = modal[0]))
    const modalSpy = jest.spyOn(modalService, 'open')
    const deleteSpy = jest.spyOn(documentService, 'delete')
    deleteSpy.mockReturnValue(of(true))
    const notifySpy = jest
      .spyOn(trashService, 'notifyMovedToTrash')
      .mockImplementation(() => {})
    component.delete()
    expect(modalSpy).toHaveBeenCalled()
    const modalCloseSpy = jest.spyOn(openModal, 'close')
    openModal.componentInstance.confirmClicked.next()
    expect(deleteSpy).toHaveBeenCalled()
    expect(modalCloseSpy).toHaveBeenCalled()
    expect(notifySpy).toHaveBeenCalledWith(expect.any(String), [doc.id])
  })

  it('should allow retry delete if error', () => {
    initNormally()
    let openModal: NgbModalRef
    modalService.activeInstances.subscribe((modal) => (openModal = modal[0]))
    const modalSpy = jest.spyOn(modalService, 'open')
    const deleteSpy = jest.spyOn(documentService, 'delete')
    deleteSpy.mockReturnValueOnce(throwError(() => new Error('one time')))
    component.delete()
    expect(modalSpy).toHaveBeenCalled()
    const modalCloseSpy = jest.spyOn(openModal, 'close')
    openModal.componentInstance.confirmClicked.next()
    expect(deleteSpy).toHaveBeenCalled()
    expect(modalCloseSpy).not.toHaveBeenCalled()
    deleteSpy.mockReturnValueOnce(of(true))
    // retry
    openModal.componentInstance.confirmClicked.next()
    expect(deleteSpy).toHaveBeenCalled()
    expect(modalCloseSpy).toHaveBeenCalled()
  })

  it('should support more like quick filter', () => {
    initNormally()
    const qfSpy = jest.spyOn(documentListViewService, 'quickFilter')
    component.moreLike()
    expect(qfSpy).toHaveBeenCalledWith([
      {
        rule_type: FILTER_FULLTEXT_MORELIKE,
        value: doc.id.toString(),
      },
    ])
  })

  it('should queue reprocess, show the task link and close the modal', () => {
    jest.useFakeTimers()
    initNormally()
    const reprocessSpy = jest.spyOn(documentService, 'reprocessDocuments')
    reprocessSpy.mockReturnValue(of({ result: 'OK', task_id: 'reprocess-1' }))
    let openModal: NgbModalRef
    modalService.activeInstances.subscribe((modal) => (openModal = modal[0]))
    const modalSpy = jest.spyOn(modalService, 'open')
    const toastSpy = jest.spyOn(toastService, 'show')
    component.reprocess()
    const modalCloseSpy = jest.spyOn(openModal, 'close')
    openModal.componentInstance.confirmClicked.next()
    expect(reprocessSpy).toHaveBeenCalledWith({ documents: [doc.id] }, false)
    expect(modalSpy).toHaveBeenCalled()
    expect(toastSpy).not.toHaveBeenCalled()
    expect(modalCloseSpy).toHaveBeenCalled()
    jest.advanceTimersByTime(400)
    expect(toastSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        content: 'Document reprocessing queued.',
        actionName: 'View task',
      })
    )
    toastSpy.mock.calls.at(-1)[0].action()
    expect(router.navigate).toHaveBeenCalledWith(['/tasks'], {
      queryParams: { task_id: 'reprocess-1' },
    })
    expect(modalCloseSpy).toHaveBeenCalled()
    jest.useRealTimers()
  })

  it('should run a workflow on the document, confirm and close modal', () => {
    jest.useFakeTimers()
    initNormally()
    const bulkEditSpy = jest.spyOn(documentService, 'bulkEdit')
    bulkEditSpy.mockReturnValue(of({ result: 'OK', task_id: 'workflow-1' }))
    let openModal: NgbModalRef
    modalService.activeInstances.subscribe((modal) => (openModal = modal[0]))
    const toastSpy = jest.spyOn(toastService, 'show')
    component.runWorkflow()
    expect(openModal.componentInstance.singleDocument).toBe(true)
    expect(openModal.componentInstance.force).toBe(true)
    const modalCloseSpy = jest.spyOn(openModal, 'close')
    openModal.componentInstance.workflowId = 5
    openModal.componentInstance.confirmClicked.next()
    expect(bulkEditSpy).toHaveBeenCalledWith(
      { documents: [doc.id] },
      'run_workflow',
      { workflow: 5, filter_documents: false }
    )
    jest.advanceTimersByTime(400)
    expect(toastSpy).toHaveBeenCalledWith(
      expect.objectContaining({ content: 'Workflow queued.' })
    )
    expect(modalCloseSpy).toHaveBeenCalled()
    jest.useRealTimers()
  })

  it('should apply workflow filters when the single-document checkbox is cleared', () => {
    initNormally()
    const bulkEditSpy = jest.spyOn(documentService, 'bulkEdit')
    bulkEditSpy.mockReturnValue(of({ result: 'OK', task_id: 'workflow-2' }))
    let openModal: NgbModalRef
    modalService.activeInstances.subscribe((modal) => (openModal = modal[0]))
    component.runWorkflow()
    openModal.componentInstance.workflowId = 5
    openModal.componentInstance.force = false
    openModal.componentInstance.confirmClicked.next()
    expect(bulkEditSpy).toHaveBeenCalledWith(
      { documents: [doc.id] },
      'run_workflow',
      { workflow: 5, filter_documents: true }
    )
  })

  it('should pass remote OCR choice when reprocessing', () => {
    initNormally()
    const reprocessSpy = jest.spyOn(documentService, 'reprocessDocuments')
    reprocessSpy.mockReturnValue(of({ result: 'OK', task_id: 'reprocess-2' }))
    let openModal: NgbModalRef
    modalService.activeInstances.subscribe((modal) => (openModal = modal[0]))
    component.reprocess()
    openModal.componentInstance.remoteOcr = true
    openModal.componentInstance.confirmClicked.next()
    expect(reprocessSpy).toHaveBeenCalledWith({ documents: [doc.id] }, true)
  })

  it('should show error if redo ocr call fails', () => {
    initNormally()
    const reprocessSpy = jest.spyOn(documentService, 'reprocessDocuments')
    let openModal: NgbModalRef
    modalService.activeInstances.subscribe((modal) => (openModal = modal[0]))
    const toastSpy = jest.spyOn(toastService, 'showError')
    component.reprocess()
    const modalCloseSpy = jest.spyOn(openModal, 'close')
    reprocessSpy.mockReturnValue(throwError(() => new Error('error occurred')))
    openModal.componentInstance.confirmClicked.next()
    expect(toastSpy).toHaveBeenCalled()
    expect(modalCloseSpy).not.toHaveBeenCalled()
  })

  it('should support next doc', () => {
    initNormally()
    const serviceSpy = jest.spyOn(documentListViewService, 'getNext')
    const routerSpy = jest.spyOn(router, 'navigate')
    serviceSpy.mockReturnValue(of(100))
    component.nextDoc()
    expect(serviceSpy).toHaveBeenCalled()
    expect(routerSpy).toHaveBeenCalledWith(['documents', 100])
  })

  it('should support previous doc', () => {
    initNormally()
    const serviceSpy = jest.spyOn(documentListViewService, 'getPrevious')
    const routerSpy = jest.spyOn(router, 'navigate')
    serviceSpy.mockReturnValue(of(100))
    component.previousDoc()
    expect(serviceSpy).toHaveBeenCalled()
    expect(routerSpy).toHaveBeenCalledWith(['documents', 100])
  })

  it('should support password-protected PDFs with a password field', () => {
    initNormally()
    component.onError(Object.assign(new Error(), { name: 'PasswordException' }))
    expect(component.requiresPassword).toBeTruthy()
    fixture.detectChanges()
    expect(
      fixture.debugElement.query(By.css('input[type=password]'))
    ).not.toBeUndefined()
    component.password = 'foo'
    component.pdfPreviewLoaded({ numPages: 1000 } as any)
    expect(component.requiresPassword).toBeFalsy()
  })

  it('should support Enter key in password field', () => {
    initNormally()
    component.metadata.set({ has_archive_version: true })
    component.onError(Object.assign(new Error(), { name: 'PasswordException' }))
    fixture.detectChanges()
    expect(component.password).toBeUndefined()
    const pwField = fixture.debugElement.query(By.css('input[type=password]'))
    pwField.nativeElement.value = 'foobar'
    pwField.nativeElement.dispatchEvent(
      new KeyboardEvent('keyup', { key: 'Enter' })
    )
    expect(component.password).toEqual('foobar')
  })

  it('should update n pages after pdf loaded', () => {
    initNormally()
    component.pdfPreviewLoaded({ numPages: 1000 } as any)
    expect(component.previewNumPages()).toEqual(1000)
  })

  it('should mark preview loaded after pdf loads', () => {
    initNormally()
    expect(component.previewLoaded()).toBeFalsy()
    component.pdfPreviewLoaded({ numPages: 1000 } as any)
    expect(component.previewNumPages()).toEqual(1000)
    expect(component.previewLoaded()).toBeTruthy()
  })

  it('should replace the PDF loading spinner with an error until the preview reloads', () => {
    initNormally()
    component.metadata.set({ has_archive_version: true })
    fixture.detectChanges()

    fixture.debugElement
      .query(By.css('pngx-pdf-viewer'))
      .triggerEventHandler('loadError', new Error('Network error'))
    fixture.detectChanges()

    expect(
      fixture.debugElement.query(By.css('.thumb-preview.fade'))
    ).not.toBeNull()
    expect(
      fixture.debugElement.query(By.css('.pdf-viewer-container [role="alert"]'))
        .nativeElement.textContent
    ).toContain('Error loading the PDF preview.')

    component.pdfPreviewLoaded({ numPages: 1 } as any)
    fixture.detectChanges()
    expect(
      fixture.debugElement.query(By.css('.pdf-viewer-container [role="alert"]'))
    ).toBeNull()
  })

  it('should support zoom controls', () => {
    initNormally()
    component.setZoom(PdfZoomLevel.One) // from select
    expect(component.previewZoomSetting()).toEqual('1')
    component.increaseZoom()
    expect(component.previewZoomSetting()).toEqual('1.5')
    component.increaseZoom()
    expect(component.previewZoomSetting()).toEqual('2')
    component.decreaseZoom()
    expect(component.previewZoomSetting()).toEqual('1.5')
    component.setZoom(PdfZoomLevel.One) // from select
    component.decreaseZoom()
    expect(component.previewZoomSetting()).toEqual('.75')

    component.setZoom(PdfZoomScale.PageFit) // from select
    expect(component.previewZoomScale()).toEqual('page-fit')
    expect(component.previewZoomSetting()).toEqual('1')
    component.increaseZoom()
    expect(component.previewZoomSetting()).toEqual('1.5')
    expect(component.previewZoomScale()).toEqual('page-width')

    component.setZoom(PdfZoomScale.PageFit) // from select
    expect(component.previewZoomScale()).toEqual('page-fit')
    expect(component.previewZoomSetting()).toEqual('1')
    component.decreaseZoom()
    expect(component.previewZoomSetting()).toEqual('.5')
    expect(component.previewZoomScale()).toEqual('page-width')
  })

  it('should select correct zoom setting in dropdown', () => {
    initNormally()
    component.setZoom(PdfZoomScale.PageFit)
    expect(component.currentZoom).toEqual(PdfZoomScale.PageFit)
    component.setZoom(PdfZoomLevel.Quarter)
    expect(component.currentZoom).toEqual(PdfZoomLevel.Quarter)
  })

  it('should support updating notes dynamically', () => {
    const notes = [
      {
        id: 1,
        note: 'hello world',
      },
    ]
    initNormally()
    const refreshSpy = jest.spyOn(openDocumentsService, 'refreshDocument')
    component.notesUpdated(notes) // called by notes component
    expect(component.document().notes).toEqual(notes)
    expect(refreshSpy).toHaveBeenCalled()
  })

  it('should support quick filtering by correspondent', () => {
    initNormally()
    const object = {
      id: 22,
      name: 'Correspondent22',
    } as Correspondent
    const qfSpy = jest.spyOn(documentListViewService, 'quickFilter')
    component.filterDocuments([object], DataType.Correspondent)
    expect(qfSpy).toHaveBeenCalledWith([
      {
        rule_type: FILTER_CORRESPONDENT,
        value: object.id.toString(),
      },
    ])
  })

  it('should support quick filtering by doc type', () => {
    initNormally()
    const object = { id: 22, name: 'DocumentType22' } as DocumentType
    const qfSpy = jest.spyOn(documentListViewService, 'quickFilter')
    component.filterDocuments([object], DataType.DocumentType)
    expect(qfSpy).toHaveBeenCalledWith([
      {
        rule_type: FILTER_DOCUMENT_TYPE,
        value: object.id.toString(),
      },
    ])
  })

  it('should support quick filtering by storage path', () => {
    initNormally()
    const object = {
      id: 22,
      name: 'StoragePath22',
      path: '/foo/bar/',
    } as StoragePath
    const qfSpy = jest.spyOn(documentListViewService, 'quickFilter')
    component.filterDocuments([object], DataType.StoragePath)
    expect(qfSpy).toHaveBeenCalledWith([
      {
        rule_type: FILTER_STORAGE_PATH,
        value: object.id.toString(),
      },
    ])
  })

  it('should support quick filtering by all tags', () => {
    initNormally()
    const object1 = {
      id: 22,
      name: 'Tag22',
      is_inbox_tag: true,
      color: '#ff0000',
      text_color: '#000000',
    } as Tag
    const object2 = {
      id: 23,
      name: 'Tag22',
      is_inbox_tag: true,
      color: '#ff0000',
      text_color: '#000000',
    } as Tag
    const qfSpy = jest.spyOn(documentListViewService, 'quickFilter')
    component.filterDocuments([object1, object2], DataType.Tag)
    expect(qfSpy).toHaveBeenCalledWith([
      {
        rule_type: FILTER_HAS_TAGS_ALL,
        value: object1.id.toString(),
      },
      {
        rule_type: FILTER_HAS_TAGS_ALL,
        value: object2.id.toString(),
      },
    ])
  })

  it('should support quick filtering by date after - 1d and before +1d', () => {
    initNormally()
    const object = { year: 2023, month: 5, day: 14 } as NgbDateStruct
    const qfSpy = jest.spyOn(documentListViewService, 'quickFilter')
    component.filterDocuments([object])
    expect(qfSpy).toHaveBeenCalledWith([
      {
        rule_type: FILTER_CREATED_AFTER,
        value: '2023-05-13',
      },
      {
        rule_type: FILTER_CREATED_BEFORE,
        value: '2023-05-15',
      },
    ])
  })

  it('should detect RTL languages and add css class to content textarea', () => {
    initNormally()
    component.metadata.set({ lang: 'he' })
    component.nav.select(2) // content
    fixture.detectChanges()
    expect(component.isRTL).toBeTruthy()
    expect(fixture.debugElement.queryAll(By.css('textarea.rtl'))).not.toBeNull()
  })

  it('should display built-in pdf viewer if not disabled', async () => {
    initNormally()
    component.document.update((document) => ({
      ...document,
      archived_file_name: 'file.pdf',
    }))
    settingsService.set(SETTINGS_KEYS.USE_NATIVE_PDF_VIEWER, false)
    expect(component.useNativePdfViewer).toBeFalsy()
    await fixture.whenStable()
    expect(fixture.debugElement.query(By.css('pngx-pdf-viewer'))).not.toBeNull()
  })

  it('should display native pdf viewer if enabled', () => {
    initNormally()
    component.document.update((document) => ({
      ...document,
      archived_file_name: 'file.pdf',
    }))
    settingsService.set(SETTINGS_KEYS.USE_NATIVE_PDF_VIEWER, true)
    expect(component.useNativePdfViewer).toBeTruthy()
    fixture.detectChanges()
    expect(fixture.debugElement.query(By.css('object'))).not.toBeNull()
  })

  it('should reflect signal-backed document detail display settings', () => {
    settingsService.set(SETTINGS_KEYS.DOCUMENT_EDITING_OVERLAY_THUMBNAIL, false)
    settingsService.set(SETTINGS_KEYS.DOCUMENT_DETAILS_HIDDEN_FIELDS, [
      component.DocumentDetailFieldID.Correspondent,
    ])

    expect(component.showThumbnailOverlay).toBeFalsy()
    expect(
      component.isFieldHidden(component.DocumentDetailFieldID.Correspondent)
    ).toBeTruthy()
    expect(
      component.isFieldHidden(component.DocumentDetailFieldID.DocumentType)
    ).toBeFalsy()

    settingsService.set(SETTINGS_KEYS.DOCUMENT_EDITING_OVERLAY_THUMBNAIL, true)
    settingsService.set(SETTINGS_KEYS.DOCUMENT_DETAILS_HIDDEN_FIELDS, [])

    expect(component.showThumbnailOverlay).toBeTruthy()
    expect(
      component.isFieldHidden(component.DocumentDetailFieldID.Correspondent)
    ).toBeFalsy()
  })

  it('should attempt to retrieve metadata', () => {
    const metadataSpy = jest.spyOn(documentService, 'getMetadata')
    metadataSpy.mockReturnValue(of({ has_archive_version: true }))
    initNormally()
    expect(metadataSpy).toHaveBeenCalledWith(doc.id, null)
  })

  it('should pass metadata version only for non-latest selected versions', () => {
    const metadataSpy = jest.spyOn(documentService, 'getMetadata')
    metadataSpy.mockReturnValue(of({ has_archive_version: true }))
    initNormally()

    expect(metadataSpy).toHaveBeenCalledWith(doc.id, null)

    metadataSpy.mockClear()
    component.document().versions = [
      { id: 10, is_root: false },
      { id: doc.id, is_root: true },
    ] as any
    jest.spyOn(documentService, 'getPreviewUrl').mockReturnValue('preview-root')
    jest.spyOn(documentService, 'getThumbUrl').mockReturnValue('thumb-root')
    jest
      .spyOn(documentService, 'get')
      .mockReturnValue(of({ content: 'root' } as Document))

    component.selectVersion(doc.id)
    httpTestingController.expectNone('preview-root')

    expect(metadataSpy).toHaveBeenCalledWith(doc.id, doc.id)
  })

  it('should show an error if failed metadata retrieval', () => {
    const error = new Error('metadata error')
    jest
      .spyOn(documentService, 'getMetadata')
      .mockReturnValue(throwError(() => error))
    const toastSpy = jest.spyOn(toastService, 'showError')
    initNormally()
    expect(toastSpy).toHaveBeenCalledWith('Error retrieving metadata', error)
  })

  it('should display custom fields', () => {
    initNormally()
    expect(fixture.debugElement.nativeElement.textContent).toContain(
      customFields[0].name
    )
  })

  it('offers a suggestion only while the attached field is empty', async () => {
    initNormally()
    const control = component.customFieldFormFields.at(0).get('value')
    const button = () =>
      fixture.nativeElement.querySelector('pngx-custom-field-suggestion button')
    component.suggestions.set({
      custom_fields: { 0: { value: '0007', quote: 'Invoice 0007' } },
    })
    fixture.detectChanges()
    expect(button()).toBeNull()
    control.setValue('')
    fixture.detectChanges()
    expect(button().textContent).toContain('0007')
    const patch = jest.spyOn(documentService, 'patch')
    button().click()
    fixture.detectChanges()
    await fixture.whenStable()
    expect(
      fixture.nativeElement.querySelector(
        'pngx-input-text[formControlName="value"] input'
      ).value
    ).toBe('0007')
    expect(control.value).toBe('0007')
    expect(control.dirty).toBe(true)
    expect(button()).toBeNull()
    expect(patch).not.toHaveBeenCalled()
    component.save(true)
    expect(patch.mock.lastCall[0].custom_fields).toEqual([
      { field: 0, value: '0007' },
    ])
  })

  it('adds a suggested field without overwriting pending edits or saving', () => {
    initNormally()
    const patch = jest.spyOn(documentService, 'patch')
    const first = component.customFieldFormFields.at(0).get('value')
    first.setValue('Unsaved edit')
    component.suggestions.set({
      custom_fields: {
        0: { value: 'Ignore', quote: 'Ignore' },
        1: { value: 0, quote: 'Quantity 0' },
        999: { value: 'Unknown', quote: 'Unknown' },
      },
    })
    fixture.detectChanges()
    const buttons = () =>
      fixture.nativeElement.querySelectorAll(
        'pngx-custom-field-suggestion button'
      )
    expect(buttons()).toHaveLength(1)
    expect(buttons()[0].textContent).toContain('Custom Field 2 (0)')
    buttons()[0].click()
    fixture.detectChanges()
    expect(buttons()).toHaveLength(0)
    expect(component.customFieldFormFields.at(0).get('value')).toBe(first)
    expect(component.customFieldFormFields.at(1).value.value).toBe(0)
    expect(patch).not.toHaveBeenCalled()
    component.save(true)
    expect(patch.mock.lastCall[0].custom_fields).toEqual([
      { field: 0, value: 'Unsaved edit' },
      { field: 1, value: 0 },
    ])
  })

  it('renders the suggested amount and currency in an attached field', async () => {
    initNormally()
    const field = {
      id: 2,
      name: 'Total',
      data_type: CustomFieldDataType.Monetary,
      extra_data: { default_currency: 'USD' },
    }
    component.customFields.set([...customFields, field])
    component.addField(field)
    component.suggestions.set({
      custom_fields: { 2: { value: 'EUR119.00', quote: 'Total EUR 119' } },
    })
    fixture.detectChanges()
    await fixture.whenStable()
    fixture.detectChanges()
    const inputs = fixture.nativeElement.querySelectorAll(
      'pngx-input-monetary input'
    )
    expect(inputs[1].value).toBe('')

    fixture.nativeElement
      .querySelector('pngx-custom-field-suggestion button')
      .click()
    fixture.detectChanges()
    await fixture.whenStable()
    expect(component.customFieldFormFields.at(1).value.value).toBe('EUR119.00')
    expect(inputs[1].value).toBe('119.00')
    expect(inputs[0].value).toBe('EUR')
  })

  it('formats suggested money and keeps its currency when adding the field', async () => {
    initNormally()
    component.customFields.set([
      ...customFields,
      { id: 2, name: 'Total', data_type: CustomFieldDataType.Monetary },
    ])
    component.suggestions.set({
      custom_fields: { 2: { value: 'EUR119.00', quote: 'Total EUR 119' } },
    })
    fixture.detectChanges()
    const button = fixture.nativeElement.querySelector(
      'pngx-custom-field-suggestion button'
    )
    expect(button.textContent).toContain('€119.00')
    button.click()
    fixture.detectChanges()
    await fixture.whenStable()
    expect(component.customFieldFormFields.at(1).value.value).toBe('EUR119.00')
    expect(
      fixture.nativeElement.querySelector(
        'pngx-input-monetary input[type="number"]'
      ).value
    ).toBe('119.00')
  })

  it('formats a suggested date for display and applies the ISO value', () => {
    initNormally()
    settingsService.set(SETTINGS_KEYS.DATE_FORMAT, 'longDate')
    settingsService.set(SETTINGS_KEYS.DATE_LOCALE, 'en-US')
    component.customFields.set([
      ...customFields,
      { id: 2, name: 'Due', data_type: CustomFieldDataType.Date },
    ])
    component.suggestions.set({
      custom_fields: { 2: { value: '2026-02-01', quote: 'Due 2026-02-01' } },
    })
    fixture.detectChanges()
    const button = fixture.nativeElement.querySelector(
      'pngx-custom-field-suggestion button'
    )
    expect(button.textContent).toContain('Due (February 1, 2026)')
    button.click()
    expect(component.customFieldFormFields.at(1).value.value).toBe('2026-02-01')
  })

  it('should support add custom field, correctly send via post', () => {
    initNormally()
    const initialLength = doc.custom_fields.length
    expect(component.customFieldFormFields).toHaveLength(initialLength)
    component.addField(customFields[1])
    fixture.detectChanges()
    expect(component.document().custom_fields).toHaveLength(initialLength + 1)
    expect(component.customFieldFormFields).toHaveLength(initialLength + 1)
    expect(fixture.debugElement.nativeElement.textContent).toContain(
      customFields[1].name
    )
    const patchSpy = jest.spyOn(documentService, 'patch')
    component.save(true)
    expect(patchSpy.mock.lastCall[0].custom_fields).toHaveLength(2)
    expect(patchSpy.mock.lastCall[0].custom_fields[1]).toEqual({
      field: customFields[1].id,
      value: null,
    })
  })

  it('should support remove custom field, correctly send via post', () => {
    initNormally()
    const initialLength = doc.custom_fields.length
    expect(component.customFieldFormFields).toHaveLength(initialLength)
    component.removeField(doc.custom_fields[0])
    fixture.detectChanges()
    expect(component.document().custom_fields).toHaveLength(initialLength - 1)
    expect(component.customFieldFormFields).toHaveLength(initialLength - 1)
    expect(
      fixture.debugElement.query(By.css('form ul')).nativeElement.textContent
    ).not.toContain('Field 1')
    const patchSpy = jest.spyOn(documentService, 'patch')
    component.save(true)
    expect(patchSpy.mock.lastCall[0].custom_fields).toHaveLength(
      initialLength - 1
    )
  })

  it('should correctly determine changed fields', () => {
    initNormally()
    expect(component['getChangedFields']()).toEqual({
      id: doc.id,
    })
    component.documentForm.get('title').setValue('Foo Bar')
    component.documentForm.get('permissions_form').setValue({
      owner: 1,
      set_permissions: {
        view: {
          users: [2],
          groups: [],
        },
        change: {
          users: [3],
          groups: [],
        },
      },
    })
    component.documentForm.get('title').markAsDirty()
    component.documentForm.get('permissions_form').markAsDirty()
    expect(component['getChangedFields']()).toEqual({
      id: doc.id,
      title: 'Foo Bar',
      owner: 1,
      set_permissions: {
        view: {
          users: [2],
          groups: [],
        },
        change: {
          users: [3],
          groups: [],
        },
      },
    })
  })

  it('should restore changed fields and mark as dirty', () => {
    jest
      .spyOn(activatedRoute, 'paramMap', 'get')
      .mockReturnValue(of(convertToParamMap({ id: 3, section: 'details' })))
    jest.spyOn(documentService, 'get').mockReturnValueOnce(of(doc))
    const docWithChanges = Object.assign({}, doc)
    docWithChanges.__changedFields = ['title', 'tags', 'owner']
    jest
      .spyOn(openDocumentsService, 'getOpenDocument')
      .mockReturnValue(docWithChanges)
    fixture.detectChanges() // calls ngOnInit
    expect(component.documentForm.get('title').dirty).toBeTruthy()
    expect(component.documentForm.get('tags').dirty).toBeTruthy()
    expect(component.documentForm.get('permissions_form').dirty).toBeTruthy()
  })

  it('should show custom field errors', () => {
    initNormally()
    component.error.set({
      custom_fields: [
        {},
        {},
        { value: ['This field may not be null.'] },
        {},
        { non_field_errors: ['Enter a valid URL.'] },
      ],
    })
    expect(component.getCustomFieldError(2)).toEqual([
      'This field may not be null.',
    ])
    expect(component.getCustomFieldError(4)).toEqual(['Enter a valid URL.'])
  })

  it('should refresh custom fields when created', () => {
    initNormally()
    const refreshSpy = jest.spyOn(component, 'refreshCustomFields')
    fixture.debugElement
      .query(By.directive(CustomFieldsDropdownComponent))
      .triggerEventHandler('created')
    expect(refreshSpy).toHaveBeenCalled()
  })

  it('should disable Suggest while opening or switching documents', () => {
    settingsService.set(SETTINGS_KEYS.DOCUMENT_EDITING_AUTO_SUGGEST, false)
    const routeParams = new BehaviorSubject(
      convertToParamMap({ id: doc.id, section: 'details' })
    )
    const initialDocument = new Subject<Document>()
    const nextDocument = new Subject<Document>()
    jest.spyOn(activatedRoute, 'paramMap', 'get').mockReturnValue(routeParams)
    jest
      .spyOn(documentService, 'get')
      .mockReturnValueOnce(initialDocument)
      .mockReturnValueOnce(nextDocument)
    jest.spyOn(openDocumentsService, 'getOpenDocument').mockReturnValue(null)
    jest.spyOn(openDocumentsService, 'openDocument').mockReturnValue(of(true))

    const suggestDisabled = () => {
      fixture.detectChanges()
      const button: HTMLButtonElement = fixture.debugElement.query(
        By.css('button[aria-label="Suggest"]')
      ).nativeElement
      return button.disabled
    }

    expect(suggestDisabled()).toBe(true)
    initialDocument.next({ ...doc })
    expect(suggestDisabled()).toBe(false)

    const nextId = doc.id + 1
    routeParams.next(convertToParamMap({ id: nextId, section: 'details' }))
    expect(suggestDisabled()).toBe(true)
    nextDocument.next({ ...doc, id: nextId })
    expect(suggestDisabled()).toBe(false)
  })

  it('should get suggestions', () => {
    const suggestionsSpy = jest.spyOn(documentService, 'getSuggestions')
    const aiSuggestionsSpy = jest.spyOn(documentService, 'getAiSuggestions')
    suggestionsSpy.mockReturnValue(
      of({
        tags: [42, 43],
        suggested_tags: [],
        suggested_document_types: [],
        suggested_correspondents: [],
      })
    )
    initNormally()
    expect(suggestionsSpy).toHaveBeenCalled()
    expect(aiSuggestionsSpy).not.toHaveBeenCalled()
    expect(component.suggestions()).toEqual({
      tags: [42, 43],
      suggested_tags: [],
      suggested_document_types: [],
      suggested_correspondents: [],
    })
  })

  it('explains the source of AI suggestions only on older versions', () => {
    jest.spyOn(component, 'aiEnabled', 'get').mockReturnValue(true)
    initNormally()
    component.document().versions = docVersions
    component.suggestionSourceOverride.set(SuggestionSource.AI)
    const tooltip = () => {
      fixture.detectChanges()
      return fixture.debugElement
        .query(By.css('pngx-suggestions-dropdown button'))
        .injector.get(NgbTooltip)
    }
    component.selectedVersionId.set(12)
    expect(tooltip().disableTooltip).toBe(true)
    component.selectedVersionId.set(10)
    expect(tooltip().disableTooltip).toBe(false)
    expect(tooltip().ngbTooltip).toBe('AI suggestions use the latest version.')
    component.suggestionSourceOverride.set(SuggestionSource.ML)
    expect(tooltip().disableTooltip).toBe(true)
    component.fetchedSuggestionSources.set([SuggestionSource.AI])
    expect(tooltip().disableTooltip).toBe(false)
    component.selectedVersionId.set(12)
    expect(tooltip().disableTooltip).toBe(true)
  })

  it('should get AI suggestions when AI is enabled', () => {
    const getSetting = settingsService.get.bind(settingsService)
    jest
      .spyOn(settingsService, 'get')
      .mockImplementation((key) =>
        key === SETTINGS_KEYS.AI_ENABLED ? true : getSetting(key)
      )
    const suggestionsSpy = jest.spyOn(documentService, 'getSuggestions')
    const aiSuggestionsSpy = jest.spyOn(documentService, 'getAiSuggestions')
    aiSuggestionsSpy.mockReturnValue(
      of({
        tags: [42, 43],
        suggested_tags: [],
        suggested_document_types: [],
        suggested_correspondents: [],
      })
    )
    initNormally()
    expect(suggestionsSpy).not.toHaveBeenCalled()
    expect(aiSuggestionsSpy).toHaveBeenCalled()
    expect(component.suggestions()).toEqual({
      tags: [42, 43],
      suggested_tags: [],
      suggested_document_types: [],
      suggested_correspondents: [],
    })
  })

  it('should not automatically get suggestions if auto-suggest is disabled', () => {
    settingsService.set(SETTINGS_KEYS.DOCUMENT_EDITING_AUTO_SUGGEST, false)
    const suggestionsSpy = jest.spyOn(documentService, 'getSuggestions')
    suggestionsSpy.mockReturnValue(of({ tags: [42] }))
    initNormally()
    expect(suggestionsSpy).not.toHaveBeenCalled()

    // still available on demand
    component.getSuggestions()
    expect(suggestionsSpy).toHaveBeenCalled()
  })

  it('should not automatically get AI suggestions if auto-suggest is disabled', () => {
    settingsService.set(SETTINGS_KEYS.DOCUMENT_EDITING_AUTO_SUGGEST, false)
    const getSetting = settingsService.get.bind(settingsService)
    jest
      .spyOn(settingsService, 'get')
      .mockImplementation((key) =>
        key === SETTINGS_KEYS.AI_ENABLED ? true : getSetting(key)
      )
    const aiSuggestionsSpy = jest.spyOn(documentService, 'getAiSuggestions')
    aiSuggestionsSpy.mockReturnValue(of({ tags: [42] }))
    initNormally()
    expect(aiSuggestionsSpy).not.toHaveBeenCalled()

    component.getSuggestions()
    expect(aiSuggestionsSpy).toHaveBeenCalled()
  })

  it('should reset the suggestions loading state if the document changes mid-request', () => {
    const getSetting = settingsService.get.bind(settingsService)
    jest
      .spyOn(settingsService, 'get')
      .mockImplementation((key) =>
        key === SETTINGS_KEYS.AI_ENABLED ? true : getSetting(key)
      )
    const pending = new Subject<any>()
    jest
      .spyOn(documentService, 'getAiSuggestions')
      .mockReturnValue(pending.asObservable())
    initNormally()
    expect(component.suggestionsLoading()).toBeTruthy()

    // the in-flight request is cancelled, e.g. by a websocket-driven reload
    component.docChangeNotifier.next(component.documentId())

    expect(component.suggestionsLoading()).toBeFalsy()
  })

  it('should get and merge ML and AI suggestions when source is both', () => {
    settingsService.set(
      SETTINGS_KEYS.DOCUMENT_EDITING_SUGGESTION_SOURCE,
      SuggestionSource.Both
    )
    const getSetting = settingsService.get.bind(settingsService)
    jest
      .spyOn(settingsService, 'get')
      .mockImplementation((key) =>
        key === SETTINGS_KEYS.AI_ENABLED ? true : getSetting(key)
      )
    const suggestionsSpy = jest
      .spyOn(documentService, 'getSuggestions')
      .mockReturnValue(of({ tags: [42], dates: ['2024-01-01'] }))
    const aiSuggestionsSpy = jest
      .spyOn(documentService, 'getAiSuggestions')
      .mockReturnValue(
        of({ title: 'AI title', tags: [42, 43], suggested_tags: ['New'] })
      )
    initNormally()
    expect(suggestionsSpy).toHaveBeenCalled()
    expect(aiSuggestionsSpy).toHaveBeenCalled()
    expect(component.suggestions().title).toEqual('AI title')
    expect(component.suggestions().tags).toEqual([42, 43])
    expect(component.suggestions().suggested_tags).toEqual(['New'])
    expect(component.suggestions().dates).toEqual(['2024-01-01'])
  })

  it('should only fetch sources not yet fetched for the document', () => {
    settingsService.set(SETTINGS_KEYS.DOCUMENT_EDITING_AUTO_SUGGEST, false)
    settingsService.set(
      SETTINGS_KEYS.DOCUMENT_EDITING_SUGGESTION_SOURCE,
      SuggestionSource.ML
    )
    const getSetting = settingsService.get.bind(settingsService)
    jest
      .spyOn(settingsService, 'get')
      .mockImplementation((key) =>
        key === SETTINGS_KEYS.AI_ENABLED ? true : getSetting(key)
      )
    const suggestionsSpy = jest
      .spyOn(documentService, 'getSuggestions')
      .mockReturnValue(of({ tags: [42] }))
    const aiSuggestionsSpy = jest
      .spyOn(documentService, 'getAiSuggestions')
      .mockReturnValue(of({ tags: [43] }))
    initNormally()

    component.getSuggestions()
    expect(suggestionsSpy).toHaveBeenCalledTimes(1)
    expect(aiSuggestionsSpy).not.toHaveBeenCalled()

    component.getSuggestions(SuggestionSource.Both)
    expect(suggestionsSpy).toHaveBeenCalledTimes(1)
    expect(aiSuggestionsSpy).toHaveBeenCalledTimes(1)
    expect(component.suggestions().tags).toEqual([42, 43])

    component.getSuggestions(SuggestionSource.Both)
    expect(suggestionsSpy).toHaveBeenCalledTimes(1)
    expect(aiSuggestionsSpy).toHaveBeenCalledTimes(1)
  })

  it('should use the per-document source override and reset it on document change', () => {
    settingsService.set(SETTINGS_KEYS.DOCUMENT_EDITING_AUTO_SUGGEST, false)
    const getSetting = settingsService.get.bind(settingsService)
    jest
      .spyOn(settingsService, 'get')
      .mockImplementation((key) =>
        key === SETTINGS_KEYS.AI_ENABLED ? true : getSetting(key)
      )
    initNormally()
    expect(component.suggestionSource).toEqual(SuggestionSource.AI)
    component.suggestionSourceOverride.set(SuggestionSource.ML)
    expect(component.suggestionSource).toEqual(SuggestionSource.ML)

    jest
      .spyOn(documentService, 'get')
      .mockReturnValueOnce(of(Object.assign({}, doc)))
    ;(component as any).loadDocument(doc.id, true)
    expect(component.suggestionSourceOverride()).toBeNull()
    expect(component.fetchedSuggestionSources()).toEqual([])
  })

  it('should keep suggestions from one source if the other fails', () => {
    settingsService.set(
      SETTINGS_KEYS.DOCUMENT_EDITING_SUGGESTION_SOURCE,
      SuggestionSource.Both
    )
    const getSetting = settingsService.get.bind(settingsService)
    jest
      .spyOn(settingsService, 'get')
      .mockImplementation((key) =>
        key === SETTINGS_KEYS.AI_ENABLED ? true : getSetting(key)
      )
    const errorSpy = jest.spyOn(toastService, 'showError')
    jest
      .spyOn(documentService, 'getSuggestions')
      .mockReturnValue(of({ tags: [42] }))
    jest
      .spyOn(documentService, 'getAiSuggestions')
      .mockReturnValue(throwError(() => new Error('failed')))
    initNormally()
    expect(errorSpy).toHaveBeenCalled()
    expect(component.suggestions().tags).toEqual([42])
    expect(component.fetchedSuggestionSources()).toEqual([SuggestionSource.ML])
  })

  it('should show error if needed for get suggestions', () => {
    const suggestionsSpy = jest.spyOn(documentService, 'getSuggestions')
    const errorSpy = jest.spyOn(toastService, 'showError')
    suggestionsSpy.mockImplementationOnce(() =>
      throwError(() => new Error('failed to get suggestions'))
    )
    initNormally()
    expect(suggestionsSpy).toHaveBeenCalled()
    expect(errorSpy).toHaveBeenCalled()
  })

  it('should show incoming update modal when open local draft is older than backend on init', () => {
    let openModal: NgbModalRef
    modalService.activeInstances.subscribe((modals) => (openModal = modals[0]))
    const modalSpy = jest.spyOn(modalService, 'open')
    const openDoc = Object.assign({}, doc, {
      __changedFields: ['title'],
    })
    // simulate a document being modified elsewhere and db updated
    const remoteDoc = Object.assign({}, doc, {
      modified: new Date(new Date(doc.modified).getTime() + 1000).toISOString(),
    })
    jest
      .spyOn(activatedRoute, 'paramMap', 'get')
      .mockReturnValue(of(convertToParamMap({ id: 3, section: 'details' })))
    jest.spyOn(documentService, 'get').mockReturnValueOnce(of(remoteDoc))
    jest.spyOn(openDocumentsService, 'getOpenDocument').mockReturnValue(openDoc)
    jest.spyOn(customFieldsService, 'listAll').mockReturnValue(
      of({
        count: customFields.length,
        all: customFields.map((f) => f.id),
        results: customFields,
      })
    )
    fixture.detectChanges() // calls ngOnInit
    expect(modalSpy).toHaveBeenCalledWith(ConfirmDialogComponent, {
      backdrop: 'static',
    })
    const confirmDialog = openModal.componentInstance as ConfirmDialogComponent
    expect(confirmDialog.messageBold).toContain('Document was updated at')
  })

  it('should react to websocket document updated notifications', () => {
    initNormally()
    const updateMessage = {
      document_id: component.documentId(),
      modified: '2026-02-17T00:00:00Z',
      owner_id: 1,
    }
    const handleSpy = jest
      .spyOn(component as any, 'handleIncomingDocumentUpdated')
      .mockImplementation(() => {})
    const websocketStatusService = TestBed.inject(WebsocketStatusService)

    websocketStatusService.handleDocumentUpdated(updateMessage)

    expect(handleSpy).toHaveBeenCalledWith(updateMessage)
  })

  it('should queue incoming update while network is active and flush after', () => {
    initNormally()
    const loadSpy = jest.spyOn(component as any, 'loadDocument')
    const toastSpy = jest.spyOn(toastService, 'showInfo')

    component.networkActive.set(true)
    ;(component as any).handleIncomingDocumentUpdated({
      document_id: component.documentId(),
      modified: '2026-02-17T00:00:00Z',
    })

    expect(loadSpy).not.toHaveBeenCalled()

    component.networkActive.set(false)
    ;(component as any).flushPendingIncomingUpdate()

    expect(loadSpy).toHaveBeenCalledWith(component.documentId(), true)
    expect(toastSpy).toHaveBeenCalledWith(
      'Document reloaded with latest changes.'
    )
  })

  it('should ignore queued incoming update matching local save modified', () => {
    initNormally()
    const loadSpy = jest.spyOn(component as any, 'loadDocument')
    const toastSpy = jest.spyOn(toastService, 'showInfo')

    component.networkActive.set(true)
    ;(component as any).lastLocalSaveModified = '2026-02-17T00:00:00+00:00'
    ;(component as any).handleIncomingDocumentUpdated({
      document_id: component.documentId(),
      modified: '2026-02-17T00:00:00+00:00',
    })

    component.networkActive.set(false)
    ;(component as any).flushPendingIncomingUpdate()

    expect(loadSpy).not.toHaveBeenCalled()
    expect(toastSpy).not.toHaveBeenCalled()
  })

  it('should clear pdf source if preview URL is empty', () => {
    component.pdfSource.set('/preview')
    component.pdfPassword.set('secret')
    component.previewUrl.set(null)
    ;(component as any).updatePdfSource()

    expect(component.pdfSource()).toBeNull()
    expect(component.pdfPassword()).toBeUndefined()
  })

  it('should close incoming update modal if one is open', () => {
    const modalRef = { close: jest.fn() } as unknown as NgbModalRef
    ;(component as any).incomingUpdateModal = modalRef
    ;(component as any).closeIncomingUpdateModal()

    expect(modalRef.close).toHaveBeenCalled()
    expect((component as any).incomingUpdateModal).toBeNull()
  })

  it('should reload remote version when incoming update modal is confirmed', async () => {
    let openModal: NgbModalRef
    modalService.activeInstances.subscribe((modals) => (openModal = modals[0]))
    const reloadSpy = jest
      .spyOn(component as any, 'reloadRemoteVersion')
      .mockImplementation(() => {})

    ;(component as any).showIncomingUpdateModal('2026-02-17T00:00:00Z')

    const dialog = openModal.componentInstance as ConfirmDialogComponent
    dialog.confirmClicked.next()
    await openModal.result

    expect(dialog.buttonsEnabled()).toBe(false)
    expect(reloadSpy).toHaveBeenCalled()
    expect((component as any).incomingUpdateModal).toBeNull()
  })

  it('should overwrite open document state when loading remote version with force', () => {
    const openDoc = Object.assign({}, doc, {
      title: 'Locally edited title',
      __changedFields: ['title'],
    })
    const remoteDoc = Object.assign({}, doc, {
      title: 'Remote title',
      modified: '2026-02-17T00:00:00Z',
    })
    jest.spyOn(documentService, 'get').mockReturnValue(of(remoteDoc))
    jest.spyOn(documentService, 'getMetadata').mockReturnValue(
      of({
        has_archive_version: false,
        original_mime_type: 'application/pdf',
      })
    )
    jest.spyOn(documentService, 'getSuggestions').mockReturnValue(
      of({
        suggested_tags: [],
        suggested_document_types: [],
        suggested_correspondents: [],
      })
    )
    jest.spyOn(openDocumentsService, 'getOpenDocument').mockReturnValue(openDoc)
    const setDirtySpy = jest.spyOn(openDocumentsService, 'setDirty')
    const saveSpy = jest.spyOn(openDocumentsService, 'save')

    ;(component as any).loadDocument(doc.id, true)

    expect(openDoc.title).toEqual('Remote title')
    expect(openDoc.__changedFields).toEqual([])
    expect(setDirtySpy).toHaveBeenCalledWith(openDoc, false)
    expect(saveSpy).toHaveBeenCalled()
    expect(component.previewRevision()).toBe(1)
  })

  it('should ignore incoming update for a different document id', () => {
    initNormally()
    const loadSpy = jest.spyOn(component as any, 'loadDocument')

    ;(component as any).handleIncomingDocumentUpdated({
      document_id: component.documentId() + 1,
      modified: '2026-02-17T00:00:00Z',
    })

    expect(loadSpy).not.toHaveBeenCalled()
  })

  it('should show incoming update modal when local document has unsaved edits', () => {
    initNormally()
    jest.spyOn(openDocumentsService, 'isDirty').mockReturnValue(true)
    const modalSpy = jest
      .spyOn(component as any, 'showIncomingUpdateModal')
      .mockImplementation(() => {})

    ;(component as any).handleIncomingDocumentUpdated({
      document_id: component.documentId(),
      modified: '2026-02-17T00:00:00Z',
    })

    expect(modalSpy).toHaveBeenCalledWith('2026-02-17T00:00:00Z')
  })

  it('should reload current document and show toast when reloading remote version', () => {
    component.documentId.set(doc.id)
    const closeModalSpy = jest
      .spyOn(component as any, 'closeIncomingUpdateModal')
      .mockImplementation(() => {})
    const loadSpy = jest
      .spyOn(component as any, 'loadDocument')
      .mockImplementation(() => {})
    const notifySpy = jest.spyOn(component.docChangeNotifier, 'next')
    const toastSpy = jest.spyOn(toastService, 'showInfo')

    ;(component as any).reloadRemoteVersion()

    expect(closeModalSpy).toHaveBeenCalled()
    expect(notifySpy).toHaveBeenCalledWith(doc.id)
    expect(loadSpy).toHaveBeenCalledWith(doc.id, true)
    expect(toastSpy).toHaveBeenCalledWith('Document reloaded.')
  })

  it('should queue a chosen zone OCR template on the selected version', () => {
    component.documentId.set(doc.id)
    component.document.set({ ...doc, versions: docVersions })
    component.selectedVersionId.set(10)
    jest
      .spyOn(documentService, 'runZoneOcr')
      .mockReturnValue(of({ result: 'OK', task_id: 'zone-ocr-task' }))
    const loadSpy = jest
      .spyOn(component as any, 'loadDocument')
      .mockImplementation(() => {})
    const notifySpy = jest.spyOn(component.docChangeNotifier, 'next')
    const queued = jest.spyOn(
      TestBed.inject(TaskNotificationService),
      'showQueued'
    )
    const modalSpy = jest.spyOn(modalService, 'open')

    component.runZoneOcrWithOptions()
    const dialog = modalSpy.mock.results[0].value.componentInstance
    expect(dialog.message).toBe(
      'Fields filled by the template will be overwritten.'
    )
    dialog.template = 3
    dialog.confirmClicked.emit()

    expect(documentService.runZoneOcr).toHaveBeenCalledWith(doc.id, 3, 10)
    expect(queued).toHaveBeenCalledWith('zone-ocr-task', 'Zone OCR queued.', {
      content: 'Zone OCR completed.',
    })
    expect(notifySpy).not.toHaveBeenCalled()
    expect(loadSpy).not.toHaveBeenCalled()
    expect(component.zoneOcrRunning()).toBe(false)
    expect(component.networkActive()).toBe(false)
  })

  it('should queue matching templates on the latest version without a dialog', () => {
    component.documentId.set(doc.id)
    component.document.set({ ...doc, versions: docVersions })
    component.selectedVersionId.set(12)
    jest.spyOn(component as any, 'loadDocument').mockImplementation(() => {})
    const runSpy = jest.spyOn(documentService, 'runZoneOcr')
    const queued = jest.spyOn(
      TestBed.inject(TaskNotificationService),
      'showQueued'
    )
    const modalSpy = jest.spyOn(modalService, 'open')

    runSpy.mockReturnValueOnce(
      of({ result: 'OK', task_id: 'matching-zone-ocr' })
    )
    component.runZoneOcr()
    expect(modalSpy).not.toHaveBeenCalled()
    expect(runSpy).toHaveBeenCalledWith(doc.id, null, null)
    expect(queued).toHaveBeenCalledWith(
      'matching-zone-ocr',
      'Zone OCR queued.',
      { content: 'Zone OCR completed.' }
    )
    expect(component.zoneOcrRunning()).toBe(false)
    expect(component.networkActive()).toBe(false)
  })

  it('should discard confirmed local edits after OCR is queued', () => {
    component.documentId.set(doc.id)
    component.document.set({ ...doc, __changedFields: ['title'] })
    component.documentForm.patchValue({ title: 'Unsaved title' })
    jest
      .spyOn(documentService, 'runZoneOcr')
      .mockReturnValue(of({ result: 'OK', task_id: 'zone-ocr-task' }))
    const modalSpy = jest.spyOn(modalService, 'open')
    const load = jest
      .spyOn(component as any, 'loadDocument')
      .mockImplementation(() => {})
    component.runZoneOcr()
    modalSpy.mock.results[0].value.componentInstance.confirm()
    expect(load).toHaveBeenCalledWith(doc.id, true, expect.any(Function))
    load.mock.calls[0][2]()
    expect(component.zoneOcrRunning()).toBe(false)
    expect(component.networkActive()).toBe(false)
  })

  it('should handle task completion before the queue response', () => {
    jest.useFakeTimers()
    component.documentId.set(doc.id)
    component.document.set({ ...doc, __changedFields: [] })
    const pending = new Subject<any>()
    jest.spyOn(documentService, 'runZoneOcr').mockReturnValue(pending)
    const notifications = TestBed.inject(TaskNotificationService)
    const toast = jest.spyOn(toastService, 'show')
    component.runZoneOcr()
    notifications.complete({
      task_id: 'fast-zone-ocr',
      operation: 'run_zone_ocr',
      status: PaperlessTaskStatus.Success,
    })
    pending.next({ result: 'OK', task_id: 'fast-zone-ocr' })
    expect(toast).toHaveBeenLastCalledWith(
      expect.objectContaining({
        id: 'task-fast-zone-ocr',
        content: 'Zone OCR completed.',
      })
    )
    expect(component.networkActive()).toBe(false)
    pending.complete()
  })

  it('should refresh queued OCR changes through document update events', () => {
    initNormally()
    jest
      .spyOn(documentService, 'runZoneOcr')
      .mockReturnValue(of({ result: 'OK', task_id: 'zone-ocr-task' }))
    const load = jest
      .spyOn(component as any, 'loadDocument')
      .mockImplementation(() => {})
    component.runZoneOcr()
    expect(load).not.toHaveBeenCalled()
    expect(component.networkActive()).toBe(false)

    TestBed.inject(WebsocketStatusService).onDocumentUpdated().next({
      document_id: doc.id,
      modified: '2026-02-17T00:00:00Z',
    })
    expect(load).toHaveBeenCalledWith(doc.id, true)
  })

  it('should protect edits made after OCR was queued from its document update', () => {
    initNormally()
    jest
      .spyOn(documentService, 'runZoneOcr')
      .mockReturnValue(of({ result: 'OK', task_id: 'zone-ocr-task' }))
    component.runZoneOcr()
    component.documentForm.patchValue({ title: 'New local edit' })
    jest.spyOn(openDocumentsService, 'isDirty').mockReturnValue(true)
    const conflict = jest
      .spyOn(component as any, 'showIncomingUpdateModal')
      .mockImplementation(() => {})
    const load = jest
      .spyOn(component as any, 'loadDocument')
      .mockImplementation(() => {})
    TestBed.inject(WebsocketStatusService).onDocumentUpdated().next({
      document_id: doc.id,
      modified: '2026-02-17T00:00:00Z',
    })
    expect(conflict).toHaveBeenCalled()
    expect(load).not.toHaveBeenCalled()
    expect(component.documentForm.get('title').value).toBe('New local edit')
  })

  it('should confirm before running zone OCR over unsaved changes', () => {
    component.documentId.set(doc.id)
    component.document.set({ ...doc, __changedFields: ['title'] })
    component.documentForm.patchValue({ title: 'Unsaved title' })
    const runSpy = jest.spyOn(documentService, 'runZoneOcr')
    const modalSpy = jest.spyOn(modalService, 'open')

    component.runZoneOcr()

    const modal = modalSpy.mock.results[0].value
    expect(modal.componentInstance.message).toBe(
      'Running Zone OCR will discard them.'
    )
    expect(runSpy).not.toHaveBeenCalled()
    modal.componentInstance.cancel()
    expect(runSpy).not.toHaveBeenCalled()
    expect(component.documentForm.get('title').value).toBe('Unsaved title')
    expect(component.zoneOcrRunning()).toBe(false)
  })

  it('should warn about unsaved changes in the zone OCR options dialog', () => {
    component.documentId.set(doc.id)
    component.document.set({ ...doc, __changedFields: ['title'] })
    const runSpy = jest.spyOn(documentService, 'runZoneOcr')
    const modalSpy = jest.spyOn(modalService, 'open')

    component.runZoneOcrWithOptions()

    const dialog = modalSpy.mock.results[0].value.componentInstance
    expect(dialog.message).toBe('Running Zone OCR will discard them.')
    expect(dialog.btnClass).toBe('btn-warning')
    dialog.cancel()
    expect(runSpy).not.toHaveBeenCalled()
    component.networkActive.set(true)
    component.runZoneOcrWithOptions()
    expect(modalSpy).toHaveBeenCalledTimes(1)
  })

  it('should not allow saving or a second zone OCR request while queueing', () => {
    component.documentId.set(doc.id)
    component.document.set({
      ...doc,
      versions: docVersions,
      __changedFields: ['title'],
    })
    component.selectedVersionId.set(doc.id)
    const pending = new Subject<any>()
    const runSpy = jest
      .spyOn(documentService, 'runZoneOcr')
      .mockReturnValue(pending)
    const modalSpy = jest.spyOn(modalService, 'open')

    component.runZoneOcr()
    modalSpy.mock.results[0].value.componentInstance.confirmClicked.emit()

    expect(runSpy).toHaveBeenCalledWith(doc.id, null, doc.id)
    expect(component.zoneOcrRunning()).toBe(true)
    expect(component.networkActive()).toBe(true)
    const saveSpy = jest.spyOn(documentService, 'patch')
    component.save()
    expect(saveSpy).not.toHaveBeenCalled()
    component.runZoneOcr()
    expect(modalSpy).toHaveBeenCalledTimes(1)
    expect(runSpy).toHaveBeenCalledTimes(1)
    pending.error(new Error('failed'))
    expect(component.zoneOcrRunning()).toBe(false)
    expect(component.networkActive()).toBe(false)
    expect(component.document().__changedFields).toEqual(['title'])
  })

  it('should not reload after zone OCR if another document is open', () => {
    component.documentId.set(doc.id)
    component.document.set({ ...doc, __changedFields: [] })
    const pending = new Subject<any>()
    jest.spyOn(documentService, 'runZoneOcr').mockReturnValue(pending)
    const loadSpy = jest.spyOn(component as any, 'loadDocument')

    component.runZoneOcr()
    component.documentId.set(99)
    pending.next({ result: 'OK', task_id: 'zone-ocr-task' })

    expect(loadSpy).not.toHaveBeenCalled()
    expect(component.zoneOcrRunning()).toBe(false)
    pending.complete()
  })

  it('should keep unsaved changes when zone OCR is skipped', () => {
    component.documentId.set(doc.id)
    component.document.set({ ...doc, __changedFields: ['title'] })
    component.documentForm.patchValue({ title: 'Unsaved title' })
    const modalSpy = jest.spyOn(modalService, 'open')
    jest
      .spyOn(documentService, 'runZoneOcr')
      .mockReturnValue(of({ result: 'skipped', reason: 'no_template' }))
    const loadSpy = jest.spyOn(component as any, 'loadDocument')
    const infoSpy = jest.spyOn(toastService, 'showInfo')

    component.runZoneOcr()
    modalSpy.mock.results[0].value.componentInstance.confirm()

    expect(loadSpy).not.toHaveBeenCalled()
    expect(component.documentForm.get('title').value).toBe('Unsaved title')
    expect(component.zoneOcrRunning()).toBe(false)
    expect(component.networkActive()).toBe(false)
    expect(infoSpy).toHaveBeenCalledWith(
      expect.stringContaining('No OCR template applies to this document.'),
      10000
    )
  })

  it('should show an error when zone OCR fails', () => {
    component.document.set(doc)
    jest
      .spyOn(documentService, 'runZoneOcr')
      .mockReturnValue(throwError(() => new Error('nope')))
    const loadSpy = jest.spyOn(component as any, 'loadDocument')
    const errorSpy = jest.spyOn(toastService, 'showError')

    component.runZoneOcr()

    expect(errorSpy).toHaveBeenCalledWith(
      'Error running zone OCR.',
      expect.any(Error)
    )
    expect(loadSpy).not.toHaveBeenCalled()
    expect(component.zoneOcrRunning()).toBe(false)
    expect(component.networkActive()).toBe(false)
  })

  it('should change preview element by render type', () => {
    initNormally()
    component.document.update((document) => ({
      ...document,
      archived_file_name: 'file.pdf',
    }))
    fixture.detectChanges()
    expect(component.archiveContentRenderType).toEqual(
      component.ContentRenderType.PDF
    )
    expect(
      fixture.debugElement.query(By.css('pdf-viewer-container'))
    ).not.toBeUndefined()

    component.document.update((document) => ({
      ...document,
      archived_file_name: undefined,
      mime_type: 'text/plain',
    }))
    fixture.detectChanges()
    expect(component.archiveContentRenderType).toEqual(
      component.ContentRenderType.Text
    )
    expect(
      fixture.debugElement.query(By.css('div.preview-sticky'))
    ).not.toBeUndefined()

    component.document.update((document) => ({
      ...document,
      mime_type: 'image/jpeg',
    }))
    fixture.detectChanges()
    expect(component.archiveContentRenderType).toEqual(
      component.ContentRenderType.Image
    )
    expect(
      fixture.debugElement.query(By.css('.preview-sticky img'))
    ).not.toBeUndefined()
    component.document.update((document) => ({
      ...document,
      mime_type:
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    }))
    fixture.detectChanges()
    expect(component.archiveContentRenderType).toEqual(
      component.ContentRenderType.Other
    )
    expect(
      fixture.debugElement.query(By.css('object.preview-sticky'))
    ).not.toBeUndefined()
  })

  it('should support pdf editor, handle error', () => {
    jest.useFakeTimers()
    let modal: NgbModalRef
    modalService.activeInstances.subscribe((m) => (modal = m[0]))
    const closeSpy = jest.spyOn(openDocumentsService, 'closeDocument')
    const errorSpy = jest.spyOn(toastService, 'showError')
    const queuedToastSpy = jest.spyOn(toastService, 'show')
    initNormally()
    component.selectedVersionId.set(10)
    component.editPdf()
    expect(modal).not.toBeUndefined()
    modal.componentInstance.documentID.set(doc.id)
    expect(modal.componentInstance.versionID()).toBe(10)
    modal.componentInstance.pages = [{ page: 1, rotate: 0, splitAfter: false }]
    modal.componentInstance.confirm()
    let req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/edit_pdf/`
    )
    expect(req.request.body).toEqual({
      documents: [10],
      operations: [{ page: 1, rotate: 0, doc: 0 }],
      delete_original: false,
      update_document: false,
      include_metadata: true,
      source_mode: 'explicit_selection',
      from_webui: true,
    })
    req.error(new ErrorEvent('failed'))
    expect(errorSpy).toHaveBeenCalled()

    component.editPdf()
    modal.componentInstance.documentID.set(doc.id)
    modal.componentInstance.pages = [{ page: 1, rotate: 0, splitAfter: true }]
    modal.componentInstance.deleteOriginal = true
    modal.componentInstance.confirm()
    req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/edit_pdf/`
    )
    req.flush({ result: 'OK', task_id: 'edit-pdf-1' })
    jest.advanceTimersByTime(400)
    expect(closeSpy).not.toHaveBeenCalled()
    expect(queuedToastSpy).toHaveBeenCalledWith(
      expect.objectContaining({ content: 'PDF edit queued.' })
    )
    jest.useRealTimers()
  })

  it('should support removing password protection from pdfs', () => {
    jest.useFakeTimers()
    let modal: NgbModalRef
    modalService.activeInstances.subscribe((m) => (modal = m[0]))
    const closeSpy = jest.spyOn(openDocumentsService, 'closeDocument')
    const queuedToastSpy = jest.spyOn(toastService, 'show')
    initNormally()
    component.selectedVersionId.set(10)
    component.password = 'secret'
    component.removePassword()
    const dialog =
      modal.componentInstance as PasswordRemovalConfirmDialogComponent
    dialog.updateDocument = false
    dialog.includeMetadata = false
    dialog.deleteOriginal = true
    dialog.confirm()
    const req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/remove_password/`
    )
    expect(req.request.body).toEqual({
      documents: [10],
      password: 'secret',
      update_document: false,
      include_metadata: false,
      delete_original: true,
      source_mode: 'explicit_selection',
      from_webui: true,
    })
    req.flush({ result: 'OK', task_id: 'remove-password-1' })
    jest.advanceTimersByTime(400)
    expect(closeSpy).not.toHaveBeenCalled()
    expect(queuedToastSpy).toHaveBeenCalledWith(
      expect.objectContaining({ content: 'Password removal queued.' })
    )
    jest.useRealTimers()
  })

  it('should require the current password before removing it', () => {
    initNormally()
    const errorSpy = jest.spyOn(toastService, 'showError')
    component.requiresPassword = true
    component.password = ''

    component.removePassword()

    expect(errorSpy).toHaveBeenCalled()
    httpTestingController.expectNone(
      `${environment.apiBaseUrl}documents/remove_password/`
    )
  })

  it('should handle failures when removing password protection', () => {
    let modal: NgbModalRef
    modalService.activeInstances.subscribe((m) => (modal = m[0]))
    initNormally()
    const errorSpy = jest.spyOn(toastService, 'showError')
    component.password = 'secret'

    component.removePassword()
    const dialog =
      modal.componentInstance as PasswordRemovalConfirmDialogComponent
    dialog.confirm()
    const req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/remove_password/`
    )
    req.error(new ErrorEvent('failed'))

    expect(errorSpy).toHaveBeenCalled()
    expect(component.networkActive()).toBe(false)
    expect(dialog.buttonsEnabled()).toBe(true)
  })

  it('should refresh the document when removing password in update mode', () => {
    let modal: NgbModalRef
    modalService.activeInstances.subscribe((m) => (modal = m[0]))
    const refreshSpy = jest.spyOn(openDocumentsService, 'refreshDocument')
    initNormally()
    component.password = 'secret'

    component.removePassword()
    const dialog =
      modal.componentInstance as PasswordRemovalConfirmDialogComponent
    dialog.confirm()
    const req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/remove_password/`
    )
    req.flush({ result: 'OK', task_id: 'remove-password-2' })

    expect(refreshSpy).not.toHaveBeenCalled()
  })

  it('should support keyboard shortcuts', () => {
    initNormally()

    const hasNextSpy = jest.spyOn(component, 'hasNext').mockReturnValue(true)
    const nextSpy = jest.spyOn(component, 'nextDoc')
    document.dispatchEvent(
      new KeyboardEvent('keydown', { key: 'arrowright', ctrlKey: true })
    )
    expect(nextSpy).toHaveBeenCalled()

    jest.spyOn(component, 'hasPrevious').mockReturnValue(true)
    const prevSpy = jest.spyOn(component, 'previousDoc')
    document.dispatchEvent(
      new KeyboardEvent('keydown', { key: 'arrowleft', ctrlKey: true })
    )
    expect(prevSpy).toHaveBeenCalled()

    const isDirtySpy = jest
      .spyOn(openDocumentsService, 'isDirty')
      .mockReturnValue(true)
    const saveSpy = jest.spyOn(component, 'save')
    document.dispatchEvent(
      new KeyboardEvent('keydown', { key: 's', ctrlKey: true })
    )
    expect(saveSpy).toHaveBeenCalled()

    hasNextSpy.mockReturnValue(true)
    const saveNextSpy = jest.spyOn(component, 'saveEditNext')
    document.dispatchEvent(
      new KeyboardEvent('keydown', { key: 's', ctrlKey: true, shiftKey: true })
    )
    expect(saveNextSpy).toHaveBeenCalled()

    saveSpy.mockClear()
    saveNextSpy.mockClear()
    isDirtySpy.mockReturnValue(true)
    hasNextSpy.mockReturnValue(false)
    document.dispatchEvent(
      new KeyboardEvent('keydown', { key: 's', ctrlKey: true, shiftKey: true })
    )
    expect(saveNextSpy).not.toHaveBeenCalled()
    expect(saveSpy).toHaveBeenCalledWith(true)

    const closeSpy = jest.spyOn(component, 'close')
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'escape' }))
    expect(closeSpy).toHaveBeenCalled()
  })

  it('selectVersion should update preview and handle preview failures', () => {
    const previewSpy = jest.spyOn(documentService, 'getPreviewUrl')
    initNormally()

    jest
      .spyOn(documentService, 'getMetadata')
      .mockReturnValue(
        of({ has_archive_version: false, original_mime_type: 'text/plain' })
      )
    previewSpy.mockReturnValueOnce('preview-version')
    jest.spyOn(documentService, 'getThumbUrl').mockReturnValue('thumb-version')
    jest
      .spyOn(documentService, 'get')
      .mockReturnValue(of({ content: 'version-content' } as Document))

    component.selectVersion(10)
    httpTestingController.expectOne('preview-version').flush('version text')

    expect(component.previewUrl()).toBe('preview-version')
    expect(component.thumbUrl()).toBe('thumb-version')
    expect(component.previewText()).toBe('version text')
    expect(component.documentForm.get('content').value).toBe('version-content')
    expect(component.pdfSource()).toBe('preview-version')
    expect(component.pdfPassword()).toBeUndefined()

    previewSpy.mockReturnValueOnce('preview-error')
    component.selectVersion(11)
    httpTestingController
      .expectOne('preview-error')
      .error(new ErrorEvent('fail'))

    expect(component.previewText()).toContain(
      'An error occurred loading content'
    )
  })

  it('selectVersion should show toast if version content retrieval fails', () => {
    initNormally()

    jest.spyOn(documentService, 'getPreviewUrl').mockReturnValue('preview-ok')
    jest.spyOn(documentService, 'getThumbUrl').mockReturnValue('thumb-ok')
    jest
      .spyOn(documentService, 'getMetadata')
      .mockReturnValue(of({ has_archive_version: true } as any))
    const contentError = new Error('content failed')
    jest
      .spyOn(documentService, 'get')
      .mockReturnValue(throwError(() => contentError))
    const toastSpy = jest.spyOn(toastService, 'showError')

    component.selectVersion(10)
    httpTestingController.expectNone('preview-ok')

    expect(toastSpy).toHaveBeenCalledWith(
      'Error retrieving version content',
      contentError
    )
  })

  it('onVersionSelected should delegate to selectVersion', () => {
    const selectVersionSpy = jest
      .spyOn(component, 'selectVersion')
      .mockImplementation(() => {})

    component.onVersionSelected(42)

    expect(selectVersionSpy).toHaveBeenCalledWith(42)
  })

  it('onVersionsUpdated should sync open document versions and save', () => {
    component.documentId.set(doc.id)
    component.document.set({ ...doc, versions: [] } as Document)
    const updatedVersions = [
      { id: 10, is_root: false },
      { id: doc.id, is_root: true },
    ] as any
    const openDoc = { ...doc, versions: [] } as Document
    jest.spyOn(openDocumentsService, 'getOpenDocument').mockReturnValue(openDoc)
    const saveSpy = jest.spyOn(openDocumentsService, 'save')

    component.onVersionsUpdated(updatedVersions)

    expect(component.document().versions).toEqual(updatedVersions)
    expect(openDoc.versions).toEqual(updatedVersions)
    expect(saveSpy).toHaveBeenCalled()
  })

  it('selectVersion should use the version content as the baseline and ignore stale responses', () => {
    initNormally()
    const version10Content = new Subject<Document>()
    jest
      .spyOn(documentService, 'get')
      .mockReturnValueOnce(version10Content)
      .mockReturnValueOnce(of({ content: 'version 12 content' } as Document))
    const version10Metadata = new Subject<DocumentMetadata>()
    jest
      .spyOn(documentService, 'getMetadata')
      .mockReturnValueOnce(version10Metadata)
      .mockReturnValueOnce(of({ lang: 'de' }))

    component.selectVersion(10)
    component.selectVersion(12)
    version10Content.next({ content: 'version 10 content' } as Document)
    version10Metadata.next({ lang: 'en', original_mime_type: 'text/plain' })

    expect(component.documentForm.get('content').value).toEqual(
      'version 12 content'
    )
    expect(component.store.value.content).toEqual('version 12 content')
    expect(component.metadata().lang).toEqual('de')
    httpTestingController.expectNone(component.previewUrl())
    httpTestingController.expectNone(
      documentService.getPreviewUrl(doc.id, false, 10)
    )
  })

  it('should confirm before discarding unsaved content edits when switching versions', () => {
    initNormally()
    component.document().versions = docVersions
    jest
      .spyOn(documentService, 'get')
      .mockImplementation((id, versionID) =>
        of({ content: `version ${versionID} content` } as Document)
      )
    let openModal: NgbModalRef
    modalService.activeInstances.subscribe((modals) => (openModal = modals[0]))
    const modalSpy = jest.spyOn(modalService, 'open')

    // shared fields carry over between versions, so no confirmation
    component.documentForm.get('title').setValue('Edited title')
    component.documentForm.get('title').markAsDirty()
    component.documentForm.get('content').markAsDirty()
    component.onVersionSelected(12)
    expect(modalSpy).not.toHaveBeenCalled()
    expect(component.selectedVersionId()).toEqual(12)

    component.documentForm.get('content').setValue('edited content')
    component.documentForm.get('content').markAsDirty()
    component.onVersionSelected(12) // already selected, nothing to do
    expect(modalSpy).not.toHaveBeenCalled()
    component.onVersionSelected(10)
    expect(modalSpy).toHaveBeenCalledWith(
      ConfirmDialogComponent,
      expect.anything()
    )
    openModal.componentInstance.cancel()
    expect(component.selectedVersionId()).toEqual(12)
    expect(component.documentForm.get('content').value).toEqual(
      'edited content'
    )

    component.onVersionSelected(10)
    openModal.componentInstance.confirmClicked.emit()
    expect(component.selectedVersionId()).toEqual(10)
    expect(component.documentForm.get('content').value).toEqual(
      'version 10 content'
    )
    expect(component.documentForm.get('content').dirty).toBeFalsy()
    expect(component.documentForm.get('title').value).toEqual('Edited title')
  })

  it('should save unsaved content edits to the current version before switching, and stay if that fails', () => {
    initNormally()
    component.document().versions = docVersions
    component.selectedVersionId.set(12)
    jest
      .spyOn(documentService, 'get')
      .mockReturnValue(of({ content: 'version 10 content' } as Document))
    const savedDoc = new Subject<Document>()
    const patchSpy = jest
      .spyOn(documentService, 'patch')
      .mockReturnValueOnce(throwError(() => new Error('failed to save')))
      .mockReturnValueOnce(savedDoc)
    const modalSpy = jest.spyOn(modalService, 'open')
    component.documentForm.get('content').setValue('edited content')
    component.documentForm.get('content').markAsDirty()

    component.onVersionSelected(10)
    let modal: NgbModalRef = modalSpy.mock.results[0].value
    const closeSpy = jest.spyOn(modal, 'close')
    modal.componentInstance.alternativeClicked.emit()
    expect(closeSpy).toHaveBeenCalled()
    expect(component.selectedVersionId()).toEqual(12)
    expect(component.documentForm.get('content').value).toEqual(
      'edited content'
    )

    component.onVersionSelected(10)
    modal = modalSpy.mock.results[1].value
    modal.componentInstance.alternativeClicked.emit()
    expect(patchSpy).toHaveBeenLastCalledWith(
      expect.objectContaining({ content: 'edited content' }),
      12
    )
    component.onVersionSelected(doc.id) // ignored while saving
    expect(modalSpy).toHaveBeenCalledTimes(2)
    savedDoc.next(doc)
    expect(component.selectedVersionId()).toEqual(10)
    expect(component.documentForm.get('content').value).toEqual(
      'version 10 content'
    )
  })

  it('should switch without confirmation when the selected version was deleted, even while saving', () => {
    initNormally()
    component.document().versions = docVersions
    component.selectedVersionId.set(10)
    jest
      .spyOn(documentService, 'get')
      .mockReturnValue(of({ content: 'version 12 content' } as Document))
    const modalSpy = jest.spyOn(modalService, 'open')
    component.documentForm.get('content').setValue('edited content')
    component.documentForm.get('content').markAsDirty()
    component.networkActive.set(true)

    // the version dropdown emits this after deleting the selected version
    component.onVersionsUpdated(docVersions.filter((v) => v.id !== 10))
    component.onVersionSelected(12)

    expect(modalSpy).not.toHaveBeenCalled()
    expect(component.selectedVersionId()).toEqual(12)
    expect(component.documentForm.get('content').value).toEqual(
      'version 12 content'
    )
  })

  it('should restore the selected version and its unsaved content when returning to a document', () => {
    initNormally()
    const openDoc = component.document()
    openDoc.versions = docVersions
    jest.spyOn(openDocumentsService, 'getOpenDocument').mockReturnValue(openDoc)
    jest
      .spyOn(documentService, 'get')
      .mockImplementation((id, versionID) =>
        of(
          (versionID
            ? { content: `version ${versionID} content` }
            : { ...doc, versions: docVersions }) as Document
        )
      )
    component.selectVersion(10)
    // an edit that happens to match the latest version's content
    component.documentForm.get('content').setValue(doc.content)
    openDoc.__changedFields = ['content']

    component['loadDocument'](doc.id)

    expect(component.selectedVersionId()).toEqual(10)
    expect(component.documentForm.get('content').value).toEqual(doc.content)
    expect(openDocumentsService.isDirty(openDoc)).toBeTruthy()
    const patchSpy = jest
      .spyOn(documentService, 'patch')
      .mockReturnValue(of(doc))
    component.save()
    expect(patchSpy).toHaveBeenCalledWith(
      expect.objectContaining({ content: doc.content }),
      10
    )
  })

  it('should fall back to the latest version when the remembered version no longer exists', () => {
    initNormally()
    const openDoc = component.document()
    openDoc.versions = docVersions
    jest.spyOn(openDocumentsService, 'getOpenDocument').mockReturnValue(openDoc)
    jest.spyOn(documentService, 'get').mockImplementation((id, versionID) =>
      of(
        (versionID
          ? { content: `version ${versionID} content` }
          : {
              ...doc,
              content: 'version 12 content',
              versions: docVersions.filter((v) => v.id !== 10),
            }) as Document
      )
    )
    component.selectVersion(10)

    component['loadDocument'](doc.id)

    expect(component.selectedVersionId()).toEqual(12)
    expect(component.documentForm.get('content').value).toEqual(
      'version 12 content'
    )
  })

  it('createDisabled should return true if the user does not have permission to add the specified data type', () => {
    currentUserCan = false
    expect(component.createDisabled(DataType.Correspondent)).toBeTruthy()
    expect(component.createDisabled(DataType.DocumentType)).toBeTruthy()
    expect(component.createDisabled(DataType.StoragePath)).toBeTruthy()
    expect(component.createDisabled(DataType.Tag)).toBeTruthy()
  })

  it('createDisabled should return false if the user has permission to add the specified data type', () => {
    currentUserCan = true
    expect(component.createDisabled(DataType.Correspondent)).toBeFalsy()
    expect(component.createDisabled(DataType.DocumentType)).toBeFalsy()
    expect(component.createDisabled(DataType.StoragePath)).toBeFalsy()
    expect(component.createDisabled(DataType.Tag)).toBeFalsy()
  })

  it('should expose add permission via userCanAdd getter', () => {
    currentUserCan = true
    expect(component.userCanAdd).toBeTruthy()

    currentUserCan = false
    expect(component.userCanAdd).toBeFalsy()
  })

  it('should call tryRenderTiff when no archive and file is tiff', () => {
    initNormally()
    const tiffRenderSpy = jest.spyOn(
      DocumentDetailComponent.prototype as any,
      'tryRenderTiff'
    )
    const doc = Object.assign({}, component.document())
    doc.archived_file_name = null
    doc.mime_type = 'image/tiff'
    jest
      .spyOn(documentService, 'getMetadata')
      .mockReturnValue(
        of({ has_archive_version: false, original_mime_type: 'image/tiff' })
      )
    component.updateComponent(doc)
    fixture.detectChanges()
    expect(component.archiveContentRenderType).toEqual(
      component.ContentRenderType.TIFF
    )
    expect(tiffRenderSpy).toHaveBeenCalled()
  })

  it('should try to render tiff and show error if failed', () => {
    initNormally()
    // invalid tiff
    component['tryRenderTiff']()
    httpTestingController
      .expectOne(component.previewUrl())
      .flush(new ArrayBuffer(100)) // arraybuffer
    expect(component.tiffError()).not.toBeUndefined()

    // http error
    component['tryRenderTiff']()
    httpTestingController
      .expectOne(component.previewUrl())
      .error(new ErrorEvent('failed'))
    expect(component.tiffError()).not.toBeUndefined()
  })

  it('should support download using share sheet on mobile, direct download otherwise', () => {
    const shareSpy = jest.spyOn(navigator, 'share')
    const createSpy = jest.spyOn(document, 'createElement')
    const urlRevokeSpy = jest.spyOn(URL, 'revokeObjectURL')
    initNormally()

    // Mobile
    jest.spyOn(deviceDetectorService, 'isDesktop').mockReturnValue(false)
    component.download()
    httpTestingController
      .expectOne(`${environment.apiBaseUrl}documents/${doc.id}/download/`)
      .error(new ProgressEvent('failed'))
    expect(shareSpy).not.toHaveBeenCalled()

    component.download(true)
    httpTestingController
      .expectOne(
        `${environment.apiBaseUrl}documents/${doc.id}/download/?original=true`
      )
      .flush(new ArrayBuffer(100))
    expect(shareSpy).toHaveBeenCalled()

    // Desktop
    shareSpy.mockClear()
    jest.spyOn(deviceDetectorService, 'isDesktop').mockReturnValue(true)
    component.download()
    httpTestingController
      .expectOne(`${environment.apiBaseUrl}documents/${doc.id}/download/`)
      .flush(new ArrayBuffer(100))
    expect(shareSpy).not.toHaveBeenCalled()
    expect(createSpy).toHaveBeenCalledWith('a')
    expect(urlRevokeSpy).toHaveBeenCalled()
  })

  it('should include version in download and print only for non-latest selected version', () => {
    initNormally()
    component.document().versions = [
      { id: 10, is_root: false },
      { id: doc.id, is_root: true },
    ] as any

    const getDownloadUrlSpy = jest
      .spyOn(documentService, 'getDownloadUrl')
      .mockReturnValueOnce('download-latest')
      .mockReturnValueOnce('print-latest')
      .mockReturnValueOnce('download-non-latest')
      .mockReturnValueOnce('print-non-latest')

    component.selectedVersionId.set(10)
    component.download()
    expect(getDownloadUrlSpy).toHaveBeenNthCalledWith(
      1,
      doc.id,
      false,
      null,
      false
    )
    httpTestingController
      .expectOne('download-latest')
      .error(new ProgressEvent('failed'))

    component.printDocument()
    expect(getDownloadUrlSpy).toHaveBeenNthCalledWith(2, doc.id, false, null)
    httpTestingController
      .expectOne('print-latest')
      .error(new ProgressEvent('failed'))

    component.selectedVersionId.set(doc.id)
    component.download()
    expect(getDownloadUrlSpy).toHaveBeenNthCalledWith(
      3,
      doc.id,
      false,
      doc.id,
      false
    )
    httpTestingController
      .expectOne('download-non-latest')
      .error(new ProgressEvent('failed'))

    component.printDocument()
    expect(getDownloadUrlSpy).toHaveBeenNthCalledWith(4, doc.id, false, doc.id)
    httpTestingController
      .expectOne('print-non-latest')
      .error(new ProgressEvent('failed'))
  })

  it('should omit version in download and print when no version is selected', () => {
    initNormally()
    component.document().versions = [] as any
    ;(component as any).selectedVersionId = undefined

    const getDownloadUrlSpy = jest
      .spyOn(documentService, 'getDownloadUrl')
      .mockReturnValueOnce('download-no-version')
      .mockReturnValueOnce('print-no-version')

    component.download()
    expect(getDownloadUrlSpy).toHaveBeenNthCalledWith(
      1,
      doc.id,
      false,
      null,
      false
    )
    httpTestingController
      .expectOne('download-no-version')
      .error(new ProgressEvent('failed'))

    component.printDocument()
    expect(getDownloadUrlSpy).toHaveBeenNthCalledWith(2, doc.id, false, null)
    httpTestingController
      .expectOne('print-no-version')
      .error(new ProgressEvent('failed'))
  })

  it('should download a file with the correct filename', () => {
    const mockBlob = new Blob(['test content'], { type: 'text/plain' })
    const mockResponse = new HttpResponse({
      body: mockBlob,
      headers: new HttpHeaders({
        'Content-Disposition': 'attachment; filename="test-file.txt"',
      }),
    })

    const downloadUrl = 'http://example.com/download'
    component.documentId.set(123)
    jest.spyOn(documentService, 'getDownloadUrl').mockReturnValue(downloadUrl)

    const createSpy = jest.spyOn(document, 'createElement')
    const anchor: HTMLAnchorElement = {} as HTMLAnchorElement
    createSpy.mockReturnValueOnce(anchor)

    component.download(false)

    httpTestingController
      .expectOne(downloadUrl)
      .flush(mockBlob, { headers: mockResponse.headers })

    expect(createSpy).toHaveBeenCalledWith('a')
    expect(anchor.download).toBe('test-file.txt')
    createSpy.mockClear()
  })

  it('should get email enabled status from settings', () => {
    jest.spyOn(settingsService, 'get').mockReturnValue(true)
    expect(component.emailEnabled).toBeTruthy()
  })

  it('should support open share links and email modals', () => {
    const modalSpy = jest.spyOn(modalService, 'open')
    initNormally()
    component.selectedVersionId.set(10)
    component.openShareLinks()
    expect(modalSpy).toHaveBeenCalled()
    expect(
      (
        modalSpy.mock.results[0].value as NgbModalRef
      ).componentInstance.documentId()
    ).toBe(10)
    component.openEmailDocument()
    expect(modalSpy).toHaveBeenCalled()
    expect(
      (
        modalSpy.mock.results[1].value as NgbModalRef
      ).componentInstance.documentIds()
    ).toEqual([10])
  })

  it('should skip the text request when the preview uses an archived PDF', () => {
    jest
      .spyOn(documentService, 'getMetadata')
      .mockReturnValue(
        of({ has_archive_version: true, original_mime_type: 'text/plain' })
      )
    initNormally()
    httpTestingController.expectNone(component.previewUrl())
  })

  it('should fetch preview text after metadata resolves', () => {
    const metadata = new Subject<DocumentMetadata>()
    jest.spyOn(documentService, 'getMetadata').mockReturnValue(metadata)
    initNormally()
    httpTestingController.expectNone(component.previewUrl())
    metadata.next({
      has_archive_version: false,
      original_mime_type: 'text/plain',
    })
    const previewText = 'Hello world, this is a test'
    httpTestingController.expectOne(component.previewUrl()).flush(previewText)
    expect(component.previewText()).toEqual(previewText)
  })

  it('should set previewText to error message if preview fails', () => {
    jest
      .spyOn(documentService, 'getMetadata')
      .mockReturnValue(
        of({ has_archive_version: false, original_mime_type: 'text/plain' })
      )
    initNormally()
    httpTestingController
      .expectOne(component.previewUrl())
      .flush('fail', { status: 500, statusText: 'Server Error' })
    expect(component.previewText()).toContain(
      'An error occurred loading content'
    )
  })

  it('should print document successfully', () => {
    jest.useFakeTimers()
    initNormally()

    const appendChildSpy = jest
      .spyOn(document.body, 'appendChild')
      .mockImplementation((node: Node) => node)
    const createObjectURLSpy = jest
      .spyOn(URL, 'createObjectURL')
      .mockReturnValue('blob:mock-url')
    const revokeObjectURLSpy = jest
      .spyOn(URL, 'revokeObjectURL')
      .mockImplementation(() => {})

    const mockContentWindow = {
      focus: jest.fn(),
      print: jest.fn(),
      onafterprint: null,
    }

    const mockIframe = {
      style: {},
      src: '',
      onload: null,
      contentWindow: mockContentWindow,
      remove: jest.fn(),
    }

    const createElementSpy = jest
      .spyOn(document, 'createElement')
      .mockReturnValue(mockIframe as any)

    const blob = new Blob(['test'], { type: 'application/pdf' })
    component.printDocument()

    const req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/${doc.id}/download/`
    )
    req.flush(blob)

    expect(createElementSpy).toHaveBeenCalledWith('iframe')
    expect(appendChildSpy).toHaveBeenCalledWith(mockIframe)
    expect(createObjectURLSpy).toHaveBeenCalledWith(blob)
    expect(mockIframe.style).toEqual({
      position: 'fixed',
      right: '0',
      bottom: '0',
      width: '0',
      height: '0',
      border: '0',
      visibility: 'hidden',
    })

    if (mockIframe.onload) {
      mockIframe.onload({} as any)
    }
    jest.advanceTimersByTime(0)

    expect(mockContentWindow.focus).toHaveBeenCalled()
    expect(mockContentWindow.print).toHaveBeenCalled()

    if (mockIframe.onload) {
      mockIframe.onload(new Event('load'))
    }

    if (mockContentWindow.onafterprint) {
      mockContentWindow.onafterprint(new Event('afterprint'))
    }

    expect(mockIframe.remove).toHaveBeenCalled()
    expect(revokeObjectURLSpy).toHaveBeenCalledWith('blob:mock-url')

    createElementSpy.mockRestore()
    appendChildSpy.mockRestore()
    createObjectURLSpy.mockRestore()
    revokeObjectURLSpy.mockRestore()
  })

  it('should show error toast if print document fails', () => {
    initNormally()
    const toastSpy = jest.spyOn(toastService, 'showError')
    component.printDocument()
    const req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/${doc.id}/download/`
    )
    req.error(new ErrorEvent('failed'))
    expect(toastSpy).toHaveBeenCalledWith(
      'Error loading document for printing.'
    )
  })

  const iframePrintErrorCases: Array<{
    description: string
    thrownError: Error
    expectToast: boolean
  }> = [
    {
      description: 'should show error toast if printing throws inside iframe',
      thrownError: new Error('focus failed'),
      expectToast: true,
    },
    {
      description:
        'should suppress toast if cross-origin afterprint error occurs',
      thrownError: new DOMException(
        'Accessing onafterprint triggered a cross-origin violation',
        'SecurityError'
      ),
      expectToast: false,
    },
  ]

  iframePrintErrorCases.forEach(({ description, thrownError, expectToast }) => {
    it(description, () => {
      jest.useFakeTimers()
      initNormally()

      const appendChildSpy = jest
        .spyOn(document.body, 'appendChild')
        .mockImplementation((node: Node) => node)
      const createObjectURLSpy = jest
        .spyOn(URL, 'createObjectURL')
        .mockReturnValue('blob:mock-url')
      const revokeObjectURLSpy = jest
        .spyOn(URL, 'revokeObjectURL')
        .mockImplementation(() => {})

      const toastSpy = jest.spyOn(toastService, 'showError')

      const mockContentWindow = {
        focus: jest.fn().mockImplementation(() => {
          throw thrownError
        }),
        print: jest.fn(),
        onafterprint: null,
      }

      const mockIframe: any = {
        style: {},
        src: '',
        onload: null,
        contentWindow: mockContentWindow,
        remove: jest.fn(),
      }

      const createElementSpy = jest
        .spyOn(document, 'createElement')
        .mockReturnValue(mockIframe as any)

      const blob = new Blob(['test'], { type: 'application/pdf' })
      component.printDocument()

      const req = httpTestingController.expectOne(
        `${environment.apiBaseUrl}documents/${doc.id}/download/`
      )
      req.flush(blob)

      if (mockIframe.onload) {
        mockIframe.onload(new Event('load'))
      }

      jest.advanceTimersByTime(200)

      if (expectToast) {
        expect(toastSpy).toHaveBeenCalled()
        expect(mockIframe.remove).toHaveBeenCalled()
        expect(revokeObjectURLSpy).toHaveBeenCalledWith('blob:mock-url')
      } else {
        expect(toastSpy).not.toHaveBeenCalled()
        expect(mockIframe.remove).not.toHaveBeenCalled()
        expect(revokeObjectURLSpy).not.toHaveBeenCalled()

        component.ngOnDestroy()

        expect(mockIframe.remove).toHaveBeenCalled()
        expect(revokeObjectURLSpy).toHaveBeenCalledWith('blob:mock-url')
      }

      createElementSpy.mockRestore()
      appendChildSpy.mockRestore()
      createObjectURLSpy.mockRestore()
      revokeObjectURLSpy.mockRestore()
    })
  })
})
