import { provideHttpClient, withInterceptorsFromDi } from '@angular/common/http'
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing'
import { TestBed } from '@angular/core/testing'
import { Params, Router, convertToParamMap } from '@angular/router'
import { RouterTestingModule } from '@angular/router/testing'
import { Subscription } from 'rxjs'
import { routes } from 'src/app/app-routing.module'
import { environment } from 'src/environments/environment'
import { ConfirmDialogComponent } from '../components/common/confirm-dialog/confirm-dialog.component'
import {
  DEFAULT_DISPLAY_FIELDS,
  DisplayField,
  DisplayMode,
} from '../data/document'
import { FilterRule } from '../data/filter-rule'
import {
  FILTER_HAS_TAGS_ALL,
  FILTER_HAS_TAGS_ANY,
} from '../data/filter-rule-type'
import { SavedView } from '../data/saved-view'
import { DOCUMENT_LIST_SERVICE } from '../data/storage-keys'
import { SETTINGS_KEYS } from '../data/ui-settings'
import { PermissionsGuard } from '../guards/permissions.guard'
import { DocumentListViewService } from './document-list-view.service'
import { SettingsService } from './settings.service'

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
const full_results = {
  count: documents.length,
  results: documents,
}

const tags__id__all = '9'
const filterRules: FilterRule[] = [
  {
    rule_type: FILTER_HAS_TAGS_ALL,
    value: tags__id__all,
  },
]

const view: SavedView = {
  id: 3,
  name: 'Saved View',
  sort_field: 'added',
  sort_reverse: true,
  filter_rules: filterRules,
}

