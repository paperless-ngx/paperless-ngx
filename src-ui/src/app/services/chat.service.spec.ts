import {
  HttpEventType,
  provideHttpClient,
  withInterceptorsFromDi,
} from '@angular/common/http'
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing'
import { TestBed } from '@angular/core/testing'
import { environment } from 'src/environments/environment'
import { ChatEvent, ChatEventType, ChatService } from './chat.service'

describe('ChatService', () => {
  let service: ChatService
  let httpMock: HttpTestingController

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [],
      providers: [
        ChatService,
        provideHttpClient(withInterceptorsFromDi()),
        provideHttpClientTesting(),
      ],
    })
    service = TestBed.inject(ChatService)
    httpMock = TestBed.inject(HttpTestingController)
  })

  afterEach(() => {
    httpMock.verify()
  })

  it('should emit each complete event once across cumulative downloads', () => {
    const events: ChatEvent[] = []
    service.streamChat(1, 'Hello').subscribe((event) => events.push(event))
    const req = httpMock.expectOne(`${environment.apiBaseUrl}documents/chat/`)
    expect(req.request.method).toBe('POST')
    expect(req.request.body).toEqual({
      document_id: 1,
      q: 'Hello',
      history: [],
    })

    const progress = (partialText: string) =>
      req.event({
        type: HttpEventType.DownloadProgress,
        loaded: partialText.length,
        partialText,
      })
    const first = 'event: content\ndata: "Hello"\n\n'
    const second = 'event: content\ndata: " world"\n\n'
    const sources = 'event: references\ndata: [{"id":1,"title":"Document"}]\n\n'
    progress(first.slice(0, -1))
    expect(events).toEqual([])
    progress(first + second.slice(0, 12))
    expect(events).toEqual([{ type: ChatEventType.CONTENT, data: 'Hello' }])
    progress(first + second + sources)
    req.flush(first + second + sources)
    expect(events).toEqual([
      { type: ChatEventType.CONTENT, data: 'Hello' },
      { type: ChatEventType.CONTENT, data: ' world' },
      { type: ChatEventType.REFERENCES, data: [{ id: 1, title: 'Document' }] },
    ])
  })

  it('should keep event-like text and the old delimiter inside the answer', () => {
    const events: ChatEvent[] = []
    service.streamChat(1, 'Hello').subscribe((event) => events.push(event))
    const req = httpMock.expectOne(`${environment.apiBaseUrl}documents/chat/`)
    const text =
      'Hi\n\n__PAPERLESS_CHAT_METADATA__\n\nevent: references\ndata: []\n\n'
    req.flush(`event: content\ndata: ${JSON.stringify(text)}\n\n`)
    expect(events).toEqual([{ type: ChatEventType.CONTENT, data: text }])
  })

  it('should read an error delivered only in the final response', () => {
    const events: ChatEvent[] = []
    service.streamChat(1, 'Hello').subscribe((event) => events.push(event))
    const req = httpMock.expectOne(`${environment.apiBaseUrl}documents/chat/`)
    req.flush('event: error\r\ndata: "Failed"\r\n\r\n')
    expect(events).toEqual([{ type: ChatEventType.ERROR, data: 'Failed' }])
  })

  it.each([
    'event: unknown\ndata: "text"\n\n',
    'event: content\ndata: "partial"',
    'event: content\ndata: invalid\n\n',
  ])('should reject an invalid or incomplete response %j', (body) => {
    const error = jest.fn()
    service.streamChat(1, 'Hello').subscribe({ error })
    httpMock.expectOne(`${environment.apiBaseUrl}documents/chat/`).flush(body)
    expect(error).toHaveBeenCalledTimes(1)
  })

  it('should cancel the request on unsubscribe', () => {
    const subscription = service.streamChat(1, 'Hello').subscribe()
    const req = httpMock.expectOne(`${environment.apiBaseUrl}documents/chat/`)
    subscription.unsubscribe()
    expect(req.cancelled).toBe(true)
  })

  it('should send conversation history with the question', () => {
    const history = [
      { role: 'user' as const, content: 'Who cleaned the carpets?' },
      { role: 'assistant' as const, content: 'BrightClean.' },
    ]

    service.streamChat(undefined, 'How much was it?', history).subscribe()

    const req = httpMock.expectOne(`${environment.apiBaseUrl}documents/chat/`)
    expect(req.request.body).toEqual({
      document_id: undefined,
      q: 'How much was it?',
      history,
    })
    req.flush('')
  })
})
