import { CdkDragDrop, DragDropModule } from '@angular/cdk/drag-drop'
import { provideHttpClient, withInterceptorsFromDi } from '@angular/common/http'
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing'
import { ComponentFixture, TestBed } from '@angular/core/testing'
import { FormsModule, ReactiveFormsModule } from '@angular/forms'
import { BrowserModule, By } from '@angular/platform-browser'
import { ActivatedRoute, Router } from '@angular/router'
import { RouterTestingModule } from '@angular/router/testing'
import { NgbModal, NgbModalModule, NgbModule } from '@ng-bootstrap/ng-bootstrap'
import { provideUiTour } from 'ngx-ui-tour-ng-bootstrap'
import { of, Subject, throwError } from 'rxjs'
import { routes } from 'src/app/app-routing.module'
import { BulkOperationStatus } from 'src/app/data/bulk-operation'
import { PaperlessTaskStatus } from 'src/app/data/paperless-task'
import { SavedView } from 'src/app/data/saved-view'
import { HideableSidebarItemID, SETTINGS_KEYS } from 'src/app/data/ui-settings'
import { IfPermissionsDirective } from 'src/app/directives/if-permissions.directive'
import { PermissionsGuard } from 'src/app/guards/permissions.guard'
import {
  DjangoMessageLevel,
  DjangoMessagesService,
} from 'src/app/services/django-messages.service'
import { DocumentListViewService } from 'src/app/services/document-list-view.service'
import { HotKeyService } from 'src/app/services/hot-key.service'
import { OpenDocumentsService } from 'src/app/services/open-documents.service'
import {
  PermissionsService,
  PermissionType,
} from 'src/app/services/permissions.service'
import { RemoteVersionService } from 'src/app/services/rest/remote-version.service'
import { SavedViewService } from 'src/app/services/rest/saved-view.service'
import { SearchService } from 'src/app/services/rest/search.service'
import { SettingsService } from 'src/app/services/settings.service'
import { TaskNotificationService } from 'src/app/services/task-notification.service'
import { TasksService } from 'src/app/services/tasks.service'
import { ToastService } from 'src/app/services/toast.service'
import { UploadDocumentsService } from 'src/app/services/upload-documents.service'
import { WebsocketStatusService } from 'src/app/services/websocket-status.service'
import { environment } from 'src/environments/environment'
import { ProfileEditDialogComponent } from '../common/profile-edit-dialog/profile-edit-dialog.component'
import { UploadStatusTrayComponent } from '../common/upload-status-tray/upload-status-tray.component'
import { DocumentDetailComponent } from '../document-detail/document-detail.component'
import { ReleaseNotesDialogComponent } from '../common/release-notes-dialog/release-notes-dialog.component'
import { AppFrameComponent } from './app-frame.component'
import { GlobalSearchComponent } from './global-search/global-search.component'

const saved_views = [
  {
    name: 'Saved View 0',
    id: 0,
    show_on_dashboard: true,
    show_in_sidebar: true,
    sort_field: 'name',
    sort_reverse: true,
    filter_rules: [],
  },
  {
    name: 'Saved View 1',
    id: 1,
    show_on_dashboard: false,
    show_in_sidebar: false,
    sort_field: 'name',
    sort_reverse: true,
    filter_rules: [],
  },
  {
    name: 'Saved View 2',
    id: 2,
    show_on_dashboard: true,
    show_in_sidebar: true,
    sort_field: 'name',
    sort_reverse: true,
    filter_rules: [],
  },
  {
    name: 'Saved View 3',
    id: 3,
    show_on_dashboard: true,
    show_in_sidebar: true,
    sort_field: 'name',
    sort_reverse: true,
    filter_rules: [],
  },
]
const document = { id: 2, title: 'Hello world' }

