import { TestBed } from '@angular/core/testing'

import {
  HttpClientTestingModule,
  HttpTestingController,
} from '@angular/common/http/testing'
import { environment } from 'src/environments/environment'
import { PaperlessTaskStatus } from '../data/paperless-task'
import { DocumentListViewService } from './document-list-view.service'
import { SavedViewService } from './rest/saved-view.service'
import { TaskNotificationService } from './task-notification.service'
import { Toast, ToastLevel, ToastService } from './toast.service'
import { TrashService } from './trash.service'

describe('TrashService', () => {
  let service: TrashService
  let httpTestingController: HttpTestingController
  let toastService: ToastService
  let documentListViewService: DocumentListViewService

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [HttpClientTestingModule],
    })
    service = TestBed.inject(TrashService)
    httpTestingController = TestBed.inject(HttpTestingController)
    toastService = TestBed.inject(ToastService)
    documentListViewService = TestBed.inject(DocumentListViewService)
  })

  it('should call correct endpoint for getTrash', () => {
    service.getTrash().subscribe()
    const req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}trash/?page=1`
    )
    expect(req.request.method).toEqual('GET')
  })

  it('should call correct endpoint for emptyTrash', () => {
    service.emptyTrash().subscribe()
    const req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}trash/`
    )
    expect(req.request.method).toEqual('POST')
    expect(req.request.body).toEqual({ action: 'empty' })

    service.emptyTrash([1, 2, 3]).subscribe()
    const req2 = httpTestingController.expectOne(
      `${environment.apiBaseUrl}trash/`
    )
    expect(req2.request.body).toEqual({
      action: 'empty',
      documents: [1, 2, 3],
    })
  })

  it('should call correct endpoint for restoreDocuments', () => {
    service.restoreDocuments([1, 2, 3]).subscribe()
    const req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}trash/`
    )
    expect(req.request.method).toEqual('POST')
    expect(req.request.body).toEqual({
      action: 'restore',
      documents: [1, 2, 3],
    })
  })

  it('should show a persistent moved to trash toast with undo', () => {
    let toasts: Toast[] = []
    toastService.getToasts().subscribe((t) => (toasts = [...t]))
    const reloadSpy = jest
      .spyOn(documentListViewService, 'reload')
      .mockImplementation(() => {})
    const savedViewService = TestBed.inject(SavedViewService)
    const refreshCountsSpy = jest.spyOn(
      savedViewService,
      'maybeRefreshDocumentCounts'
    )

    service.notifyMovedToTrash('Moved 2 document(s) to the trash', [1, 2])
    expect(toasts).toHaveLength(1)
    expect(toasts[0].actionName).toEqual('Undo')

    toasts[0].action()
    const req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}trash/`
    )
    expect(req.request.body).toEqual({ action: 'restore', documents: [1, 2] })
    req.flush('OK')
    expect(reloadSpy).toHaveBeenCalledWith(null, false)
    expect(refreshCountsSpy).toHaveBeenCalled()
    expect(toasts[0].content).toEqual('Document(s) restored')
  })

  it('should show an error if undo fails', () => {
    let toast: Toast
    toastService.getToasts().subscribe((t) => (toast = t[0]))
    const errorSpy = jest.spyOn(toastService, 'showError')

    service.notifyMovedToTrash('Moved "Invoice" to the trash', [1])
    toast.action()
    httpTestingController
      .expectOne(`${environment.apiBaseUrl}trash/`)
      .flush('error', { status: 500, statusText: 'Server Error' })
    expect(errorSpy).toHaveBeenCalled()
  })

  it('should not offer undo without document ids', () => {
    let toast: Toast
    toastService.getToasts().subscribe((t) => (toast = t[0]))

    service.notifyMovedToTrash('Moved 500 document(s) to the trash')
    expect(toast.content).toEqual('Moved 500 document(s) to the trash')
    expect(toast.action).toBeUndefined()
  })

  it('offers Undo only after the matching delete task succeeds', () => {
    let toasts: Toast[] = []
    toastService.getToasts().subscribe((t) => (toasts = [...t]))
    service.trackMovedToTrash('delete-1', 2, [1, 2])
    expect(toasts).toHaveLength(0)
    const notifications = TestBed.inject(TaskNotificationService)
    notifications.complete({
      task_id: 'other-delete',
      operation: 'delete',
      status: PaperlessTaskStatus.Success,
    })
    expect(toasts).toHaveLength(0)
    notifications.complete({
      task_id: 'delete-1',
      operation: 'delete',
      status: PaperlessTaskStatus.Success,
    })
    expect(toasts).toHaveLength(1)
    expect(toasts[0].actionName).toBe('Undo')
    toasts[0].action()
    const req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}trash/`
    )
    expect(req.request.body).toEqual({ action: 'restore', documents: [1, 2] })
  })

  it('handles completion before the queue response and does not offer Undo on failure', () => {
    let toasts: Toast[] = []
    toastService.getToasts().subscribe((t) => (toasts = [...t]))
    const notifications = TestBed.inject(TaskNotificationService)
    notifications.complete({
      task_id: 'delete-1',
      operation: 'delete',
      status: PaperlessTaskStatus.Success,
    })
    service.trackMovedToTrash('delete-1', 1, [1])
    expect(toasts[0].actionName).toBe('Undo')
    service.trackMovedToTrash('delete-2', 1, [2])
    notifications.complete({
      task_id: 'delete-2',
      operation: 'delete',
      status: PaperlessTaskStatus.Failure,
    })
    expect(toasts).toHaveLength(2)
    expect(toasts[0].level).toBe(ToastLevel.Error)
    expect(toasts[0].actionName).not.toBe('Undo')
  })
})
