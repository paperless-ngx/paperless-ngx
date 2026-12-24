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
import {
  CHAT_METADATA_DELIMITER,
  ChatService,
  parseChatResponse,
} from './chat.service'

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

  it('should stream chat messages', (done) => {
    const documentId = 1
    const prompt = 'Hello, world!'
    const mockResponse = 'Partial response text'
    const apiUrl = `${environment.apiBaseUrl}documents/chat/`

    service.streamChat(documentId, prompt).subscribe((chunk) => {
      expect(chunk).toBe(mockResponse)
      done()
    })

    const req = httpMock.expectOne(apiUrl)
    expect(req.request.method).toBe('POST')
    expect(req.request.body).toEqual({
      document_id: documentId,
      q: prompt,
      history: [],
    })

    req.event({
      type: HttpEventType.DownloadProgress,
      partialText: mockResponse,
    } as any)
  })

  it('should read error metadata delivered only in the final response', () => {
    const chunks: string[] = []
    service.streamChat(1, 'Hello').subscribe((chunk) => chunks.push(chunk))
    const req = httpMock.expectOne(`${environment.apiBaseUrl}documents/chat/`)
    req.event({
      type: HttpEventType.DownloadProgress,
      loaded: 6,
      partialText: 'Failed',
    })
    req.flush(`Failed${CHAT_METADATA_DELIMITER}{"error":true}`)

    expect(chunks).toHaveLength(2)
    expect(parseChatResponse(chunks[1])).toMatchObject({
      content: 'Failed',
      isError: true,
    })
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

  it('should parse chat references from the metadata trailer', () => {
    const parsed = parseChatResponse(
      `Answer text${CHAT_METADATA_DELIMITER}{"references":[{"id":1,"title":"Document 1"}]}`
    )

    expect(parsed.content).toBe('Answer text')
    expect(parsed.references).toEqual([{ id: 1, title: 'Document 1' }])
  })

  it('should hide incomplete metadata trailer from the visible content', () => {
    const parsed = parseChatResponse(
      `Answer text${CHAT_METADATA_DELIMITER}{"references"`
    )

    expect(parsed.content).toBe('Answer text')
    expect(parsed.references).toBeUndefined()
  })
})