describe('AppFrameComponent', () => {
  let component: AppFrameComponent
  let fixture: ComponentFixture<AppFrameComponent>
  let httpTestingController: HttpTestingController
  let settingsService: SettingsService
  let permissionsService: PermissionsService
  let remoteVersionService: RemoteVersionService
  let toastService: ToastService
  let messagesService: DjangoMessagesService
  let openDocumentsService: OpenDocumentsService
  let router: Router
  let savedViewSpy
  let modalService: NgbModal
  let maybeRefreshSpy
  let bulkEvents: Subject<BulkOperationStatus>
  let tasksService: TasksService

  beforeEach(async () => {
    TestBed.configureTestingModule({
      imports: [
        BrowserModule,
        RouterTestingModule.withRoutes(routes),
        NgbModule,
        FormsModule,
        ReactiveFormsModule,
        DragDropModule,
        NgbModalModule,
        AppFrameComponent,
        IfPermissionsDirective,
        GlobalSearchComponent,
      ],
      providers: [
        SettingsService,
        {
          provide: SavedViewService,
          useValue: {
            reload: (fn: any) => {
              if (fn) {
                fn()
              }
            },
            listAll: () =>
              of({
                all: [saved_views.map((v) => v.id)],
                count: saved_views.length,
                results: saved_views,
              }),
            sidebarViews: saved_views.filter((v) => v.show_in_sidebar),
            getDocumentCount: (view: SavedView) => 5,
            maybeRefreshDocumentCounts: () => {},
          },
        },
        PermissionsService,
        RemoteVersionService,
        IfPermissionsDirective,
        ToastService,
        DjangoMessagesService,
        OpenDocumentsService,
        SearchService,
        NgbModal,
        {
          provide: ActivatedRoute,
          useValue: {
            firstChild: {
              component: DocumentDetailComponent,
            },
            snapshot: {
              firstChild: {
                component: DocumentDetailComponent,
                params: {
                  id: document.id,
                },
              },
            },
          },
        },
        PermissionsGuard,
        provideHttpClient(withInterceptorsFromDi()),
        provideHttpClientTesting(),
        provideUiTour(),
      ],
    }).compileComponents()

    settingsService = TestBed.inject(SettingsService)
    const savedViewService = TestBed.inject(SavedViewService)
    permissionsService = TestBed.inject(PermissionsService)
    remoteVersionService = TestBed.inject(RemoteVersionService)
    toastService = TestBed.inject(ToastService)
    messagesService = TestBed.inject(DjangoMessagesService)
    openDocumentsService = TestBed.inject(OpenDocumentsService)
    modalService = TestBed.inject(NgbModal)
    router = TestBed.inject(Router)
    tasksService = TestBed.inject(TasksService)

    jest
      .spyOn(settingsService, 'displayName', 'get')
      .mockReturnValue('Hello World')
    jest.spyOn(permissionsService, 'currentUserCan').mockReturnValue(true)

    savedViewSpy = jest.spyOn(savedViewService, 'reload')
    maybeRefreshSpy = jest.spyOn(savedViewService, 'maybeRefreshDocumentCounts')

    bulkEvents = new Subject<BulkOperationStatus>()
    jest
      .spyOn(TestBed.inject(WebsocketStatusService), 'onBulkOperationStatus')
      .mockReturnValue(bulkEvents.asObservable())
    fixture = TestBed.createComponent(AppFrameComponent)
    component = fixture.componentInstance

    httpTestingController = TestBed.inject(HttpTestingController)

    fixture.detectChanges()
  })

  it('refreshes and updates the task notification on completion', () => {
    const list = TestBed.inject(DocumentListViewService)
    const reload = jest.spyOn(list, 'reload').mockImplementation(() => {})
    jest.spyOn(list, 'reduceSelectionToFilter').mockImplementation(() => {})
    const tasksReload = jest
      .spyOn(tasksService, 'reload')
      .mockImplementation(() => {})
    const success = jest.spyOn(toastService, 'show')
    const refresh = jest
      .spyOn(openDocumentsService, 'refreshDocument')
      .mockImplementation(() => {})
    jest
      .spyOn(openDocumentsService, 'getOpenDocuments')
      .mockReturnValue([document])
    tasksReload.mockClear()
    maybeRefreshSpy.mockClear()
    bulkEvents.next({
      task_id: 'bulk-task',
      operation: 'set_permissions',
      status: PaperlessTaskStatus.Started,
    })
    expect(reload).not.toHaveBeenCalled()
    bulkEvents.next({
      task_id: 'bulk-task',
      operation: 'set_permissions',
      status: PaperlessTaskStatus.Success,
    })
    expect(reload).toHaveBeenCalledTimes(1)
    expect(reload).toHaveBeenCalledWith(null, false)
    expect(refresh).toHaveBeenCalledWith(document.id)
    expect(maybeRefreshSpy).toHaveBeenCalledTimes(1)
    expect(tasksReload).toHaveBeenCalledTimes(1)
    expect(success).toHaveBeenCalledWith(
      expect.objectContaining({
        id: 'task-bulk-task',
        content: "Operation 'Set permissions' completed.",
      })
    )
    fixture.destroy()
    bulkEvents.next({
      task_id: 'bulk-task',
      operation: 'set_permissions',
      status: PaperlessTaskStatus.Success,
    })
    expect(reload).toHaveBeenCalledTimes(1)
  })

  it('refreshes and reports failed or revoked bulk operations', () => {
    const list = TestBed.inject(DocumentListViewService)
    const reload = jest.spyOn(list, 'reload').mockImplementation(() => {})
    jest.spyOn(list, 'reduceSelectionToFilter').mockImplementation(() => {})
    jest.spyOn(tasksService, 'reload').mockImplementation(() => {})
    const error = jest.spyOn(toastService, 'show')
    const success = jest.spyOn(toastService, 'showSuccess')
    for (const status of [
      PaperlessTaskStatus.Failure,
      PaperlessTaskStatus.Revoked,
    ]) {
      bulkEvents.next({
        task_id: `${status}-task`,
        operation: 'set_permissions',
        status,
        error:
          status === PaperlessTaskStatus.Revoked
            ? 'Task expired before execution.'
            : 'Could not update',
      })
    }
    expect(reload).toHaveBeenCalledTimes(2)
    expect(error).toHaveBeenCalledWith(
      expect.objectContaining({
        content:
          "Operation 'Set permissions' failed. Some changes may already have been applied.",
        error: 'Could not update',
      })
    )
    expect(error).toHaveBeenCalledWith(
      expect.objectContaining({
        content: "Operation 'Set permissions' revoked.",
        error: 'Task expired before execution.',
      })
    )
    expect(success).not.toHaveBeenCalled()
  })

  it('passes delete completion to the shared task notification handler', () => {
    const success = jest.spyOn(toastService, 'showSuccess')
    const notifications = TestBed.inject(TaskNotificationService)
    const handleStatus = jest.spyOn(notifications, 'complete')
    bulkEvents.next({
      task_id: 'delete-1',
      operation: 'delete',
      status: PaperlessTaskStatus.Success,
    })
    expect(handleStatus).toHaveBeenCalledWith({
      task_id: 'delete-1',
      operation: 'delete',
      status: PaperlessTaskStatus.Success,
    })
    expect(success).not.toHaveBeenCalled()
  })

  it('should initialize the saved view service', () => {
    expect(savedViewSpy).toHaveBeenCalled()
  })

  it('should update reinitialized signal-backed settings without manual change detection', async () => {
    settingsService.initializeSettings().subscribe()
    httpTestingController
      .expectOne(`${environment.apiBaseUrl}ui_settings/`)
      .flush({
        settings: { app_title: 'Reactive title' },
        user: {},
        permissions: [],
      })

    await fixture.whenStable()

    expect(
      fixture.nativeElement.querySelector('.brand-title').textContent
    ).toBe('Reactive title')
  })

  it('should check for update if enabled', () => {
    const updateCheckSpy = jest.spyOn(remoteVersionService, 'checkForUpdates')
    updateCheckSpy.mockImplementation(() => {
      return of({
        version: 'v100.0',
        update_available: true,
      })
    })
    settingsService.set(SETTINGS_KEYS.UPDATE_CHECKING_ENABLED, true)
    component.ngOnInit()
    expect(updateCheckSpy).toHaveBeenCalled()
    fixture.detectChanges()
    expect(fixture.nativeElement.textContent).toContain('Update available')
  })

  it('should check not for update if disabled', () => {
    const updateCheckSpy = jest.spyOn(remoteVersionService, 'checkForUpdates')
    settingsService.set(SETTINGS_KEYS.UPDATE_CHECKING_ENABLED, false)
    component.ngOnInit()
    fixture.detectChanges()
    expect(updateCheckSpy).not.toHaveBeenCalled()
    expect(fixture.nativeElement.textContent).not.toContain('Update available')
  })

  it('should check for update if was disabled and then enabled', () => {
    const updateCheckSpy = jest.spyOn(remoteVersionService, 'checkForUpdates')
    settingsService.set(SETTINGS_KEYS.UPDATE_CHECKING_ENABLED, false)
    component.setUpdateChecking(true)
    fixture.detectChanges()
    expect(updateCheckSpy).toHaveBeenCalled()
  })

  it('should show error on toggle update checking if store settings fails', () => {
    jest.spyOn(console, 'warn').mockImplementation(() => {})
    const toastSpy = jest.spyOn(toastService, 'showError')
    settingsService.set(SETTINGS_KEYS.UPDATE_CHECKING_ENABLED, false)
    component.setUpdateChecking(true)
    httpTestingController
      .expectOne(`${environment.apiBaseUrl}ui_settings/`)
      .flush('error', {
        status: 500,
        statusText: 'error',
      })
    expect(toastSpy).toHaveBeenCalled()
  })

  it('should support toggling slim sidebar and saving', () => {
    jest.useFakeTimers()
    const saveSettingSpy = jest.spyOn(settingsService, 'set')
    settingsService.set(SETTINGS_KEYS.ATTRIBUTES_SECTIONS_COLLAPSED, [])
    expect(component.slimSidebarEnabled).toBeFalsy()
    expect(component.slimSidebarAnimating()).toBeFalsy()
    component.toggleSlimSidebar()
    const requests = httpTestingController.match(
      `${environment.apiBaseUrl}ui_settings/`
    )
    expect(requests).toHaveLength(1)
    expect(requests[0].request.body.settings.slim_sidebar).toBe(true)
    expect(
      requests[0].request.body.settings.attributes_sections_collapsed
    ).toEqual(['attributes'])
    requests[0].flush({ success: true })
    expect(component.slimSidebarAnimating()).toBeTruthy()
    jest.advanceTimersByTime(200)
    expect(component.slimSidebarAnimating()).toBeFalsy()
    expect(component.slimSidebarEnabled).toBeTruthy()
    expect(saveSettingSpy).toHaveBeenCalledWith(
      SETTINGS_KEYS.SLIM_SIDEBAR,
      true
    )
    expect(saveSettingSpy).toHaveBeenCalledWith(
      SETTINGS_KEYS.ATTRIBUTES_SECTIONS_COLLAPSED,
      ['attributes']
    )
    jest.useRealTimers()
  })

  it('should hide configured sidebar items', () => {
    settingsService.set(SETTINGS_KEYS.SIDEBAR_HIDDEN_ITEMS, [
      HideableSidebarItemID.Dashboard,
      HideableSidebarItemID.Workflows,
      HideableSidebarItemID.ShareLinks,
      HideableSidebarItemID.OcrTemplates,
    ])
    fixture.detectChanges()

    expect(
      fixture.nativeElement.querySelector('[routerLink="dashboard"]')
        .parentElement.classList
    ).toContain('d-none')
    expect(
      fixture.nativeElement.querySelector('[routerLink="workflows"]')
        .parentElement.classList
    ).toContain('d-none')
    expect(
      fixture.nativeElement.querySelector('[routerLink="share-links"]')
        .parentElement.classList
    ).toContain('d-none')
    expect(
      fixture.nativeElement.querySelector('[routerLink="ocr-templates"]')
        .parentElement.classList
    ).toContain('d-none')
    expect(
      fixture.nativeElement.querySelector('[routerLink="mail"]').parentElement
        .classList
    ).not.toContain('d-none')
  })

  it('should show hidden items and visibility switches while customizing', () => {
    settingsService.set(SETTINGS_KEYS.SIDEBAR_HIDDEN_ITEMS, [
      HideableSidebarItemID.Dashboard,
    ])
    settingsService.sidebarHiddenItemsEditing.set([
      HideableSidebarItemID.Dashboard,
      HideableSidebarItemID.OcrTemplates,
    ])
    fixture.detectChanges()

    expect(
      fixture.nativeElement.querySelectorAll('pngx-input-switch').length
    ).toBe(7)
    const ocrTemplatesLink = fixture.nativeElement.querySelector(
      '[routerLink="ocr-templates"]'
    )
    expect(ocrTemplatesLink.parentElement.classList).not.toContain('d-none')
    expect(ocrTemplatesLink.classList).toContain('opacity-50')
    expect(
      ocrTemplatesLink.parentElement.querySelector('pngx-input-switch')
    ).not.toBeNull()
    expect(
      fixture.nativeElement.querySelector('[routerLink="dashboard"]')
        .parentElement.classList
    ).not.toContain('d-none')
    expect(
      fixture.nativeElement.querySelector('[routerLink="dashboard"]').classList
    ).toContain('opacity-50')

    settingsService.set(SETTINGS_KEYS.SLIM_SIDEBAR, true)
    fixture.detectChanges()

    expect(
      Array.from(
        fixture.nativeElement.querySelectorAll('pngx-input-switch')
      ).every((toggle: HTMLElement) => toggle.classList.contains('d-none'))
    ).toBe(true)
    expect(
      fixture.nativeElement.querySelector('[routerLink="dashboard"]').classList
    ).not.toContain('pe-5')

    settingsService.set(SETTINGS_KEYS.SLIM_SIDEBAR, false)
    component.slimSidebarAnimating.set(true)
    fixture.detectChanges()

    expect(
      Array.from(
        fixture.nativeElement.querySelectorAll('pngx-input-switch')
      ).every((toggle: HTMLElement) => toggle.classList.contains('d-none'))
    ).toBe(true)

    component.slimSidebarAnimating.set(false)
    fixture.detectChanges()

    expect(
      Array.from(
        fixture.nativeElement.querySelectorAll('pngx-input-switch')
      ).every((toggle: HTMLElement) => !toggle.classList.contains('d-none'))
    ).toBe(true)
    expect(
      fixture.nativeElement.querySelector('[routerLink="dashboard"]').classList
    ).toContain('pe-5')
  })

  it('should show error on toggle slim sidebar if store settings fails', () => {
    jest.spyOn(console, 'warn').mockImplementation(() => {})
    const toastSpy = jest.spyOn(toastService, 'showError')
    component.toggleSlimSidebar()
    httpTestingController
      .match(`${environment.apiBaseUrl}ui_settings/`)[0]
      .flush('error', {
        status: 500,
        statusText: 'error',
      })
    expect(toastSpy).toHaveBeenCalled()
  })

  it('should support collapsible menu', () => {
    const button: HTMLButtonElement = (
      fixture.nativeElement as HTMLDivElement
    ).querySelector('button[data-toggle=collapse]')
    button.dispatchEvent(new MouseEvent('click'))
    expect(component.isMenuCollapsed()).toBeFalsy()
    component.closeMenu()
    expect(component.isMenuCollapsed()).toBeTruthy()
  })

  it('should hide mobile search when scrolling down and show it when scrolling up', () => {
    Object.defineProperty(globalThis, 'innerWidth', {
      value: 767,
    })

    component.ngOnInit()

    Object.defineProperty(globalThis, 'scrollY', {
      configurable: true,
      value: 40,
    })
    component.onWindowScroll()
    expect(component.mobileSearchHidden()).toBe(true)

    Object.defineProperty(globalThis, 'scrollY', {
      configurable: true,
      value: 0,
    })
    component.onWindowScroll()
    expect(component.mobileSearchHidden()).toBe(false)
  })

  it('should keep mobile search visible on desktop scroll or resize', () => {
    Object.defineProperty(globalThis, 'innerWidth', {
      value: 1024,
    })
    component.ngOnInit()
    component.mobileSearchHidden.set(true)

    component.onWindowScroll()

    expect(component.mobileSearchHidden()).toBe(false)

    component.mobileSearchHidden.set(true)
    component.onWindowResize()
  })

  it('should keep mobile search visible while the mobile menu is expanded', () => {
    Object.defineProperty(globalThis, 'innerWidth', {
      value: 767,
    })
    component.ngOnInit()
    component.isMenuCollapsed.set(false)

    Object.defineProperty(globalThis, 'scrollY', {
      configurable: true,
      value: 40,
    })
    component.onWindowScroll()

    expect(component.mobileSearchHidden()).toBe(false)
  })

  it('should support close document & navigate on close current doc', () => {
    const closeSpy = jest.spyOn(openDocumentsService, 'closeDocument')
    closeSpy.mockReturnValue(of(true))
    const routerSpy = jest.spyOn(router, 'navigate')
    component.closeDocument(document)
    expect(closeSpy).toHaveBeenCalledWith(document)
    expect(routerSpy).toHaveBeenCalled()
  })

  it('should support close all documents & navigate on close current doc', () => {
    const closeAllSpy = jest.spyOn(openDocumentsService, 'closeAll')
    closeAllSpy.mockReturnValue(of(true))
    const routerSpy = jest.spyOn(router, 'navigate')
    component.closeAll()
    expect(closeAllSpy).toHaveBeenCalled()
    expect(routerSpy).toHaveBeenCalled()
  })

  it('should upload files selected from the navbar upload button', () => {
    const uploadDocumentsService = TestBed.inject(UploadDocumentsService)
    const uploadSpy = jest
      .spyOn(uploadDocumentsService, 'uploadFiles')
      .mockImplementation(() => {})
    const toastSpy = jest.spyOn(toastService, 'showInfo')
    const file = new File(['testing'], 'file.pdf')
    const input = window.document.createElement('input')
    jest.spyOn(input, 'files', 'get').mockReturnValue([file] as any)

    component.onFileSelected({ target: input } as unknown as Event)
    expect(toastSpy).not.toHaveBeenCalled()
    expect(uploadSpy).toHaveBeenCalledWith([file])
  })

  it('should show in-progress uploads and expand the status tray', () => {
    const websocketStatusService = TestBed.inject(WebsocketStatusService)
    expect(component.uploadsInProgress).toEqual(0)
    websocketStatusService.newFileUpload('file.pdf')
    expect(component.uploadsInProgress).toEqual(1)

    fixture.detectChanges()
    const tray = fixture.debugElement.query(
      By.directive(UploadStatusTrayComponent)
    ).componentInstance as UploadStatusTrayComponent
    tray.toggleCollapsed()
    expect(tray.collapsed()).toBe(true)
    component.showUploadStatus()
    expect(tray.collapsed()).toBe(false)
  })

  it('should not upload when no files are selected from the navbar', () => {
    const uploadDocumentsService = TestBed.inject(UploadDocumentsService)
    const uploadSpy = jest.spyOn(uploadDocumentsService, 'uploadFiles')
    const input = window.document.createElement('input')
    component.onFileSelected({ target: input } as unknown as Event)
    expect(uploadSpy).not.toHaveBeenCalled()
  })

  it('should close all documents on logout', () => {
    const closeAllSpy = jest.spyOn(openDocumentsService, 'closeAll')
    component.onLogout()
    expect(closeAllSpy).toHaveBeenCalled()
  })

  it('should warn before close if dirty documents', () => {
    jest.spyOn(openDocumentsService, 'hasDirty').mockReturnValue(true)
    expect(component.canDeactivate()).toBeFalsy()
  })

  it('should disable global dropzone on start drag + drop, re-enable after', () => {
    expect(settingsService.globalDropzoneEnabled()).toBeTruthy()
    component.onDragStart(null)
    expect(settingsService.globalDropzoneEnabled()).toBeFalsy()
    component.onDragEnd(null)
    expect(settingsService.globalDropzoneEnabled()).toBeTruthy()
  })

  it('should update saved view sorting on drag + drop, show info', () => {
    const settingsSpy = jest.spyOn(settingsService, 'updateSidebarViewsSort')
    const toastSpy = jest.spyOn(toastService, 'showSuccess')
    jest.spyOn(settingsService, 'storeSettings').mockReturnValue(of(true))
    component.onDrop({ previousIndex: 0, currentIndex: 1 } as CdkDragDrop<
      SavedView[]
    >)
    expect(settingsSpy).toHaveBeenCalledWith([
      saved_views[2],
      saved_views[0],
      saved_views[3],
    ])
    expect(toastSpy).toHaveBeenCalled()
  })

  it('should update saved view sorting on drag + drop, show error', () => {
    jest.spyOn(settingsService, 'get').mockImplementation((key) => {
      if (key === SETTINGS_KEYS.SIDEBAR_VIEWS_SORT_ORDER) return []
    })
    fixture.destroy()
    fixture = TestBed.createComponent(AppFrameComponent)
    component = fixture.componentInstance
    fixture.detectChanges()
    const toastSpy = jest.spyOn(toastService, 'showError')
    jest
      .spyOn(settingsService, 'storeSettings')
      .mockReturnValue(throwError(() => new Error('unable to save')))
    component.onDrop({ previousIndex: 0, currentIndex: 2 } as CdkDragDrop<
      SavedView[]
    >)
    expect(toastSpy).toHaveBeenCalled()
  })

  it('should support edit profile', () => {
    const modalSpy = jest.spyOn(modalService, 'open')
    component.editProfile()
    expect(modalSpy).toHaveBeenCalledWith(ProfileEditDialogComponent, {
      backdrop: 'static',
      size: 'xl',
    })
  })

  it('should show keyboard shortcuts from the user menu', () => {
    const helpSpy = jest.spyOn(TestBed.inject(HotKeyService), 'openHelpModal')
    const icon = fixture.nativeElement.querySelector(
      '[aria-labelledby="userDropdown"] pngx-bs-icon[name="keyboard"]'
    )
    icon.closest('button').click()
    expect(helpSpy).toHaveBeenCalled()
  })

  it('should show toasts for django messages', () => {
    const toastErrorSpy = jest.spyOn(toastService, 'showError')
    const toastSuccessSpy = jest.spyOn(toastService, 'showSuccess')
    const toastInfoSpy = jest.spyOn(toastService, 'showInfo')
    jest.spyOn(messagesService, 'get').mockReturnValue([
      { level: DjangoMessageLevel.WARNING, message: 'Test warning' },
      { level: DjangoMessageLevel.ERROR, message: 'Test error' },
      { level: DjangoMessageLevel.SUCCESS, message: 'Test success' },
      { level: DjangoMessageLevel.INFO, message: 'Test info' },
      { level: DjangoMessageLevel.DEBUG, message: 'Test debug' },
    ])
    component.ngOnInit()
    expect(toastErrorSpy).toHaveBeenCalledTimes(2)
    expect(toastSuccessSpy).toHaveBeenCalledTimes(1)
    expect(toastInfoSpy).toHaveBeenCalledTimes(2)
  })

  it('should call maybeRefreshDocumentCounts after saved views reload', () => {
    expect(maybeRefreshSpy).toHaveBeenCalled()
  })

  it('should show new release pill and mark releases seen on click', () => {
    settingsService.set(SETTINGS_KEYS.VERSION, '3.5.1')
    settingsService.set(SETTINGS_KEYS.WHATS_NEW_LAST_SEEN_VERSION, '3.4.2')
    fixture.detectChanges()

    const pill = fixture.debugElement
      .queryAll(By.css('button'))
      .find((b) => b.nativeElement.textContent.trim() === 'New')
    expect(pill).toBeTruthy()

    pill.nativeElement.click()
    const req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}ui_settings/`
    )
    expect(req.request.body.settings.whats_new.last_seen_version).toEqual(
      '3.5.1'
    )
    req.flush({ success: true })
    fixture.detectChanges()

    expect(
      fixture.debugElement
        .queryAll(By.css('button'))
        .find((b) => b.nativeElement.textContent.trim() === 'New')
    ).toBeUndefined()
  })

  it('should dismiss new release pill without opening release notes', () => {
    settingsService.set(SETTINGS_KEYS.VERSION, '3.5.1')
    settingsService.set(SETTINGS_KEYS.WHATS_NEW_LAST_SEEN_VERSION, '3.4.2')
    fixture.detectChanges()
    const modalSpy = jest.spyOn(modalService, 'open')

    fixture.debugElement
      .query(By.css('button[aria-label="Dismiss"]'))
      .nativeElement.click()
    const req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}ui_settings/`
    )
    expect(req.request.body.settings.whats_new.last_seen_version).toEqual(
      '3.5.1'
    )
    req.flush({ success: true })
    fixture.detectChanges()

    expect(modalSpy).not.toHaveBeenCalled()
    expect(
      fixture.debugElement.query(By.css('button[aria-label="Dismiss"]'))
    ).toBeNull()
  })

  it('should open current release notes from the version without marking seen', () => {
    settingsService.set(SETTINGS_KEYS.VERSION, '3.5.1')
    settingsService.set(SETTINGS_KEYS.WHATS_NEW_LAST_SEEN_VERSION, '3.5.1')
    fixture.detectChanges()
    const modalSpy = jest.spyOn(modalService, 'open')

    const versionButton = fixture.debugElement
      .queryAll(By.css('button'))
      .find((b) => b.nativeElement.textContent.includes('3.5.1'))
    versionButton.nativeElement.click()

    expect(modalSpy).toHaveBeenCalledWith(
      ReleaseNotesDialogComponent,
      expect.anything()
    )
    httpTestingController.expectNone(`${environment.apiBaseUrl}ui_settings/`)
  })

  it('should open available release notes from update available', () => {
    jest
      .spyOn(remoteVersionService, 'checkForUpdates')
      .mockReturnValue(of({ version: '3.6.0', update_available: true }))
    settingsService.set(SETTINGS_KEYS.VERSION, '3.5.1')
    settingsService.set(SETTINGS_KEYS.UPDATE_CHECKING_ENABLED, true)
    component.ngOnInit()
    fixture.detectChanges()
    const modalSpy = jest.spyOn(modalService, 'open')
    const saveSpy = jest.spyOn(settingsService, 'markReleasesSeen')

    const updateButton = fixture.debugElement
      .queryAll(By.css('button'))
      .find((b) => b.nativeElement.textContent.includes('Update available'))
    expect(updateButton.nativeElement.title).toEqual(
      'Paperless-ngx 3.6.0 is available'
    )
    updateButton.nativeElement.click()

    const dialog = modalSpy.mock.results[0].value
      .componentInstance as ReleaseNotesDialogComponent
    expect(dialog.since()).toEqual('3.5.1')
    expect(dialog.until()).toEqual('3.6.0')
    expect(saveSpy).not.toHaveBeenCalled()
  })

  it('should save update checking chosen in the release notes dialog', () => {
    const setUpdateCheckingSpy = jest
      .spyOn(component, 'setUpdateChecking')
      .mockImplementation(() => {})
    const modalSpy = jest.spyOn(modalService, 'open')
    component.showReleaseNotes()

    const dialog = modalSpy.mock.results[0].value
      .componentInstance as ReleaseNotesDialogComponent
    dialog.updateCheckingChosen.emit(true)
    expect(setUpdateCheckingSpy).toHaveBeenCalledWith(true)
  })

  it('should show new release dot instead of documentation in slim sidebar', () => {
    settingsService.set(SETTINGS_KEYS.SLIM_SIDEBAR, true)
    settingsService.set(SETTINGS_KEYS.VERSION, '3.5.1')
    settingsService.set(SETTINGS_KEYS.WHATS_NEW_LAST_SEEN_VERSION, '3.4.2')
    fixture.detectChanges()

    const whatsNew = fixture.debugElement.query(
      By.css('button[aria-label="See what\'s new in this version"]')
    ).nativeElement
    const docs = fixture.debugElement.query(
      By.css('a[href="https://docs.paperless-ngx.com"].nav-anchor')
    ).nativeElement
    expect(docs.classList).toContain('d-md-none')
    // both share one li so the tour anchor points at whichever is shown
    expect(whatsNew.closest('li')).toBe(docs.closest('li'))
  })

  it('should show tasks badge for needs-attention tasks', () => {
    jest
      .spyOn(tasksService, 'needsAttentionTasksCount', 'get')
      .mockReturnValue(2)

    fixture.detectChanges()

    expect(fixture.nativeElement.textContent).toContain('Tasks2')
  })

  it('should indicate attributes management availability when any permission is granted', () => {
    jest
      .spyOn(permissionsService, 'currentUserCan')
      .mockImplementation((action, type) => {
        return type === PermissionType.Tag
      })

    expect(component.canManageAttributes).toBe(true)
  })

  it('should indicate attributes management availability for other permission types', () => {
    const canSpy = jest
      .spyOn(permissionsService, 'currentUserCan')
      .mockImplementation((action, type) => {
        return type === PermissionType.Correspondent
      })
    expect(component.canManageAttributes).toBe(true)

    canSpy.mockImplementation((action, type) => {
      return type === PermissionType.DocumentType
    })
    expect(component.canManageAttributes).toBe(true)

    canSpy.mockImplementation((action, type) => {
      return type === PermissionType.StoragePath
    })
    expect(component.canManageAttributes).toBe(true)

    canSpy.mockImplementation((action, type) => {
      return type === PermissionType.CustomField
    })
    expect(component.canManageAttributes).toBe(true)
  })

  it('should toggle attributes sections and stop event bubbling', () => {
    const preventDefault = jest.fn()
    const stopPropagation = jest.fn()
    const setSpy = jest.spyOn(settingsService, 'set')
    jest.spyOn(settingsService, 'storeSettings').mockReturnValue(of(true))

    component.toggleAttributesSections({
      preventDefault,
      stopPropagation,
    } as any)

    expect(preventDefault).toHaveBeenCalled()
    expect(stopPropagation).toHaveBeenCalled()
    expect(setSpy).toHaveBeenCalledWith(
      SETTINGS_KEYS.ATTRIBUTES_SECTIONS_COLLAPSED,
      ['attributes']
    )
  })

  it('should show error when saving slim sidebar setting fails', () => {
    const toastSpy = jest.spyOn(toastService, 'showError')
    jest.spyOn(console, 'warn').mockImplementation(() => {})
    jest
      .spyOn(settingsService, 'storeSettings')
      .mockReturnValue(throwError(() => new Error('boom')))

    component.slimSidebarEnabled = true

    expect(toastSpy).toHaveBeenCalled()
  })

  it('should show error when saving attributes collapsed setting fails', () => {
    const toastSpy = jest.spyOn(toastService, 'showError')
    jest.spyOn(console, 'warn').mockImplementation(() => {})
    jest
      .spyOn(settingsService, 'storeSettings')
      .mockReturnValue(throwError(() => new Error('boom')))

    component.attributesSectionsCollapsed = true

    expect(toastSpy).toHaveBeenCalled()
  })

  it('should persist attributes section collapse state', () => {
    const setSpy = jest.spyOn(settingsService, 'set')
    jest.spyOn(settingsService, 'storeSettings').mockReturnValue(of(true))

    component.attributesSectionsCollapsed = true

    expect(setSpy).toHaveBeenCalledWith(
      SETTINGS_KEYS.ATTRIBUTES_SECTIONS_COLLAPSED,
      ['attributes']
    )
  })

  it('should only flag scrollbars that take up layout width', () => {
    const offsetWidth = jest.spyOn(HTMLElement.prototype, 'offsetWidth', 'get')
    jest.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(100)

    offsetWidth.mockReturnValue(115)
    component['detectClassicScrollbars']()
    expect(
      window.document.documentElement.classList.contains(
        'pngx-classic-scrollbars'
      )
    ).toBeTruthy()

    offsetWidth.mockReturnValue(100)
    component['detectClassicScrollbars']()
    expect(
      window.document.documentElement.classList.contains(
        'pngx-classic-scrollbars'
      )
    ).toBeFalsy()
  })

  it('should collapse attributes sections when enabling slim sidebar', () => {
    jest.spyOn(settingsService, 'storeSettings').mockReturnValue(of(true))
    settingsService.set(SETTINGS_KEYS.ATTRIBUTES_SECTIONS_COLLAPSED, [])
    settingsService.set(SETTINGS_KEYS.SLIM_SIDEBAR, false)

    component.toggleSlimSidebar()

    expect(component.attributesSectionsCollapsed).toBe(true)
  })
})
