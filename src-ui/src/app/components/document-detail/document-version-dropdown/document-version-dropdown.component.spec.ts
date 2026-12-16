import { DatePipe } from '@angular/common'
import { SimpleChange, signal } from '@angular/core'
import { ComponentFixture, TestBed } from '@angular/core/testing'
import { By } from '@angular/platform-browser'
import { Router } from '@angular/router'
import { NgbModal } from '@ng-bootstrap/ng-bootstrap'
import { Subject, of, throwError } from 'rxjs'
import { DocumentVersionInfo } from 'src/app/data/document'
import {
  PermissionAction,
  PermissionType,
  PermissionsService,
} from 'src/app/services/permissions.service'
import { DocumentService } from 'src/app/services/rest/document.service'
import { SettingsService } from 'src/app/services/settings.service'
import { ToastService } from 'src/app/services/toast.service'
import {
  UploadState,
  WebsocketStatusService,
} from 'src/app/services/websocket-status.service'
import { DocumentVersionDropdownComponent } from './document-version-dropdown.component'

describe('DocumentVersionDropdownComponent', () => {
  let component: DocumentVersionDropdownComponent
  let fixture: ComponentFixture<DocumentVersionDropdownComponent>
  let documentService: jest.Mocked<
    Pick<
      DocumentService,
      | 'deleteVersion'
      | 'getVersions'
      | 'mergeDocumentsAsVersions'
      | 'uploadVersion'
      | 'updateVersionLabel'
    >
  >
  let toastService: jest.Mocked<
    Pick<ToastService, 'show' | 'showError' | 'showInfo' | 'showSuccess'>
  >
  let finished$: Subject<{ taskId: string }>
  let failed$: Subject<{ taskId: string; message?: string }>
  let modalService: jest.Mocked<Pick<NgbModal, 'open'>>
  let permissionsService: jest.Mocked<
    Pick<PermissionsService, 'currentUserCan'>
  >

  beforeEach(async () => {
    finished$ = new Subject<{ taskId: string }>()
    failed$ = new Subject<{ taskId: string; message?: string }>()
    documentService = {
      deleteVersion: jest.fn(),
      getVersions: jest.fn(),
      mergeDocumentsAsVersions: jest.fn(),
      uploadVersion: jest.fn(),
      updateVersionLabel: jest.fn(),
    }
    modalService = { open: jest.fn() }
    toastService = {
      show: jest.fn(),
      showError: jest.fn(),
      showInfo: jest.fn(),
      showSuccess: jest.fn(),
    }
    permissionsService = {
      currentUserCan: jest.fn().mockReturnValue(true),
    }

    await TestBed.configureTestingModule({
      imports: [DocumentVersionDropdownComponent],
      providers: [
        DatePipe,
        {
          provide: DocumentService,
          useValue: documentService,
        },
        {
          provide: SettingsService,
          useValue: {
            get: () => null,
          },
        },
        {
          provide: ToastService,
          useValue: toastService,
        },
        {
          provide: NgbModal,
          useValue: modalService,
        },
        {
          provide: PermissionsService,
          useValue: permissionsService,
        },
        {
          provide: Router,
          useValue: { navigate: jest.fn() },
        },
        {
          provide: WebsocketStatusService,
          useValue: {
            onDocumentConsumptionFinished: () => finished$,
            onDocumentConsumptionFailed: () => failed$,
          },
        },
      ],
    }).compileComponents()

    fixture = TestBed.createComponent(DocumentVersionDropdownComponent)
    component = fixture.componentInstance
    component.documentId = 3
    component.selectedVersionId = 3
    component.versions = [
      {
        id: 3,
        is_root: true,
        checksum: 'aaaa',
      },
      {
        id: 10,
        is_root: false,
        checksum: 'bbbb',
      },
    ]
    fixture.detectChanges()
  })

  it('counts the original as version one and keeps gaps after deletions', () => {
    component.versions = [
      { id: 30, is_root: false, checksum: 'dddd', version_label: 'Signed' },
      { id: 20, is_root: false, version_index: 3, checksum: 'cccc' },
      { id: 10, is_root: false, version_index: 1, checksum: 'bbbb' },
      { id: 3, is_root: true, checksum: 'aaaa' },
    ]
    fixture.detectChanges()

    const labels = fixture.debugElement
      .queryAll(By.css('.version-label'))
      .map((el) => el.nativeElement.textContent.trim().replace(/\s+/g, ' '))
    expect(labels).toEqual([
      'Signed',
      'Version 4 (#20)',
      'Version 2 (#10)',
      'Original (#3)',
    ])
  })

  it('selectVersion should emit the selected id', () => {
    const emitSpy = jest.spyOn(component.versionSelected, 'emit')
    component.selectVersion(10)
    expect(emitSpy).toHaveBeenCalledWith(10)
  })

  it('deleteVersion should refresh versions and select fallback when deleting current selection', () => {
    const updatedVersions: DocumentVersionInfo[] = [
      { id: 3, is_root: true, checksum: 'aaaa' },
      { id: 20, is_root: false, checksum: 'cccc' },
    ]
    component.selectedVersionId = 10
    documentService.deleteVersion.mockReturnValue(
      of({ result: 'deleted', current_version_id: 3 })
    )
    documentService.getVersions.mockReturnValue(
      of({ id: 3, versions: updatedVersions } as any)
    )
    const versionsEmitSpy = jest.spyOn(component.versionsUpdated, 'emit')
    const selectedEmitSpy = jest.spyOn(component.versionSelected, 'emit')

    component.deleteVersion(10)

    expect(documentService.deleteVersion).toHaveBeenCalledWith(3, 10)
    expect(documentService.getVersions).toHaveBeenCalledWith(3)
    expect(versionsEmitSpy).toHaveBeenCalledWith(updatedVersions)
    expect(selectedEmitSpy).toHaveBeenCalledWith(3)
  })

  it('deleteVersion should show an error toast on failure', () => {
    const error = new Error('delete failed')
    documentService.deleteVersion.mockReturnValue(throwError(() => error))

    component.deleteVersion(10)

    expect(toastService.showError).toHaveBeenCalledWith(
      'Error deleting version',
      error
    )
  })

  it('should not show version delete buttons without document delete permission', () => {
    fixture.destroy()
    permissionsService.currentUserCan.mockReturnValue(false)
    fixture = TestBed.createComponent(DocumentVersionDropdownComponent)
    component = fixture.componentInstance
    component.documentId = 3
    component.selectedVersionId = 3
    component.userIsOwner = true
    component.userCanEdit = true
    component.versions = [
      { id: 3, is_root: true, checksum: 'aaaa' },
      { id: 10, is_root: false, checksum: 'bbbb' },
    ]

    fixture.detectChanges()

    expect(permissionsService.currentUserCan).toHaveBeenCalledWith(
      PermissionAction.Delete,
      PermissionType.Document
    )
    expect(
      fixture.debugElement.queryAll(By.css('pngx-confirm-button'))
    ).toHaveLength(0)
  })

  it('beginEditingVersion should set active row and draft label', () => {
    component.userCanEdit = true
    component.userIsOwner = true
    const version = {
      id: 10,
      is_root: false,
      checksum: 'bbbb',
      version_label: 'Current',
    } as DocumentVersionInfo

    component.beginEditingVersion(version)

    expect(component.editingVersionId).toEqual(10)
    expect(component.versionLabelDraft).toEqual('Current')
  })

  it('submitEditedVersionLabel should close editor without save if unchanged', () => {
    const version = {
      id: 10,
      is_root: false,
      checksum: 'bbbb',
      version_label: 'Current',
    } as DocumentVersionInfo
    const saveSpy = jest.spyOn(component, 'saveVersionLabel')
    component.editingVersionId = 10
    component.versionLabelDraft = '  Current  '

    component.submitEditedVersionLabel(version)

    expect(saveSpy).not.toHaveBeenCalled()
    expect(component.editingVersionId).toBeNull()
    expect(component.versionLabelDraft).toEqual('')
  })

  it('submitEditedVersionLabel should call saveVersionLabel when changed', () => {
    const version = {
      id: 10,
      is_root: false,
      checksum: 'bbbb',
      version_label: 'Current',
    } as DocumentVersionInfo
    const saveSpy = jest
      .spyOn(component, 'saveVersionLabel')
      .mockImplementation(() => {})
    component.editingVersionId = 10
    component.versionLabelDraft = '  Updated  '

    component.submitEditedVersionLabel(version)

    expect(saveSpy).toHaveBeenCalledWith(10, 'Updated')
    expect(component.editingVersionId).toBeNull()
  })

  it('saveVersionLabel should update the version and emit versionsUpdated', () => {
    documentService.updateVersionLabel.mockReturnValue(
      of({
        id: 10,
        version_label: 'Updated',
        is_root: false,
      } as any)
    )
    const emitSpy = jest.spyOn(component.versionsUpdated, 'emit')

    component.saveVersionLabel(10, 'Updated')

    expect(documentService.updateVersionLabel).toHaveBeenCalledWith(
      3,
      10,
      'Updated'
    )
    expect(emitSpy).toHaveBeenCalledWith([
      { id: 3, is_root: true, checksum: 'aaaa' },
      { id: 10, is_root: false, checksum: 'bbbb', version_label: 'Updated' },
    ])
    expect(component.savingVersionLabelId()).toBeNull()
  })

  it('saveVersionLabel should show error toast on failure', () => {
    const error = new Error('save failed')
    documentService.updateVersionLabel.mockReturnValue(throwError(() => error))

    component.saveVersionLabel(10, 'Updated')

    expect(toastService.showError).toHaveBeenCalledWith(
      'Error updating version label',
      error
    )
    expect(component.savingVersionLabelId()).toBeNull()
  })

  it('onVersionFileSelected should upload and update versions after websocket success', () => {
    // Newest first, as the API returns them
    const versions: DocumentVersionInfo[] = [
      { id: 20, is_root: false, checksum: 'cccc' },
      { id: 3, is_root: true, checksum: 'aaaa' },
    ]
    const file = new File(['test'], 'new-version.pdf', {
      type: 'application/pdf',
    })
    const input = document.createElement('input')
    Object.defineProperty(input, 'files', { value: [file] })
    component.newVersionLabel = '  Updated scan  '
    documentService.uploadVersion.mockReturnValue(
      of({ task_id: 'task-1' } as any)
    )
    documentService.getVersions.mockReturnValue(of({ id: 3, versions } as any))
    const versionsEmitSpy = jest.spyOn(component.versionsUpdated, 'emit')
    const selectedEmitSpy = jest.spyOn(component.versionSelected, 'emit')

    component.onVersionFileSelected({ target: input } as Event)
    finished$.next({ taskId: 'task-1' })

    expect(documentService.uploadVersion).toHaveBeenCalledWith(
      3,
      file,
      'Updated scan'
    )
    expect(toastService.showInfo).toHaveBeenCalled()
    expect(documentService.getVersions).toHaveBeenCalledWith(3)
    expect(versionsEmitSpy).toHaveBeenCalledWith(versions)
    expect(selectedEmitSpy).toHaveBeenCalledWith(20)
    expect(component.newVersionLabel).toEqual('')
    expect(component.versionUploadState()).toEqual(UploadState.Idle)
    expect(component.versionUploadError()).toBeNull()
  })

  it('onVersionFileSelected should render failed state after websocket failure', async () => {
    const file = new File(['test'], 'new-version.pdf', {
      type: 'application/pdf',
    })
    const input = document.createElement('input')
    Object.defineProperty(input, 'files', { value: [file] })
    documentService.uploadVersion.mockReturnValue(of('task-1'))

    component.onVersionFileSelected({ target: input } as Event)
    failed$.next({ taskId: 'task-1', message: 'processing failed' })
    await fixture.whenStable()

    expect(component.versionUploadState()).toEqual(UploadState.Failed)
    expect(component.versionUploadError()).toEqual('processing failed')
    expect(fixture.nativeElement.textContent).toContain('processing failed')
    expect(documentService.getVersions).not.toHaveBeenCalled()
  })

  it('onVersionFileSelected should fail when backend response has no task id', () => {
    const file = new File(['test'], 'new-version.pdf', {
      type: 'application/pdf',
    })
    const input = document.createElement('input')
    Object.defineProperty(input, 'files', { value: [file] })
    documentService.uploadVersion.mockReturnValue(of({} as any))

    component.onVersionFileSelected({ target: input } as Event)

    expect(component.versionUploadState()).toEqual(UploadState.Failed)
    expect(component.versionUploadError()).toEqual('Missing task ID.')
    expect(documentService.getVersions).not.toHaveBeenCalled()
  })

  it('onVersionFileSelected should show error when upload request fails', () => {
    const file = new File(['test'], 'new-version.pdf', {
      type: 'application/pdf',
    })
    const input = document.createElement('input')
    Object.defineProperty(input, 'files', { value: [file] })
    const error = new Error('upload failed')
    documentService.uploadVersion.mockReturnValue(throwError(() => error))

    component.onVersionFileSelected({ target: input } as Event)

    expect(component.versionUploadState()).toEqual(UploadState.Failed)
    expect(component.versionUploadError()).toEqual('upload failed')
    expect(toastService.showError).toHaveBeenCalledWith(
      'Error uploading new version',
      error
    )
  })

  it('ngOnChanges should clear upload status on document switch', () => {
    component.versionUploadState.set(UploadState.Failed)
    component.versionUploadError.set('something failed')
    component.editingVersionId = 10
    component.versionLabelDraft = 'draft'

    component.ngOnChanges({
      documentId: new SimpleChange(3, 4, false),
    })

    expect(component.versionUploadState()).toEqual(UploadState.Idle)
    expect(component.versionUploadError()).toBeNull()
    expect(component.editingVersionId).toBeNull()
    expect(component.versionLabelDraft).toEqual('')
  })

  it('addExistingDocumentAsVersion should queue with a label and wait to refresh versions', () => {
    jest.useFakeTimers()
    const confirmClicked = new Subject<number>()
    const modal = {
      componentInstance: {
        rootDocumentID: null,
        buttonsEnabled: signal(true),
        confirmClicked,
      },
      close: jest.fn(),
    }
    modalService.open.mockReturnValue(modal as any)
    documentService.mergeDocumentsAsVersions.mockReturnValue(
      of({ result: 'OK', task_id: 'versions-1' })
    )
    component.newVersionLabel = '  Imported  '
    const versionsEmitSpy = jest.spyOn(component.versionsUpdated, 'emit')
    const selectedEmitSpy = jest.spyOn(component.versionSelected, 'emit')

    component.addExistingDocumentAsVersion()
    expect(modal.componentInstance.rootDocumentID).toEqual(3)
    confirmClicked.next(2)

    expect(documentService.mergeDocumentsAsVersions).toHaveBeenCalledWith(
      [3, 2],
      3,
      'Imported'
    )
    expect(documentService.updateVersionLabel).not.toHaveBeenCalled()
    expect(documentService.getVersions).not.toHaveBeenCalled()
    expect(versionsEmitSpy).not.toHaveBeenCalled()
    expect(selectedEmitSpy).not.toHaveBeenCalled()
    expect(component.newVersionLabel).toEqual('')
    expect(modal.close).toHaveBeenCalled()
    jest.advanceTimersByTime(400)
    expect(toastService.show).toHaveBeenCalledWith(
      expect.objectContaining({
        content: 'Existing document queued to be added as a version.',
        actionName: 'View task',
      })
    )
    jest.useRealTimers()
  })
})
