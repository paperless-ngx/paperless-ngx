import { provideHttpClient, withInterceptorsFromDi } from '@angular/common/http'
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing'
import { TestBed } from '@angular/core/testing'
import { NgbModal } from '@ng-bootstrap/ng-bootstrap'
import { Subscription } from 'rxjs'
import { environment } from 'src/environments/environment'
import { ConfirmDialogComponent } from '../components/common/confirm-dialog/confirm-dialog.component'
import { OPEN_DOCUMENT_SERVICE } from '../data/storage-keys'
import { OpenDocumentsService } from './open-documents.service'

const documents = [
  {
    id: 1,
    title: 'Doc 1',
    content: 'some content',
    tags: [1, 2, 3],
    correspondent: 11,
    document_type: 3,
    storage_path: 8,
  },
  {
    id: 2,
    title: 'Doc 2',
    content: 'some content',
  },
  {
    id: 3,
    title: 'Doc 3',
    content: 'some content',
  },
  {
    id: 4,
    title: 'Doc 4',
    content: 'some content',
  },
  {
    id: 5,
    title: 'Doc 5',
    content: 'some content',
  },
  {
    id: 6,
    title: 'Doc 6',
    content: 'some content',
  },
]

describe('OpenDocumentsService', () => {
  let httpTestingController: HttpTestingController
  let openDocumentsService: OpenDocumentsService
  let modalService: NgbModal
  let subscriptions: Subscription[] = []

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [ConfirmDialogComponent],
      providers: [
        OpenDocumentsService,
        NgbModal,
        provideHttpClient(withInterceptorsFromDi()),
        provideHttpClientTesting(),
      ],
    })

    sessionStorage.clear()
    httpTestingController = TestBed.inject(HttpTestingController)
    openDocumentsService = TestBed.inject(OpenDocumentsService)
    modalService = TestBed.inject(NgbModal)
  })

  afterEach(() => {
    httpTestingController.verify()
  })

  afterAll(() => {
    subscriptions?.forEach((subscription) => {
      subscription.unsubscribe()
    })
  })

  it('should open documents', () => {
    subscriptions.push(
      openDocumentsService.openDocument(documents[0]).subscribe()
    )
    expect(openDocumentsService.getOpenDocuments()).toHaveLength(1)
    const doc = openDocumentsService.getOpenDocument(documents[0].id)
    expect(doc.id).toEqual(documents[0].id)
  })

  it('should limit number of open documents', () => {
    subscriptions.push(
      openDocumentsService.openDocument(documents[0]).subscribe()
    )
    subscriptions.push(
      openDocumentsService.openDocument(documents[1]).subscribe()
    )
    subscriptions.push(
      openDocumentsService.openDocument(documents[2]).subscribe()
    )
    subscriptions.push(
      openDocumentsService.openDocument(documents[3]).subscribe()
    )
    subscriptions.push(
      openDocumentsService.openDocument(documents[4]).subscribe()
    )
    subscriptions.push(
      openDocumentsService.openDocument(documents[5]).subscribe()
    )
    expect(openDocumentsService.getOpenDocuments()).toHaveLength(5)
  })

  it('should close documents', () => {
    openDocumentsService.closeDocument({ id: 999 } as any)
    subscriptions.push(
      openDocumentsService.openDocument(documents[0]).subscribe()
    )
    expect(openDocumentsService.getOpenDocuments()).toHaveLength(1)
    openDocumentsService.closeDocument(documents[0])
    expect(openDocumentsService.getOpenDocuments()).toHaveLength(0)
    subscriptions.push(
      openDocumentsService.openDocument(documents[0]).subscribe()
    )
    subscriptions.push(
      openDocumentsService.openDocument(documents[1]).subscribe()
    )
    expect(openDocumentsService.getOpenDocuments()).toHaveLength(2)
    subscriptions.push(openDocumentsService.closeAll().subscribe())
  })

  it('should allow set dirty status, warn on close', () => {
    subscriptions.push(
      openDocumentsService.openDocument(documents[0]).subscribe()
    )
    openDocumentsService.setDirty({ id: 999 }, true) // coverage
    openDocumentsService.setDirty(documents[0], false)
    expect(openDocumentsService.hasDirty()).toBeFalsy()
    openDocumentsService.setDirty(documents[0], true)
    expect(openDocumentsService.hasDirty()).toBeTruthy()
    expect(openDocumentsService.isDirty(documents[0])).toBeTruthy()
    let openModal
    modalService.activeInstances.subscribe((instances) => {
      openModal = instances[0]
    })
    const modalSpy = jest.spyOn(modalService, 'open')
    subscriptions.push(
      openDocumentsService.closeDocument(documents[0]).subscribe()
    )
    expect(modalSpy).toHaveBeenCalled()
    openModal.componentInstance.confirmClicked.next()
  })

  it('should allow set dirty status, warn on closeAll', () => {
    subscriptions.push(
      openDocumentsService.openDocument(documents[0]).subscribe()
    )
    subscriptions.push(
      openDocumentsService.openDocument(documents[1]).subscribe()
    )
    openDocumentsService.setDirty(documents[0], true)
    expect(openDocumentsService.hasDirty()).toBeTruthy()
    let openModal
    modalService.activeInstances.subscribe((instances) => {
      openModal = instances[0]
    })
    const modalSpy = jest.spyOn(modalService, 'open')
    subscriptions.push(openDocumentsService.closeAll().subscribe())
    expect(modalSpy).toHaveBeenCalled()
    openModal.componentInstance.confirmClicked.next()
  })

  it('should load open documents from localStorage', () => {
    sessionStorage.setItem(
      OPEN_DOCUMENT_SERVICE.DOCUMENTS,
      JSON.stringify(documents)
    )
    openDocumentsService.load()
    expect(openDocumentsService.getOpenDocuments()).toHaveLength(
      documents.length
    )
  })

  it('should remove open documents from localStorage on error', () => {
    sessionStorage.setItem(OPEN_DOCUMENT_SERVICE.DOCUMENTS, 'hello world')
    openDocumentsService.load()
    expect(openDocumentsService.getOpenDocuments()).toHaveLength(0)
    expect(sessionStorage.getItem(OPEN_DOCUMENT_SERVICE.DOCUMENTS)).toBeNull()
  })

  it('should save open documents to localStorage', () => {
    subscriptions.push(
      openDocumentsService.openDocument(documents[0]).subscribe()
    )
    subscriptions.push(
      openDocumentsService.openDocument(documents[1]).subscribe()
    )
    subscriptions.push(
      openDocumentsService.openDocument(documents[2]).subscribe()
    )
    openDocumentsService.save()
    const localStorageDocs = JSON.parse(
      sessionStorage.getItem(OPEN_DOCUMENT_SERVICE.DOCUMENTS)
    )
    const { content, ...withoutContent } = documents[0]
    expect(localStorageDocs).toContainEqual(withoutContent)
    expect(localStorageDocs.map((doc) => doc.id)).toEqual([
      documents[2].id,
      documents[1].id,
      documents[0].id,
    ])
  })

  it('should only save content to sessionStorage when it was edited', () => {
    const doc = { ...documents[0], content: 'a'.repeat(1000000) }
    const consoleSpy = jest.spyOn(console, 'error').mockImplementation()
    subscriptions.push(openDocumentsService.openDocument(doc).subscribe())
    expect(consoleSpy).not.toHaveBeenCalled()
    expect(
      JSON.parse(sessionStorage.getItem(OPEN_DOCUMENT_SERVICE.DOCUMENTS))[0]
        .content
    ).toBeUndefined()
    expect(openDocumentsService.getOpenDocument(doc.id).content).toEqual(
      doc.content
    )

    openDocumentsService.getOpenDocument(doc.id).content = 'edited'
    openDocumentsService.setDirty(doc, true, { content: 'edited' })
    expect(
      JSON.parse(sessionStorage.getItem(OPEN_DOCUMENT_SERVICE.DOCUMENTS))[0]
        .content
    ).toEqual('edited')
  })

  it('should refresh documents', () => {
    subscriptions.push(
      openDocumentsService.openDocument(documents[1]).subscribe()
    )
    openDocumentsService.refreshDocument(documents[1].id)
    const req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/${documents[1].id}/?full_perms=true`
    )
    expect(req.request.method).toEqual('GET')
    req.flush(documents[1])
    expect(openDocumentsService.getOpenDocuments()).toHaveLength(1)
  })

  it('should refresh documents in place and keep unsaved edits', () => {
    const openDoc = { ...documents[0] }
    subscriptions.push(openDocumentsService.openDocument(openDoc).subscribe())
    openDoc.title = 'Unsaved title'
    openDocumentsService.setDirty(openDoc, true, { title: openDoc.title })

    openDocumentsService.refreshDocument(openDoc.id)
    httpTestingController
      .expectOne(
        `${environment.apiBaseUrl}documents/${openDoc.id}/?full_perms=true`
      )
      .flush({ ...documents[0], tags: [4] })

    const refreshed = openDocumentsService.getOpenDocument(openDoc.id)
    expect(refreshed).toBe(openDoc)
    expect(refreshed.title).toEqual('Unsaved title')
    expect(refreshed.tags).toEqual([4])
  })

  it('keeps documents open after a network error during refresh', () => {
    subscriptions.push(
      openDocumentsService.openDocument(documents[1]).subscribe()
    )
    openDocumentsService.refreshDocument(documents[1].id)
    const req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/${documents[1].id}/?full_perms=true`
    )
    expect(req.request.method).toEqual('GET')
    req.error(new ErrorEvent('timeout'))
    expect(openDocumentsService.getOpenDocument(documents[1].id)).toBe(
      documents[1]
    )
  })

  it.each([500, 403])(
    'keeps documents open after HTTP %s during refresh',
    (status) => {
      const doc = { ...documents[0] }
      openDocumentsService.openDocument(doc).subscribe()
      openDocumentsService.refreshDocument(doc.id)
      httpTestingController
        .expectOne(
          `${environment.apiBaseUrl}documents/${doc.id}/?full_perms=true`
        )
        .flush({}, { status, statusText: 'Error' })
      expect(openDocumentsService.getOpenDocument(doc.id)).toBe(doc)
    }
  )

  it('preserves unsaved edits when a refreshed document no longer exists', () => {
    const doc = { ...documents[0], title: 'Unsaved title' }
    openDocumentsService.openDocument(doc).subscribe()
    openDocumentsService.setDirty(doc, true, { title: doc.title })
    openDocumentsService.refreshDocument(doc.id)
    httpTestingController
      .expectOne(
        `${environment.apiBaseUrl}documents/${doc.id}/?full_perms=true`
      )
      .flush({}, { status: 404, statusText: 'Not Found' })
    expect(openDocumentsService.getOpenDocument(doc.id)).toBe(doc)
    expect(openDocumentsService.isDirty(doc)).toBe(true)
    expect(
      JSON.parse(sessionStorage.getItem(OPEN_DOCUMENT_SERVICE.DOCUMENTS))[0]
        .title
    ).toBe('Unsaved title')
  })

  it('removes only the missing document when tab positions change during refresh', () => {
    const first = { ...documents[0] }
    const second = { ...documents[1] }
    openDocumentsService.openDocument(first).subscribe()
    openDocumentsService.openDocument(second).subscribe()
    openDocumentsService.refreshDocument(first.id)
    openDocumentsService.refreshDocument(second.id)
    const firstRequest = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/${first.id}/?full_perms=true`
    )
    const secondRequest = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/${second.id}/?full_perms=true`
    )
    openDocumentsService.closeDocument(second).subscribe()
    firstRequest.flush({}, { status: 404, statusText: 'Not Found' })
    expect(openDocumentsService.getOpenDocuments()).toHaveLength(0)
    openDocumentsService.openDocument(first).subscribe()
    secondRequest.flush({}, { status: 404, statusText: 'Not Found' })
    expect(openDocumentsService.getOpenDocuments()).toEqual([first])
  })

  it('should log error on sessionStorage save', () => {
    const doc = { ...documents[0] }
    const consoleSpy = jest.spyOn(console, 'error').mockImplementation()
    subscriptions.push(openDocumentsService.openDocument(doc).subscribe())
    const content = 'a'.repeat(1000000)
    openDocumentsService.getOpenDocument(doc.id).content = content
    openDocumentsService.setDirty(doc, true, { content })
    expect(consoleSpy).toHaveBeenCalled()
  })

  it('should set dirty status with changed fields', () => {
    subscriptions.push(
      openDocumentsService.openDocument(documents[0]).subscribe()
    )
    const changedFields = { title: 'foo', content: 'bar' }
    openDocumentsService.setDirty(documents[0], true, changedFields)
    expect(
      openDocumentsService.getOpenDocument(documents[0].id).__changedFields
    ).toEqual(['title', 'content'])
  })
})