describe('DocumentListViewService', () => {
  let httpTestingController: HttpTestingController
  let documentListViewService: DocumentListViewService
  let subscriptions: Subscription[] = []
  let router: Router
  let settingsService: SettingsService

  beforeEach(() => {
    TestBed.configureTestingModule({
      teardown: { destroyAfterEach: true },
      imports: [RouterTestingModule.withRoutes(routes), ConfirmDialogComponent],
      providers: [
        DocumentListViewService,
        PermissionsGuard,
        SettingsService,
        provideHttpClient(withInterceptorsFromDi()),
        provideHttpClientTesting(),
      ],
    })

    sessionStorage.clear()
    httpTestingController = TestBed.inject(HttpTestingController)
    documentListViewService = TestBed.inject(DocumentListViewService)
    settingsService = TestBed.inject(SettingsService)
    router = TestBed.inject(Router)
    jest.spyOn(router, 'navigate').mockResolvedValue(true)
  })

  afterEach(() => {
    documentListViewService.cancelPending()
    httpTestingController.verify()
    sessionStorage.clear()
  })

  afterAll(() => {
    subscriptions?.forEach((subscription) => {
      subscription.unsubscribe()
    })
  })

  it.each([false, true])(
    'preserves the current route on a background refresh (saved view: %s)',
    (savedView) => {
      if (savedView) documentListViewService.activateSavedView(view)
      const navigate = jest.mocked(router.navigate)
      navigate.mockClear()
      documentListViewService.reload(null, false)
      httpTestingController
        .expectOne((req) => req.url === `${environment.apiBaseUrl}documents/`)
        .flush(full_results)
      expect(documentListViewService.documents).toEqual(full_results.results)
      expect(navigate).not.toHaveBeenCalled()
    }
  )

  it('preserves the route when a background refresh falls back to the first page', () => {
    jest
      .spyOn(documentListViewService, 'saveDocumentListView')
      .mockImplementation(() => {})
    documentListViewService.currentPage = 2
    httpTestingController
      .expectOne((req) => req.url === `${environment.apiBaseUrl}documents/`)
      .flush(full_results)
    const navigate = jest.mocked(router.navigate)
    navigate.mockClear()
    documentListViewService.reload(null, false)
    httpTestingController
      .expectOne((req) => req.url === `${environment.apiBaseUrl}documents/`)
      .flush('Not found', { status: 404, statusText: 'Not found' })
    httpTestingController
      .expectOne((req) => req.url === `${environment.apiBaseUrl}documents/`)
      .flush(full_results)
    expect(documentListViewService.currentPage).toBe(1)
    expect(navigate).not.toHaveBeenCalled()
  })

  it('should reload the list', () => {
    expect(documentListViewService.currentPage).toEqual(1)
    documentListViewService.reload()
    const req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=-created&truncate_content=true&include_selection_data=true`
    )
    expect(req.request.method).toEqual('GET')
    req.flush(full_results)
    expect(req.request.method).toEqual('GET')
    expect(documentListViewService.isReloading).toBeFalsy()
    expect(documentListViewService.activeSavedViewId).toBeNull()
    expect(documentListViewService.activeSavedViewTitle).toBeNull()
    expect(documentListViewService.collectionSize).toEqual(documents.length)
    expect(documentListViewService.getLastPage()).toEqual(1)
  })

  it('should handle error on page request out of range', () => {
    documentListViewService.currentPage = 50
    let req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=50&page_size=50&ordering=-created&truncate_content=true&include_selection_data=true`
    )
    expect(req.request.method).toEqual('GET')
    req.flush([], { status: 404, statusText: 'Unexpected error' })
    req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=-created&truncate_content=true&include_selection_data=true`
    )
    expect(req.request.method).toEqual('GET')
    expect(documentListViewService.currentPage).toEqual(1)
  })

  it('should handle object error on filtering request', () => {
    documentListViewService.currentPage = 1
    const tags__id__in = 'hello'
    const filterRulesAny = [
      {
        rule_type: FILTER_HAS_TAGS_ANY,
        value: tags__id__in,
      },
    ]
    documentListViewService.setFilterRules(filterRulesAny)
    let req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=-created&truncate_content=true&include_selection_data=true&tags__id__in=${tags__id__in}`
    )
    expect(req.request.method).toEqual('GET')
    req.flush(
      { archive_serial_number: 'hello' },
      { status: 404, statusText: 'Unexpected error' }
    )
    req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=-created&truncate_content=true&include_selection_data=true`
    )
    expect(req.request.method).toEqual('GET')
    // reset the list
    documentListViewService.setFilterRules([])
    req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=-created&truncate_content=true&include_selection_data=true`
    )
  })

  it('should handle object error on filtering request for custom field sorts', () => {
    documentListViewService.currentPage = 1
    documentListViewService.sortField = 'custom_field_999'
    let req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=-custom_field_999&truncate_content=true&include_selection_data=true`
    )
    expect(req.request.method).toEqual('GET')
    req.flush(
      { custom_field_999: ['Custom field not found'] },
      { status: 400, statusText: 'Unexpected error' }
    )
    // resets itself
    req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=-created&truncate_content=true&include_selection_data=true`
    )
  })

  it('should handle string error on filtering request', () => {
    documentListViewService.currentPage = 1
    const tags__id__in = 'hello'
    const filterRulesAny = [
      {
        rule_type: FILTER_HAS_TAGS_ANY,
        value: tags__id__in,
      },
    ]
    documentListViewService.setFilterRules(filterRulesAny)
    let req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=-created&truncate_content=true&include_selection_data=true&tags__id__in=${tags__id__in}`
    )
    expect(req.request.method).toEqual('GET')
    req.flush('Generic error', { status: 404, statusText: 'Unexpected error' })
    expect(documentListViewService.error).toEqual('Generic error')
    // reset the list
    documentListViewService.setFilterRules([])
    req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=-created&truncate_content=true&include_selection_data=true`
    )
  })

  it('should support setting sort', () => {
    expect(documentListViewService.sortField).toEqual('created')
    expect(documentListViewService.sortReverse).toBeTruthy()
    documentListViewService.setSort('added', false)
    let req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=added&truncate_content=true&include_selection_data=true`
    )
    expect(req.request.method).toEqual('GET')
    expect(documentListViewService.sortField).toEqual('added')
    expect(documentListViewService.sortReverse).toBeFalsy()

    documentListViewService.sortField = 'created'
    req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=created&truncate_content=true&include_selection_data=true`
    )
    expect(documentListViewService.sortField).toEqual('created')
    documentListViewService.sortReverse = true
    req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=-created&truncate_content=true&include_selection_data=true`
    )
    expect(req.request.method).toEqual('GET')
    expect(documentListViewService.sortReverse).toBeTruthy()
  })

  it('restores only known list view state fields from local storage', () => {
    try {
      localStorage.setItem(
        DOCUMENT_LIST_SERVICE.CURRENT_VIEW_CONFIG,
        '{"currentPage":3,"sortField":"title","sortReverse":false,"__proto__":{"polluted":true},"injected":"ignored"}'
      )

      const restoredService = TestBed.runInInjectionContext(
        () => new DocumentListViewService()
      )

      expect(restoredService.currentPage).toEqual(3)
      expect(restoredService.sortField).toEqual('title')
      expect(restoredService.sortReverse).toBeFalsy()
      expect(
        (restoredService as any).activeListViewState.injected
      ).toBeUndefined()
      expect(({} as any).polluted).toBeUndefined()
    } finally {
      localStorage.removeItem(DOCUMENT_LIST_SERVICE.CURRENT_VIEW_CONFIG)
    }
  })

  it('should load from query params', () => {
    expect(documentListViewService.currentPage).toEqual(1)
    const page = 2
    const sort = 'added'
    const reverse = true
    const params: Params = {
      page,
      sort,
      reverse,
    }
    documentListViewService.loadFromQueryParams(convertToParamMap(params))
    const req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=${page}&page_size=${
        documentListViewService.pageSize
      }&ordering=${reverse ? '-' : ''}${sort}&truncate_content=true&include_selection_data=true`
    )
    expect(req.request.method).toEqual('GET')
    expect(documentListViewService.currentPage).toEqual(page)
    expect(documentListViewService.filterRules).toEqual([])
  })

  it('should load filter rules from query params', () => {
    const sort = 'added'
    const reverse = true
    const params: Params = {
      sort,
      reverse,
      tags__id__all,
    }
    documentListViewService.loadFromQueryParams(convertToParamMap(params))
    let req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=${documentListViewService.currentPage}&page_size=${documentListViewService.pageSize}&ordering=-added&truncate_content=true&include_selection_data=true&tags__id__all=${tags__id__all}`
    )
    expect(req.request.method).toEqual('GET')
    expect(documentListViewService.filterRules).toEqual([
      {
        rule_type: FILTER_HAS_TAGS_ALL,
        value: tags__id__all,
      },
    ])
    req.flush(full_results)
  })

  it('should use filter rules to update query params', () => {
    documentListViewService.setFilterRules(filterRules)
    const req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=${documentListViewService.currentPage}&page_size=${documentListViewService.pageSize}&ordering=-created&truncate_content=true&include_selection_data=true&tags__id__all=${tags__id__all}`
    )
    expect(req.request.method).toEqual('GET')
  })

  it('should support setting filter rules and resetting to page one', () => {
    documentListViewService.currentPage = 2
    let req = httpTestingController.expectOne((request) =>
      request.urlWithParams.startsWith(
        `${environment.apiBaseUrl}documents/?page=2&page_size=50&ordering=-created&truncate_content=true&include_selection_data=true`
      )
    )
    expect(req.request.method).toEqual('GET')
    req.flush(full_results)

    documentListViewService.setFilterRules(filterRules, true)

    const filteredReqs = httpTestingController.match(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=-created&truncate_content=true&include_selection_data=true&tags__id__all=${tags__id__all}`
    )
    expect(filteredReqs).toHaveLength(1)
    filteredReqs[0].flush(full_results)
    expect(documentListViewService.currentPage).toEqual(1)
  })

  it('should support quick filter', () => {
    documentListViewService.quickFilter(filterRules)
    const req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=${documentListViewService.currentPage}&page_size=${documentListViewService.pageSize}&ordering=-created&truncate_content=true&include_selection_data=true&tags__id__all=${tags__id__all}`
    )
    expect(req.request.method).toEqual('GET')
  })

  it('should support loading saved view', () => {
    const routerSpy = jest.spyOn(router, 'navigate')
    documentListViewService.activateSavedView(view)
    expect(routerSpy).toHaveBeenCalledWith(['view', view.id])
    documentListViewService.activateSavedView(null)
  })

  it('should support loading saved view view query params', () => {
    const page = 2
    const params: Params = {
      view: view.id,
      page,
    }
    documentListViewService.activateSavedViewWithQueryParams(
      view,
      convertToParamMap(params)
    )
    let req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=${page}&page_size=${documentListViewService.pageSize}&ordering=-added&truncate_content=true&include_selection_data=true&tags__id__all=${tags__id__all}`
    )
    expect(req.request.method).toEqual('GET')
    // reset the list
    documentListViewService.currentPage = 1
    req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=-added&truncate_content=true&include_selection_data=true&tags__id__all=9`
    )
    documentListViewService.setFilterRules([])
    req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=-added&truncate_content=true&include_selection_data=true`
    )
    documentListViewService.sortField = 'created'
    req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=-created&truncate_content=true&include_selection_data=true`
    )
    documentListViewService.activateSavedView(null)
  })

  it('should support activating saved view with pre-fetched documents', () => {
    const routerSpy = jest.spyOn(router, 'navigate')
    routerSpy.mockClear()
    documentListViewService.activateSavedViewWithDocuments(
      view,
      documents.slice(0, 2),
      documents.length,
      2
    )
    // no navigation, no reload
    expect(routerSpy).not.toHaveBeenCalled()
    httpTestingController.expectNone(
      (req) => req.url === `${environment.apiBaseUrl}documents/`
    )
    expect(documentListViewService.activeSavedViewId).toEqual(view.id)
    expect(documentListViewService.activeSavedViewTitle).toEqual(view.name)
    expect(documentListViewService.documents).toEqual(documents.slice(0, 2))
    expect(documentListViewService.collectionSize).toEqual(documents.length)
    expect(documentListViewService.currentPage).toEqual(1)
    expect(documentListViewService.pageSize).toEqual(2)
    expect(documentListViewService.hasNext(documents[0].id)).toBeTruthy()

    let nextDocId: number
    documentListViewService
      .getNext(documents[1].id)
      .subscribe((docId) => (nextDocId = docId))
    // crossing the page uses the view's sort + filters and the given page size
    // (the currentPage setter reloads too, so the first request is cancelled)
    const reqs = httpTestingController.match(
      `${environment.apiBaseUrl}documents/?page=2&page_size=2&ordering=-added&truncate_content=true&include_selection_data=true&tags__id__all=${tags__id__all}`
    )
    expect(reqs.length).toBeGreaterThan(0)
    reqs[reqs.length - 1].flush({
      count: documents.length,
      results: documents.slice(2, 4),
    })
    expect(nextDocId).toEqual(documents[2].id)
    documentListViewService.activateSavedView(null)
  })

  it('should support navigating next / previous', () => {
    documentListViewService.setFilterRules([])
    let req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=-created&truncate_content=true&include_selection_data=true`
    )
    expect(documentListViewService.currentPage).toEqual(1)
    documentListViewService.pageSize = 3
    req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=3&ordering=-created&truncate_content=true&include_selection_data=true`
    )
    expect(req.request.method).toEqual('GET')
    req.flush({
      count: 3,
      results: documents.slice(0, 3),
    })
    expect(documentListViewService.hasNext(documents[0].id)).toBeTruthy()
    expect(documentListViewService.hasPrevious(documents[0].id)).toBeFalsy()
    documentListViewService.getNext(documents[0].id).subscribe((docId) => {
      expect(docId).toEqual(documents[1].id)
    })
    documentListViewService.getNext(documents[2].id).subscribe((docId) => {
      expect(docId).toEqual(documents[3].id)
      expect(documentListViewService.currentPage).toEqual(2)
    })
    documentListViewService.getPrevious(documents[3].id).subscribe((docId) => {
      expect(docId).toEqual(documents[2].id)
      expect(documentListViewService.currentPage).toEqual(1)
    })
  })

  it('should not return next doc when documents is null', () => {
    jest
      .spyOn(documentListViewService, 'documents', 'get')
      .mockReturnValue(null)
    const complete = jest.fn()
    documentListViewService.getNext(1).subscribe({
      next: () => fail('Observable should not emit any value'),
      complete: complete(),
    })
    expect(complete).toHaveBeenCalled()
  })

  it('should return next doc when exists', () => {
    jest
      .spyOn(documentListViewService, 'documents', 'get')
      .mockReturnValue(documents)
    const next = jest.fn()
    documentListViewService.getNext(3).subscribe({
      next: (id) => next(id),
      complete: () => {},
    })
    expect(next).toHaveBeenCalledWith(4)
  })

  it('should increase page on get next doc if needed', () => {
    jest
      .spyOn(documentListViewService, 'documents', 'get')
      .mockReturnValue(documents)
    expect(documentListViewService.currentPage).toEqual(1)
    documentListViewService.pageSize = 3
    httpTestingController.match(
      `${environment.apiBaseUrl}documents/?page=1&page_size=3&ordering=-created&truncate_content=true&include_selection_data=true`
    )
    jest
      .spyOn(documentListViewService, 'getLastPage')
      .mockReturnValue(Math.ceil(documents.length / 3))
    const reloadSpy = jest.spyOn(documentListViewService, 'reload')
    documentListViewService
      .getNext(documents[documents.length - 1].id)
      .subscribe({
        next: () => {},
        complete: () => {},
      })
    expect(reloadSpy).toHaveBeenCalled()
    expect(documentListViewService.currentPage).toEqual(2)
    const reqs = httpTestingController.match(
      `${environment.apiBaseUrl}documents/?page=2&page_size=3&ordering=-created&truncate_content=true&include_selection_data=true`
    )
    expect(reqs.length).toBeGreaterThan(0)
  })

  it('should not return previous doc when documents is null', () => {
    jest
      .spyOn(documentListViewService, 'documents', 'get')
      .mockReturnValue(null)
    const complete = jest.fn()
    documentListViewService.getPrevious(1).subscribe({
      next: () => fail('Observable should not emit any value'),
      complete: complete(),
    })
    expect(complete).toHaveBeenCalled()
  })

  it('should return previous doc when exists', () => {
    jest
      .spyOn(documentListViewService, 'documents', 'get')
      .mockReturnValue(documents)
    const next = jest.fn()
    documentListViewService.getPrevious(3).subscribe({
      next: (id) => next(id),
      complete: () => {},
    })
    expect(next).toHaveBeenCalledWith(2)
  })

  it('should decrease page on get previous doc if needed', () => {
    jest
      .spyOn(documentListViewService, 'documents', 'get')
      .mockReturnValue(documents)
    documentListViewService.currentPage = 2
    httpTestingController.match(
      `${environment.apiBaseUrl}documents/?page=2&page_size=50&ordering=-created&truncate_content=true&include_selection_data=true`
    )
    documentListViewService.pageSize = 3
    httpTestingController.match(
      `${environment.apiBaseUrl}documents/?page=2&page_size=3&ordering=-created&truncate_content=true&include_selection_data=true`
    )
    const reloadSpy = jest.spyOn(documentListViewService, 'reload')
    documentListViewService.getPrevious(1).subscribe({
      next: () => {},
      complete: () => {},
    })
    expect(reloadSpy).toHaveBeenCalled()
    expect(documentListViewService.currentPage).toEqual(1)
    const reqs = httpTestingController.match(
      `${environment.apiBaseUrl}documents/?page=1&page_size=3&ordering=-created&truncate_content=true&include_selection_data=true`
    )
    expect(reqs.length).toBeGreaterThan(0)
  })

  it('should update page size from settings', () => {
    settingsService.set(SETTINGS_KEYS.DOCUMENT_LIST_SIZE, 10)
    expect(documentListViewService.pageSize).toEqual(10)
  })

  it('should support select a document', () => {
    documentListViewService.reload()
    const req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=-created&truncate_content=true&include_selection_data=true`
    )
    expect(req.request.method).toEqual('GET')
    req.flush(full_results)
    documentListViewService.toggleSelected(documents[0])
    expect(documentListViewService.isSelected(documents[0])).toBeTruthy()
    documentListViewService.toggleSelected(documents[0])
    expect(documentListViewService.isSelected(documents[0])).toBeFalsy()
  })

  it('should support select all', () => {
    documentListViewService.reload()
    const reloadReq = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=-created&truncate_content=true&include_selection_data=true`
    )
    expect(reloadReq.request.method).toEqual('GET')
    reloadReq.flush(full_results)

    documentListViewService.selectAll()
    expect(documentListViewService.allSelected).toBeTruthy()
    expect(documentListViewService.selectedCount).toEqual(documents.length)
    expect(documentListViewService.selected.size).toEqual(documents.length)
    expect(documentListViewService.isSelected(documents[0])).toBeTruthy()
    documentListViewService.selectNone()
  })

  it('should support select page', () => {
    documentListViewService.pageSize = 3
    const req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=3&ordering=-created&truncate_content=true&include_selection_data=true`
    )
    expect(req.request.method).toEqual('GET')
    req.flush({
      count: 3,
      results: documents.slice(0, 3),
    })
    documentListViewService.selectPage()
    expect(documentListViewService.selected.size).toEqual(3)
    expect(documentListViewService.isSelected(documents[5])).toBeFalsy()
  })

  it('should support select range', () => {
    documentListViewService.reload()
    const req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=-created&truncate_content=true&include_selection_data=true`
    )
    expect(req.request.method).toEqual('GET')
    req.flush(full_results)
    documentListViewService.toggleSelected(documents[0])
    expect(documentListViewService.isSelected(documents[0])).toBeTruthy()
    documentListViewService.selectRangeTo(documents[2])
    expect(documentListViewService.isSelected(documents[1])).toBeTruthy()
    documentListViewService.selectRangeTo(documents[4])
    expect(documentListViewService.isSelected(documents[3])).toBeTruthy()
  })

  it('should exclude a toggled document while keeping all-selected mode', () => {
    documentListViewService.reload()
    const req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=-created&truncate_content=true&include_selection_data=true`
    )
    req.flush(full_results)

    documentListViewService.selectAll()
    expect(documentListViewService.allSelected).toBeTruthy()

    documentListViewService.toggleSelected(documents[0])

    expect(documentListViewService.allSelected).toBeTruthy()
    expect(documentListViewService.excluded).toEqual(new Set([documents[0].id]))
    expect(documentListViewService.selectedCount).toEqual(documents.length - 1)
    expect(documentListViewService.isSelected(documents[0])).toBeFalsy()

    documentListViewService.toggleSelected(documents[0])

    expect(documentListViewService.excluded.size).toEqual(0)
    expect(documentListViewService.selectedCount).toEqual(documents.length)
    expect(documentListViewService.isSelected(documents[0])).toBeTruthy()
  })

  it('should preserve exclusions across pages', () => {
    documentListViewService.pageSize = 3
    let req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=3&ordering=-created&truncate_content=true&include_selection_data=true`
    )
    req.flush({ count: documents.length, results: documents.slice(0, 3) })

    documentListViewService.selectAll()
    documentListViewService.toggleSelected(documents[0])
    documentListViewService.currentPage = 2
    req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=2&page_size=3&ordering=-created&truncate_content=true&include_selection_data=true`
    )
    req.flush({ count: documents.length, results: documents.slice(3, 6) })

    expect(documentListViewService.excluded).toEqual(new Set([documents[0].id]))
    expect(documentListViewService.selectedCount).toEqual(documents.length - 1)
    expect(documentListViewService.selected).toEqual(
      new Set(documents.slice(3, 6).map((document) => document.id))
    )

    documentListViewService.currentPage = 1
    req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=3&ordering=-created&truncate_content=true&include_selection_data=true`
    )
    req.flush({ count: documents.length, results: documents.slice(0, 3) })

    expect(documentListViewService.isSelected(documents[0])).toBeFalsy()
    expect(documentListViewService.isSelected(documents[1])).toBeTruthy()
  })

  it('should clear exclusions when filters change', () => {
    documentListViewService.reload()
    let req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=-created&truncate_content=true&include_selection_data=true`
    )
    req.flush(full_results)
    documentListViewService.selectAll()
    documentListViewService.toggleSelected(documents[0])

    documentListViewService.setFilterRules(filterRules)
    req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=-created&truncate_content=true&include_selection_data=true&tags__id__all=9`
    )
    req.flush({ count: 3, results: documents.slice(0, 3) })

    expect(documentListViewService.allSelected).toBeTruthy()
    expect(documentListViewService.excluded.size).toEqual(0)
    expect(documentListViewService.selectedCount).toEqual(3)

    documentListViewService.setFilterRules([])
    req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=-created&truncate_content=true&include_selection_data=true`
    )
    req.flush(full_results)
  })

  it('should clear all-selected mode when selecting a range', () => {
    documentListViewService.reload()
    const req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=-created&truncate_content=true&include_selection_data=true`
    )
    req.flush(full_results)

    documentListViewService.selectAll()
    documentListViewService.toggleSelected(documents[1])
    documentListViewService.selectAll()
    expect(documentListViewService.allSelected).toBeTruthy()

    documentListViewService.selectRangeTo(documents[3])

    expect(documentListViewService.allSelected).toBeFalsy()
    expect(documentListViewService.isSelected(documents[1])).toBeTruthy()
    expect(documentListViewService.isSelected(documents[2])).toBeTruthy()
    expect(documentListViewService.isSelected(documents[3])).toBeTruthy()
  })

  it('should support selection range reduction', () => {
    documentListViewService.reload()
    let req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=-created&truncate_content=true&include_selection_data=true`
    )
    expect(req.request.method).toEqual('GET')
    req.flush(full_results)

    documentListViewService.selectAll()
    expect(documentListViewService.selected.size).toEqual(6)

    documentListViewService.setFilterRules(filterRules)
    req = httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=-created&truncate_content=true&include_selection_data=true&tags__id__all=9`
    )
    req.flush({
      count: 3,
      results: documents.slice(0, 3),
    })
    expect(documentListViewService.allSelected).toBeTruthy()
    expect(documentListViewService.selected.size).toEqual(3)
  })

  it('should cancel on reload the list', () => {
    const cancelSpy = jest.spyOn(documentListViewService, 'cancelPending')
    documentListViewService.reload()
    httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=-created&truncate_content=true&include_selection_data=true&tags__id__all=9`
    )
    expect(cancelSpy).toHaveBeenCalled()
  })

  it('should reset sort field if changing from search result', () => {
    const view2 = {
      id: 22,
      name: 'Saved View 2',
      sort_field: 'score',
      sort_reverse: true,
      filter_rules: filterRules,
    }

    documentListViewService.loadSavedView(view2)
    expect(documentListViewService.sortField).toEqual('score')
    documentListViewService.setFilterRules([])
    expect(documentListViewService.sortField).toEqual('created')
    httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=-created&truncate_content=true&include_selection_data=true`
    )
  })

  it('should update default view state when display mode changes', () => {
    const localStorageSpy = jest.spyOn(localStorage, 'setItem')
    expect(documentListViewService.displayMode).toEqual(DisplayMode.SMALL_CARDS)
    documentListViewService.displayMode = DisplayMode.LARGE_CARDS
    expect(documentListViewService.displayMode).toEqual(DisplayMode.LARGE_CARDS)
    documentListViewService.displayMode = 'details' as any // legacy
    expect(documentListViewService.displayMode).toEqual(DisplayMode.TABLE)
    expect(localStorageSpy).toHaveBeenCalledTimes(2)
  })

  it('should update default view state when display fields change', () => {
    const localStorageSpy = jest.spyOn(localStorage, 'setItem')
    documentListViewService.displayFields = [
      DisplayField.ADDED,
      DisplayField.TITLE,
    ]
    expect(documentListViewService.displayFields).toEqual([
      DisplayField.ADDED,
      DisplayField.TITLE,
    ])
    expect(localStorageSpy).toHaveBeenCalled()
    // reload triggered
    httpTestingController.match(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=-created&truncate_content=true&include_selection_data=true`
    )
    documentListViewService.displayFields = null
    httpTestingController.match(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=-created&truncate_content=true&include_selection_data=true`
    )
    expect(documentListViewService.displayFields).toEqual(
      DEFAULT_DISPLAY_FIELDS.filter((f) => f.id !== DisplayField.ADDED).map(
        (f) => f.id
      )
    )
  })

  it('should not filter out custom fields if settings not initialized', () => {
    const customFields = ['custom_field_1', 'custom_field_2']
    documentListViewService.displayFields = customFields as any
    expect(documentListViewService.displayFields).toEqual(customFields)
    const mockDisplayFields = [
      { id: DisplayField.ADDED, name: 'Added' },
      { id: DisplayField.TITLE, name: 'Title' },
      { id: 'custom_field_1', name: 'Custom Field 1' },
    ] as any
    jest
      .spyOn(settingsService.allDisplayFields, 'toString')
      .mockReturnValue(mockDisplayFields.toString() as any)
    // Mock the signal directly by overriding its value
    settingsService.allDisplayFields = jest.fn(() => mockDisplayFields) as any
    settingsService.displayFieldsInit.emit(true)
    expect(documentListViewService.displayFields).toEqual(['custom_field_1'])

    // will now filter on set
    documentListViewService.displayFields = customFields as any
    expect(documentListViewService.displayFields).toEqual(['custom_field_1'])
  })

  it('should generate quick filter URL with filter rules', () => {
    const routerSpy = jest.spyOn(router, 'createUrlTree')
    const urlTree = documentListViewService.getQuickFilterUrl(filterRules)
    expect(routerSpy).toHaveBeenCalledWith(['/documents'], {
      queryParams: expect.objectContaining({
        tags__id__all: tags__id__all,
      }),
    })
    expect(urlTree).toBeDefined()
  })

  it('should generate quick filter URL preserving default state', () => {
    documentListViewService.reload()
    httpTestingController.expectOne(
      `${environment.apiBaseUrl}documents/?page=1&page_size=50&ordering=-created&truncate_content=true&include_selection_data=true`
    )
    const urlTree = documentListViewService.getQuickFilterUrl(filterRules)
    expect(urlTree).toBeDefined()
    expect(router.createUrlTree).toBeDefined()
  })

  describe('removeDocumentAndGetNext', () => {
    const seedList = (
      docs: any[],
      collectionSize: number,
      pageSize: number = 3,
      currentPage: number = 1
    ) => {
      Object.assign(documentListViewService['activeListViewState'], {
        documents: docs,
        collectionSize,
        pageSize,
        currentPage,
        filterRules: [],
        sortField: 'created',
        sortReverse: true,
        selected: new Set<number>(),
        allSelected: false,
        excluded: new Set<number>(),
      })
    }

    const pageUrl = (page: number, pageSize: number) =>
      `${environment.apiBaseUrl}documents/?page=${page}&page_size=${pageSize}&ordering=-created&truncate_content=true&include_selection_data=true`

    afterEach(() => {
      localStorage.removeItem(DOCUMENT_LIST_SERVICE.CURRENT_VIEW_CONFIG)
    })

    it('removes the document and returns the next one on the final page', () => {
      seedList(documents.slice(0, 3), 3, 10)
      let nextId: number | null
      documentListViewService
        .removeDocumentAndGetNext(2)
        .subscribe((id) => (nextId = id))

      expect(nextId).toEqual(3)
      expect(documentListViewService.documents.map((d) => d.id)).toEqual([1, 3])
      expect(documentListViewService.collectionSize).toEqual(2)

      let prevId: number
      documentListViewService.getPrevious(3).subscribe((id) => (prevId = id))
      expect(prevId).toEqual(1)
    })

    it('returns null when deleting the last document and clamps an empty final page', () => {
      seedList([documents[2]], 3, 2, 2)
      let nextId: number | null = 99
      documentListViewService
        .removeDocumentAndGetNext(3)
        .subscribe((id) => (nextId = id))

      expect(nextId).toBeNull()
      expect(documentListViewService.documents).toEqual([])
      expect(documentListViewService.collectionSize).toEqual(2)
      expect(documentListViewService.currentPage).toEqual(1)
    })

    it('returns null without mutating state for an unknown document', () => {
      seedList(documents.slice(0, 2), 2, 10)
      let nextId: number | null = 99
      documentListViewService
        .removeDocumentAndGetNext(99)
        .subscribe((id) => (nextId = id))

      expect(nextId).toBeNull()
      expect(documentListViewService.documents.map((d) => d.id)).toEqual([1, 2])
      expect(documentListViewService.collectionSize).toEqual(2)
    })

    it('silently refreshes the same page on a non-final page and returns the successor', () => {
      const navigateSpy = jest.spyOn(router, 'navigate')
      seedList(documents.slice(0, 3), 6, 3, 1)
      let nextId: number | null
      documentListViewService
        .removeDocumentAndGetNext(3)
        .subscribe((id) => (nextId = id))

      httpTestingController.expectOne(pageUrl(1, 3)).flush({
        count: 5,
        results: [documents[0], documents[1], documents[3]],
      })
      expect(nextId).toEqual(4)
      expect(documentListViewService.documents.map((d) => d.id)).toEqual([
        1, 2, 4,
      ])
      expect(navigateSpy).not.toHaveBeenCalled()
    })

    it('falls back to null when the non-final page refresh fails', () => {
      seedList(documents.slice(0, 3), 6, 3, 1)
      let nextId: number | null = 99
      documentListViewService
        .removeDocumentAndGetNext(3)
        .subscribe((id) => (nextId = id))

      httpTestingController
        .expectOne(pageUrl(1, 3))
        .flush('error', { status: 500, statusText: 'Server Error' })
      expect(nextId).toBeNull()
    })

    it('returns null if the active view changes during the non-final page refresh', () => {
      seedList(documents.slice(0, 3), 6, 3, 1)
      let nextId: number | null = 99
      documentListViewService
        .removeDocumentAndGetNext(3)
        .subscribe((id) => (nextId = id))

      documentListViewService.activateSavedView({
        id: 10,
        name: 'Other',
        filter_rules: [],
        sort_field: 'created',
        sort_reverse: true,
      } as SavedView)
      httpTestingController.expectOne(pageUrl(1, 3)).flush({
        count: 5,
        results: [documents[0], documents[1], documents[3]],
      })
      expect(nextId).toBeNull()
    })
  })
})
