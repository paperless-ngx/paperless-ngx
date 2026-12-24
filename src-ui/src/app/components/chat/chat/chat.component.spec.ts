import { provideHttpClient, withInterceptorsFromDi } from '@angular/common/http'
import { provideHttpClientTesting } from '@angular/common/http/testing'
import { ElementRef } from '@angular/core'
import { ComponentFixture, TestBed } from '@angular/core/testing'
import { NavigationEnd, Router } from '@angular/router'
import { RouterTestingModule } from '@angular/router/testing'
import { Subject } from 'rxjs'
import {
  CHAT_HISTORY_MAX_MESSAGE_LENGTH,
  CHAT_HISTORY_MAX_MESSAGES,
  CHAT_METADATA_DELIMITER,
  ChatMessage,
  ChatService,
} from 'src/app/services/chat.service'
import { ChatComponent } from './chat.component'

describe('ChatComponent', () => {
  let component: ChatComponent
  let fixture: ComponentFixture<ChatComponent>
  let chatService: ChatService
  let router: Router
  let routerEvents$: Subject<NavigationEnd>
  let mockStream$: Subject<string>

  beforeEach(async () => {
    TestBed.configureTestingModule({
      imports: [RouterTestingModule, ChatComponent],
      providers: [
        provideHttpClient(withInterceptorsFromDi()),
        provideHttpClientTesting(),
      ],
    }).compileComponents()

    fixture = TestBed.createComponent(ChatComponent)
    router = TestBed.inject(Router)
    routerEvents$ = new Subject<any>()
    jest
      .spyOn(router, 'events', 'get')
      .mockReturnValue(routerEvents$.asObservable())
    chatService = TestBed.inject(ChatService)
    mockStream$ = new Subject<string>()
    jest
      .spyOn(chatService, 'streamChat')
      .mockReturnValue(mockStream$.asObservable())
    component = fixture.componentInstance

    jest.useFakeTimers()

    fixture.detectChanges()

    component.scrollAnchor.nativeElement.scrollIntoView = jest.fn()
  })

  it('should update documentId on initialization', () => {
    jest.spyOn(router, 'url', 'get').mockReturnValue('/documents/123')
    component.ngOnInit()
    expect(component.documentId()).toBe(123)
  })

  it('should update documentId on navigation', () => {
    component.ngOnInit()
    routerEvents$.next(new NavigationEnd(1, '/documents/456', '/documents/456'))
    expect(component.documentId()).toBe(456)
  })

  it('should return correct placeholder based on documentId', () => {
    component.documentId.set(123)
    expect(component.placeholder).toBe('Ask a question about this document...')
    component.documentId.set(undefined)
    expect(component.placeholder).toBe('Ask a question about a document...')
  })

  it('should send a message and render the streaming response', async () => {
    component.input.set('Hello')
    component.sendMessage()

    expect(component.messages()).toHaveLength(2)
    expect(component.messages()[0].content).toBe('Hello')
    expect(component.loading()).toBe(true)

    fixture.detectChanges()
    const messagesEl = fixture.nativeElement.querySelector('.chat-messages')
    expect(messagesEl.querySelector('.spinner-border')).not.toBeNull()
    expect(messagesEl.textContent).toContain('Thinking...')

    mockStream$.next('Hi')
    expect(component.messages()[1].content).toBe('H')
    fixture.detectChanges()
    expect(messagesEl.querySelector('.spinner-border')).toBeNull()
    expect(messagesEl.querySelector('.chat-markdown.streaming')).not.toBeNull()
    mockStream$.next('Hi there')
    // advance time to process the typewriter effect
    await jest.runAllTimersAsync()
    await fixture.whenStable()
    expect(component.messages()[1].content).toBe('Hi there')
    expect(
      fixture.nativeElement.querySelector('.chat-messages').textContent
    ).toContain('Hi there')

    mockStream$.complete()
    await jest.runAllTimersAsync()
    await fixture.whenStable()
    expect(component.loading()).toBe(false)
    expect(component.messages()[1].isStreaming).toBe(false)
    fixture.detectChanges()
    expect(messagesEl.querySelector('.chat-markdown.streaming')).toBeNull()
    expect(fixture.nativeElement.querySelector('#chatInput').disabled).toBe(
      false
    )
  })

  it('should parse references from the metadata trailer without showing it', () => {
    component.input.set('Hello')
    component.sendMessage()

    mockStream$.next(
      `Hi there${CHAT_METADATA_DELIMITER}{"references":[{"id":42,"title":"Bread Recipe"}]}`
    )
    jest.advanceTimersByTime(1000)

    expect(component.messages()[1].content).toBe('Hi there')
    expect(component.messages()[1].references).toEqual([
      { id: 42, title: 'Bread Recipe' },
    ])
  })

  it('should render document reference links under assistant messages', () => {
    component.input.set('Hello')
    component.sendMessage()

    mockStream$.next(
      `Hi there${CHAT_METADATA_DELIMITER}{"references":[{"id":42,"title":"Bread Recipe"}]}`
    )
    fixture.detectChanges()
    expect(fixture.nativeElement.querySelector('.chat-references')).toBeNull()

    mockStream$.complete()
    jest.advanceTimersByTime(1000)
    fixture.detectChanges()

    const link = fixture.nativeElement.querySelector('.chat-references a')
    expect(link.textContent).toContain('Bread Recipe')
    expect(link.getAttribute('href')).toContain('/documents/42')
  })

  it('should remove delimiter fragments that were already streamed', () => {
    component.input.set('Hello')
    component.sendMessage()

    mockStream$.next(`Hi there${CHAT_METADATA_DELIMITER.slice(0, 8)}`)
    jest.advanceTimersByTime(1000)
    expect(component.messages()[1].content).toBe(
      `Hi there${CHAT_METADATA_DELIMITER.slice(0, 8)}`
    )

    mockStream$.next(
      `Hi there${CHAT_METADATA_DELIMITER}{"references":[{"id":42,"title":"Bread Recipe"}]}`
    )
    jest.advanceTimersByTime(1000)

    expect(component.messages()[1].content).toBe('Hi there')
    expect(component.messages()[1].references).toEqual([
      { id: 42, title: 'Bread Recipe' },
    ])
  })

  it('should send previous messages as history', () => {
    component.messages.set([
      { role: 'user', content: 'Who cleaned the carpets?' },
      { role: 'assistant', content: 'BrightClean.' },
    ])
    component.input.set('How much was it?')
    component.sendMessage()

    expect(chatService.streamChat).toHaveBeenCalledWith(
      undefined,
      'How much was it?',
      [
        { role: 'user', content: 'Who cleaned the carpets?' },
        { role: 'assistant', content: 'BrightClean.' },
      ]
    )
  })

  it('should leave out failed, empty and streaming messages from history', () => {
    component.messages.set([
      { role: 'user', content: 'First question' },
      { role: 'assistant', content: 'Oops', isError: true },
      { role: 'assistant', content: '   ' },
      { role: 'assistant', content: 'Partial', isStreaming: true },
    ])
    component.input.set('Next question')
    component.sendMessage()

    expect(chatService.streamChat).toHaveBeenCalledWith(
      undefined,
      'Next question',
      [{ role: 'user', content: 'First question' }]
    )
  })

  it('should cap history to the most recent messages and the length limit', () => {
    const messages: ChatMessage[] = Array.from(
      { length: CHAT_HISTORY_MAX_MESSAGES + 2 },
      (_, i) => ({
        role: i % 2 === 0 ? 'user' : 'assistant',
        content: `${i}`.padEnd(CHAT_HISTORY_MAX_MESSAGE_LENGTH + 10, 'x'),
      })
    )
    component.messages.set(messages)
    component.input.set('Next question')
    component.sendMessage()

    const history = (chatService.streamChat as jest.Mock).mock.calls[0][2]
    expect(history).toHaveLength(CHAT_HISTORY_MAX_MESSAGES)
    expect(history[0].content.startsWith('2')).toBe(true)
    expect(
      history.every(
        (m: ChatMessage) => m.content.length === CHAT_HISTORY_MAX_MESSAGE_LENGTH
      )
    ).toBe(true)
  })

  it('should archive the conversation when the document changes', () => {
    component.ngOnInit()
    const previous: ChatMessage[] = [
      { role: 'user', content: 'Who cleaned the carpets?' },
      { role: 'assistant', content: 'BrightClean.' },
    ]
    component.messages.set(previous)
    routerEvents$.next(new NavigationEnd(1, '/documents/7', '/documents/7'))

    expect(component.messages()).toEqual([])
    expect(component.previousConversations()).toEqual([
      { label: undefined, messages: previous },
    ])
    expect(component.conversationLabel()).toBe('Now asking about this document')

    component.input.set('How much was it?')
    component.sendMessage()

    expect(chatService.streamChat).toHaveBeenCalledWith(
      7,
      'How much was it?',
      []
    )
  })

  it('should label the divider when returning to all documents', () => {
    component.ngOnInit()
    routerEvents$.next(new NavigationEnd(1, '/documents/7', '/documents/7'))
    component.messages.set([{ role: 'user', content: 'Doc question' }])
    routerEvents$.next(new NavigationEnd(2, '/dashboard', '/dashboard'))

    expect(component.conversationLabel()).toBe('Now asking about all documents')
  })

  it('should keep each earlier conversation with the label it started with', () => {
    component.ngOnInit()
    component.messages.set([{ role: 'user', content: 'First' }])
    routerEvents$.next(new NavigationEnd(1, '/documents/7', '/documents/7'))
    component.messages.set([{ role: 'user', content: 'Second' }])
    component.startNewConversation()
    component.messages.set([{ role: 'user', content: 'Third' }])
    fixture.detectChanges()

    expect(component.previousConversations()).toEqual([
      { label: undefined, messages: [{ role: 'user', content: 'First' }] },
      {
        label: 'Now asking about this document',
        messages: [{ role: 'user', content: 'Second' }],
      },
    ])
    expect(component.conversationLabel()).toBe('New chat')
    const dividers = Array.from<HTMLElement>(
      fixture.nativeElement.querySelectorAll('.chat-divider')
    ).map((d) => d.textContent.trim())
    expect(dividers).toEqual(['Now asking about this document', 'New chat'])
  })

  it('should not archive an empty conversation', () => {
    component.ngOnInit()
    routerEvents$.next(new NavigationEnd(1, '/documents/7', '/documents/7'))
    routerEvents$.next(new NavigationEnd(2, '/documents/8', '/documents/8'))

    expect(component.previousConversations()).toEqual([])
    expect(component.conversationLabel()).toBeUndefined()
  })

  it('should relabel an empty conversation instead of archiving it', () => {
    component.ngOnInit()
    component.messages.set([{ role: 'user', content: 'Question' }])
    component.startNewConversation()
    routerEvents$.next(new NavigationEnd(1, '/documents/7', '/documents/7'))

    expect(component.previousConversations()).toHaveLength(1)
    expect(component.conversationLabel()).toBe('Now asking about this document')
  })

  it('should keep updating an answer archived while it streams', async () => {
    component.ngOnInit()
    component.input.set('Hello')
    component.sendMessage()
    routerEvents$.next(new NavigationEnd(1, '/documents/7', '/documents/7'))

    mockStream$.next('Hi')
    await jest.runAllTimersAsync()

    expect(component.previousConversations()[0].messages[1].content).toBe('Hi')
  })

  it('should keep history when navigating within the same document', () => {
    component.ngOnInit()
    routerEvents$.next(new NavigationEnd(1, '/documents/7', '/documents/7'))
    component.messages.set([
      { role: 'user', content: 'Who cleaned the carpets?' },
      { role: 'assistant', content: 'BrightClean.' },
    ])
    routerEvents$.next(
      new NavigationEnd(2, '/documents/7/notes', '/documents/7/notes')
    )

    component.input.set('How much was it?')
    component.sendMessage()

    expect((chatService.streamChat as jest.Mock).mock.calls[0][2]).toHaveLength(
      2
    )
  })

  it('should start a new conversation without removing old messages', () => {
    component.messages.set([
      { role: 'user', content: 'Who cleaned the carpets?' },
      { role: 'assistant', content: 'BrightClean.' },
    ])
    fixture.detectChanges()

    const findButton = (): HTMLButtonElement =>
      Array.from<HTMLButtonElement>(
        fixture.nativeElement.querySelectorAll('button')
      ).find((b) => b.textContent.includes('New chat'))
    const button = findButton()
    expect(button.disabled).toBe(false)
    button.click()
    fixture.detectChanges()

    expect(component.messages()).toEqual([])
    expect(component.previousConversations()[0].messages).toHaveLength(2)
    expect(
      fixture.nativeElement.querySelector('.chat-previous').textContent
    ).toContain('BrightClean.')
    // The divider waits for the new conversation's first message.
    expect(fixture.nativeElement.querySelector('.chat-divider')).toBeNull()
    // Nothing to leave yet, so the button is hidden.
    expect(findButton()).toBeUndefined()

    component.input.set('Unrelated question')
    component.sendMessage()
    fixture.detectChanges()
    expect(
      fixture.nativeElement.querySelector('.chat-divider').textContent
    ).toContain('New chat')
    expect(chatService.streamChat).toHaveBeenCalledWith(
      undefined,
      'Unrelated question',
      []
    )
  })

  it('should not allow a new conversation while an answer is streaming', () => {
    component.input.set('Hello')
    component.sendMessage()

    expect(component.canStartNewConversation).toBe(false)
  })

  it('should display a failed answer but omit it from follow-up history', async () => {
    component.input.set('Hello')
    component.sendMessage()
    mockStream$.next('Partial')
    mockStream$.next(
      `Partial answer failed${CHAT_METADATA_DELIMITER}{"error":true}`
    )
    mockStream$.complete()
    await jest.runAllTimersAsync()

    expect(component.messages()[1].content).toBe('Partial answer failed')
    expect(component.loading()).toBe(false)
    component.input.set('Try again')
    component.sendMessage()
    expect(chatService.streamChat).toHaveBeenLastCalledWith(
      undefined,
      'Try again',
      [{ role: 'user', content: 'Hello' }]
    )
  })

  it('should handle errors during streaming', () => {
    component.input.set('Hello')
    component.sendMessage()

    mockStream$.next('Partial')
    mockStream$.error('Error')
    expect(component.messages()[1].content).toBe(
      'Partial\n\n⚠️ Error receiving response.'
    )
    expect(component.messages()[1].isError).toBe(true)
    expect(component.loading()).toBe(false)
  })

  it('should keep streaming until the typewriter catches up', () => {
    component.input.set('Hello')
    component.sendMessage()

    mockStream$.next('Hi there')
    mockStream$.complete()
    expect(component.messages()[1].isStreaming).toBe(true)
    expect(component.loading()).toBe(true)

    jest.advanceTimersByTime(1000)
    expect(component.messages()[1].content).toBe('Hi there')
    expect(component.messages()[1].isStreaming).toBe(false)
    expect(component.loading()).toBe(false)
  })

  it('should reveal a complete answer within one second', () => {
    component.input.set('Hello')
    component.sendMessage()

    const answer = 'A'.repeat(660)
    mockStream$.next(answer)
    mockStream$.complete()

    expect(component.messages()[1].content.length).toBeGreaterThan(0)
    expect(component.messages()[1].content.length).toBeLessThan(answer.length)
    expect(component.loading()).toBe(true)

    jest.advanceTimersByTime(800)
    expect(component.messages()[1].content).toBe(answer)
    expect(component.loading()).toBe(false)
  })

  it('should give a long answer more time to reveal', () => {
    component.input.set('Hello')
    component.sendMessage()

    const answer = 'A'.repeat(3000)
    mockStream$.next(answer)
    mockStream$.complete()

    jest.advanceTimersByTime(800)
    expect(component.messages()[1].content.length).toBeLessThan(answer.length)
    expect(component.loading()).toBe(true)

    jest.advanceTimersByTime(2500)
    expect(component.messages()[1].content).toBe(answer)
    expect(component.loading()).toBe(false)
  })

  it('should reveal fast incoming chunks without making them pop in', () => {
    component.input.set('Hello')
    component.sendMessage()

    let answer = ''
    for (let i = 0; i < 20; i++) {
      answer += 'A'.repeat(100)
      const visibleBefore = component.messages()[1].content.length
      mockStream$.next(answer)
      jest.advanceTimersByTime(10)
      expect(
        component.messages()[1].content.length - visibleBefore
      ).toBeLessThan(100)
    }
    expect(component.messages()[1].content.length).toBeLessThan(answer.length)

    mockStream$.complete()
    jest.advanceTimersByTime(5200)
    expect(component.messages()[1].content).toBe(answer)
    expect(component.loading()).toBe(false)
  })

  it('should show a slow response message while waiting', () => {
    component.input.set('Hello')
    component.sendMessage()
    fixture.detectChanges()
    const messagesEl = fixture.nativeElement.querySelector('.chat-messages')
    expect(messagesEl.textContent).not.toContain('Still thinking...')

    jest.advanceTimersByTime(8000)
    fixture.detectChanges()
    expect(messagesEl.textContent).toContain('Still thinking...')

    mockStream$.next('Hi')
    expect(component.slowResponse()).toBe(false)
  })

  it('should stop streaming and keep the partial response', () => {
    component.input.set('Hello')
    component.sendMessage()
    fixture.detectChanges()
    const stopButton = fixture.nativeElement.querySelector(
      '.chat-input button[aria-label="Stop"]'
    )
    expect(stopButton.getAttribute('aria-label')).toBe('Stop')

    mockStream$.next('Hi there')
    jest.advanceTimersByTime(20)
    stopButton.click()

    expect(mockStream$.observed).toBe(false)
    expect(component.messages()[1].content).toBe('Hi there')
    expect(component.messages()[1].isStreaming).toBe(false)
    expect(component.loading()).toBe(false)

    jest.advanceTimersByTime(1000)
    expect(component.messages()[1].content).toBe('Hi there')
  })

  it('should drop the empty response when stopped before any content', () => {
    component.input.set('Hello')
    component.sendMessage()
    component.stopStreaming()

    expect(component.messages()).toHaveLength(1)
    expect(component.loading()).toBe(false)
    component.stopStreaming() // no-op once stopped
    expect(component.messages()).toHaveLength(1)
  })

  it('should clear the conversation', () => {
    component.input.set('Hello')
    component.sendMessage()
    mockStream$.next('Hi there')
    fixture.detectChanges()

    fixture.nativeElement.querySelector('button[title="Clear chat"]').click()
    expect(component.messages()).toHaveLength(0)
    expect(component.loading()).toBe(false)
    expect(mockStream$.observed).toBe(false)

    fixture.detectChanges()
    jest.advanceTimersByTime(10)
    expect(document.activeElement).toBe(
      fixture.nativeElement.querySelector('#chatInput')
    )
    expect(fixture.nativeElement.textContent).toContain(
      'Answers come from your documents'
    )
  })

  it('should clear earlier conversations too', () => {
    component.messages.set([{ role: 'user', content: 'First' }])
    component.startNewConversation()
    component.messages.set([{ role: 'user', content: 'Second' }])
    fixture.detectChanges()

    fixture.nativeElement.querySelector('button[title="Clear chat"]').click()

    expect(component.messages()).toEqual([])
    expect(component.previousConversations()).toEqual([])
    expect(component.conversationLabel()).toBeUndefined()
  })

  it('should enqueue typewriter chunks correctly', () => {
    const message = { content: '', role: 'assistant', isStreaming: true }
    component.enqueueTypewriter(null, message as any) // coverage for null
    component.enqueueTypewriter('Hello', message as any)
    expect(component['typewriterBuffer']).toHaveLength(4)
  })

  it('should scroll to bottom after sending a message', () => {
    const scrollSpy = jest.spyOn(
      ChatComponent.prototype as any,
      'scrollToBottom'
    )
    component.input.set('Test')
    component.sendMessage()
    expect(scrollSpy).toHaveBeenCalled()
  })

  it('should focus chat input when dropdown is opened', () => {
    const focus = jest.fn()
    component.chatInput = {
      nativeElement: { focus: focus },
    } as unknown as ElementRef<HTMLInputElement>

    component.onOpenChange(true)
    jest.advanceTimersByTime(15)
    expect(focus).toHaveBeenCalled()
  })

  it('should send message on Enter key press', () => {
    jest.spyOn(component, 'sendMessage')
    const event = new KeyboardEvent('keydown', { key: 'Enter' })
    component.searchInputKeyDown(event)
    expect(component.sendMessage).toHaveBeenCalled()
  })

  it('should not send message on Enter key press while composing with IME', () => {
    jest.spyOn(component, 'sendMessage')
    const event = new KeyboardEvent('keydown', {
      key: 'Enter',
      isComposing: true,
    })
    component.searchInputKeyDown(event)
    expect(component.sendMessage).not.toHaveBeenCalled()
  })

  it('should render markdown for assistant messages only', () => {
    component.messages.set([
      { role: 'user', content: '**user**' },
      { role: 'assistant', content: '**assistant** <script>x</script>' },
    ])
    fixture.detectChanges()
    const el: HTMLElement = fixture.nativeElement
    expect(el.querySelector('.chat-markdown strong')?.textContent).toBe(
      'assistant'
    )
    expect(el.querySelector('.chat-markdown script')).toBeNull()
    expect(el.textContent).toContain('**user**')
  })

  it('should keep the destination hostname visible after sanitizing chat links', () => {
    component.messages.set([
      {
        role: 'assistant',
        content:
          '[View original document](https://otherdomain.example/?data=secret)',
      },
    ])
    fixture.detectChanges()
    const el: HTMLElement = fixture.nativeElement
    const link = el.querySelector('.chat-markdown a')
    expect(link?.textContent).toBe('View original document')
    expect(link?.nextElementSibling?.textContent).toBe('(otherdomain.example)')
  })
})
