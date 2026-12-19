import { TextFieldModule } from '@angular/cdk/text-field'
import { CommonModule } from '@angular/common'
import {
  ChangeDetectorRef,
  Component,
  ElementRef,
  inject,
  Input,
  OnChanges,
  OnDestroy,
  OnInit,
  SimpleChanges,
  ViewChild,
} from '@angular/core'
import { FormsModule } from '@angular/forms'
import { Router, RouterModule } from '@angular/router'
import { NgbDropdownModule } from '@ng-bootstrap/ng-bootstrap'
import { LucideAngularModule } from 'lucide-angular'
import { Subscription } from 'rxjs'
import { ChatHistoryService } from 'src/app/services/chat-history.service'
import {
  ChatEvent,
  ChatHistoryTurn,
  ChatMessage,
  ChatModel,
  ChatService,
  Citation,
} from 'src/app/services/chat.service'
import { ChatMarkdownPipe } from './chat-markdown.pipe'

const CITATION_MARKER_RE = /\[(\d+)\]/g

/**
 * How many recent turns to send as short-term memory. Mirrors the backend's
 * MAX_HISTORY_MESSAGES (paperless_ai/chat.py); the backend re-trims defensively.
 */
const CHAT_HISTORY_TURNS = 6

/**
 * Shared chat surface used by both the dashboard agentic widget (no
 * `documentId`) and the per-document chat (`documentId` set). Renders streamed
 * tokens as markdown, shows the agent's live search steps (collapsing into a
 * summary once the answer completes), and turns inline `[n]` markers into
 * clickable citations with a hover preview, listing only the documents the
 * answer actually used.
 */
@Component({
  selector: 'pngx-chat-panel',
  templateUrl: './chat-panel.component.html',
  styleUrls: ['./chat-panel.component.scss'],
  imports: [
    CommonModule,
    FormsModule,
    TextFieldModule,
    NgbDropdownModule,
    RouterModule,
    LucideAngularModule,
    ChatMarkdownPipe,
  ],
})
export class ChatPanelComponent implements OnInit, OnChanges, OnDestroy {
  /** When set, chat is scoped to this document; otherwise it is agentic. */
  @Input() documentId?: number
  /** Optional greeting shown in the empty state. */
  @Input() welcome: string | null = null
  @Input() placeholder: string = $localize`Ask me anything`

  @ViewChild('chatContainer') chatContainer!: ElementRef<HTMLDivElement>
  @ViewChild('chatInput') chatInput!: ElementRef<HTMLTextAreaElement>

  public messages: ChatMessage[] = []
  public input = ''
  public loading = false
  public models: ChatModel[] = []
  public selectedModel = ''
  public modelsError = false
  public modelsLoading = true
  private modelsSub?: Subscription
  private followOutput = true

  public hoveredCitation: Citation | null = null
  public popoverTop = 0
  public popoverLeft = 0

  private chatService: ChatService = inject(ChatService)
  private history: ChatHistoryService = inject(ChatHistoryService)
  private router: Router = inject(Router)
  private cdr: ChangeDetectorRef = inject(ChangeDetectorRef)

  private streamSub?: Subscription
  private renderTimer?: ReturnType<typeof setTimeout>
  private destroyed = false

  ngOnInit(): void {
    this.loadHistory()
    this.loadModels()
  }

  ngOnDestroy(): void {
    this.destroyed = true
    this.stop()
    this.streamSub?.unsubscribe()
    this.modelsSub?.unsubscribe()
    clearTimeout(this.renderTimer)
  }

  ngOnChanges(changes: SimpleChanges): void {
    // The per-document chat reuses one panel and swaps documentId as the user
    // navigates; load that document's thread when it changes.
    if (changes['documentId'] && !changes['documentId'].firstChange) {
      this.stop(false)
      this.history.save(
        this.history.key(changes['documentId'].previousValue),
        this.messages
      )
      this.input = ''
      this.hoveredCitation = null
      this.loadHistory()
    }
  }

  public selectModel(model: string): void {
    this.selectedModel = model
    this.history.preferredModel = model
  }

  public loadModels(): void {
    this.modelsLoading = true
    this.modelsError = false
    this.modelsSub?.unsubscribe()
    this.modelsSub = this.chatService.getModels().subscribe({
      next: (result) => {
        this.models = result.models
        const preferred = this.history.preferredModel
        this.selectedModel =
          this.models.find((model) => model.id === preferred)?.id ??
          this.models.find((model) => model.id === this.selectedModel)?.id ??
          result.default_model ??
          this.models[0]?.id ??
          ''
        this.modelsLoading = false
        this.render()
      },
      error: () => {
        this.modelsLoading = false
        this.modelsError = true
        this.render()
      },
    })
  }

  public stop(persist = true): void {
    if (!this.loading) return
    this.streamSub?.unsubscribe()
    const message = this.messages[this.messages.length - 1]
    if (message?.role === 'assistant') {
      this.finishMessage(message)
      message.error = true
      if (!message.content) message.content = $localize`Response stopped.`
    }
    this.loading = false
    if (persist) this.persist()
    this.render()
  }

  public retry(): void {
    if (this.loading || this.modelsLoading) return
    const last = this.messages[this.messages.length - 1]
    const question = this.messages[this.messages.length - 2]
    if (last?.role !== 'assistant' || question?.role !== 'user') return
    this.messages.splice(-2)
    this.input = question.content
    this.sendMessage()
  }

  public onScroll(): void {
    const element = this.chatContainer.nativeElement
    this.followOutput =
      element.scrollHeight - element.scrollTop - element.clientHeight < 64
  }

  private loadHistory(): void {
    const stored = this.history.load(this.history.key(this.documentId))
    if (stored?.length) {
      this.messages = stored
    } else {
      this.messages = this.welcome
        ? [{ role: 'assistant', content: this.welcome }]
        : []
    }
  }

  private persist(): void {
    this.history.save(this.history.key(this.documentId), this.messages)
  }

  /**
   * Build the short-term-memory window sent to the backend: the most recent
   * completed turns reduced to `{role, content}`. Skips in-flight/errored/empty
   * turns and drops the leading assistant greeting so history starts at a user
   * turn, then keeps only the last `CHAT_HISTORY_TURNS`.
   */
  private buildHistory(): ChatHistoryTurn[] {
    const usable = this.messages.filter(
      (m) => !m.isStreaming && !m.error && !!m.content
    )
    let start = 0
    while (start < usable.length && usable[start].role === 'assistant') {
      start++
    }
    return usable
      .slice(start)
      .slice(-CHAT_HISTORY_TURNS)
      .map((m) => ({ role: m.role, content: m.content }))
  }

  public get canClear(): boolean {
    return this.messages.some((m) => m.role === 'user')
  }

  public get modelLabel(): string {
    return (
      this.models.find((model) => model.id === this.selectedModel)?.name ||
      $localize`Default model`
    )
  }

  /** The greeting belongs to the empty state, rather than the transcript. */
  public get conversationMessages(): ChatMessage[] {
    const first = this.messages[0]
    return first?.role === 'assistant' && first.content === this.welcome
      ? this.messages.slice(1)
      : this.messages
  }

  public clear(): void {
    if (this.loading) {
      return
    }
    this.history.clear(this.history.key(this.documentId))
    this.messages = this.welcome
      ? [{ role: 'assistant', content: this.welcome }]
      : []
    this.input = ''
    this.hoveredCitation = null
    this.focusInput()
    this.render()
  }

  public onComposerEnter(event: KeyboardEvent): void {
    if (event.shiftKey || event.isComposing) return
    event.preventDefault()
    this.sendMessage()
  }

  sendMessage(): void {
    const prompt = this.input.trim()
    if (prompt === '' || this.loading || this.modelsLoading) {
      return
    }

    // Snapshot prior turns before pushing the new prompt so the history window
    // excludes the question we're about to ask.
    const history = this.buildHistory()

    this.followOutput = true
    this.messages.push({ role: 'user', content: prompt })
    this.input = ''
    this.focusInput()

    const assistantMessage: ChatMessage = {
      role: 'assistant',
      content: '',
      isStreaming: true,
      phase: 'preparing',
      steps: [],
      citations: new Map(),
    }
    this.messages.push(assistantMessage)
    this.loading = true
    this.scrollToBottom()

    const stream = this.selectedModel
      ? this.chatService.streamChat(
          this.documentId ?? null,
          prompt,
          history,
          this.selectedModel
        )
      : this.chatService.streamChat(this.documentId ?? null, prompt, history)
    this.streamSub = stream.subscribe({
      next: (event) => {
        if (!assistantMessage.isStreaming) return
        this.handleEvent(event, assistantMessage)
        if (event.type === 'token') {
          // A provider may send hundreds of tiny deltas in a burst. Parse and
          // paint at most once per 32ms, then flush immediately on completion.
          this.renderTimer ??= setTimeout(() => {
            this.renderTimer = undefined
            this.render()
            this.scrollToBottom()
          }, 32)
        } else {
          this.render()
          this.scrollToBottom()
        }
      },
      error: () => {
        if (!assistantMessage.content) {
          assistantMessage.content = $localize`⚠️ Sorry, there was an error processing your message. Please try again.`
        }
        assistantMessage.error = true
        this.finishMessage(assistantMessage)
        this.persist()
        this.render()
        this.scrollToBottom()
        this.focusInput()
      },
      complete: () => {
        this.finishMessage(assistantMessage)
        this.persist()
        this.render()
        this.scrollToBottom()
        this.focusInput()
      },
    })
  }

  /**
   * Run change detection for this view explicitly.
   *
   * The chat stream is read from a `fetch` ReadableStream, whose reader promises
   * aren't reliably patched by zone.js, so streamed updates — and the DOM (plus
   * `(click)` listeners) of the views they render, such as the search-overview
   * toggle — land outside Angular's zone. Out-of-zone changes don't trigger
   * change detection on their own (the answer wouldn't render live; the toggle
   * appeared dead until some unrelated event ran CD). Anything that mutates view
   * state off the back of the stream, or from a listener created by it, calls
   * this so the view updates immediately and predictably.
   */
  private render(): void {
    if (!this.destroyed) {
      this.cdr.detectChanges()
    }
  }

  private handleEvent(event: ChatEvent, message: ChatMessage): void {
    switch (event.type) {
      case 'status':
        message.phase = event.phase
        break
      case 'tool_call':
        message.steps = message.steps ?? []
        message.steps.push({
          id: event.id,
          name: event.name,
          query: event.query,
          status: 'running',
        })
        break
      case 'tool_result': {
        const step = message.steps?.find((s) => s.id === event.id)
        if (step) {
          step.status = 'done'
          step.count = event.count
          step.documents = event.documents
        }
        message.phase = 'thinking'
        break
      }
      case 'citation':
        message.citations = new Map(message.citations)
        message.citations.set(event.marker, {
          marker: event.marker,
          documentId: event.document_id,
          title: event.title,
          snippet: event.snippet,
        })
        break
      case 'token':
        message.content += event.text
        if (event.text) message.phase = 'answering'
        break
      case 'error':
        if (!message.content) message.content = event.message
        message.error = true
        this.finishMessage(message)
        this.persist()
        break
      case 'done':
        this.finishMessage(message)
        this.persist()
        break
    }
  }

  private finishMessage(message: ChatMessage): void {
    clearTimeout(this.renderTimer)
    this.renderTimer = undefined
    message.isStreaming = false
    message.phase = undefined
    for (const step of message.steps ?? []) {
      if (step.status === 'running') step.status = 'interrupted'
    }
    this.loading = false
  }

  /** Documents the answer actually cited (falls back to all for per-doc chat). */
  public citedReferences(message: ChatMessage): Citation[] {
    if (!message.citations?.size) {
      return []
    }
    const markers = new Set<number>()
    let match: RegExpExecArray | null
    const regex = new RegExp(CITATION_MARKER_RE)
    while ((match = regex.exec(message.content)) !== null) {
      markers.add(+match[1])
    }
    const all = [...message.citations.values()].sort(
      (a, b) => a.marker - b.marker
    )
    const used = all.filter((c) => markers.has(c.marker))
    if (used.length) {
      return used
    }
    // Per-document chat answers don't carry inline markers — show the sources
    // that were retrieved. Agentic answers show nothing if nothing was cited.
    return this.documentId != null ? all : []
  }

  /**
   * Expand/collapse a finished message's search overview. Persisted so the
   * chosen state survives a reload (the thread is restored from localStorage).
   *
   * Calls `render()` because this button is created while the answer streams in,
   * so its `(click)` listener is bound out-of-zone (see `render()`) and the
   * toggle would otherwise not refresh the view on its own.
   */
  public toggleSteps(message: ChatMessage): void {
    message.stepsExpanded = !message.stepsExpanded
    this.persist()
    this.render()
  }

  public activityLabel(message: ChatMessage): string {
    const active = message.steps?.find((step) => step.status === 'running')
    if (active) {
      return active.name === 'read_document'
        ? $localize`Reading document…`
        : $localize`Searching documents…`
    }
    switch (message.phase) {
      case 'retrieving':
        return $localize`Finding relevant passages…`
      case 'thinking':
        return $localize`Thinking…`
      case 'answering':
        return $localize`Writing answer…`
      default:
        return $localize`Preparing your question…`
    }
  }

  public onAnswerClick(event: MouseEvent): void {
    const anchor = (event.target as HTMLElement)?.closest<HTMLAnchorElement>(
      'a[href^="/documents/"]'
    )
    if (!anchor) {
      return
    }
    event.preventDefault()
    this.router.navigateByUrl(anchor.getAttribute('href') ?? anchor.pathname)
  }

  public onAnswerHover(event: MouseEvent, message: ChatMessage): void {
    const anchor = (event.target as HTMLElement)?.closest<HTMLAnchorElement>(
      'a[href^="/documents/"]'
    )
    if (!anchor || !message.citations?.size) {
      this.onAnswerLeave()
      return
    }
    const id = +(anchor.getAttribute('href')?.split('/').pop() ?? '')
    const citation = [...message.citations.values()].find(
      (c) => c.documentId === id
    )
    if (!citation) {
      this.onAnswerLeave()
      return
    }
    const containerRect =
      this.chatContainer?.nativeElement.getBoundingClientRect()
    const rect = anchor.getBoundingClientRect()
    this.popoverTop =
      rect.bottom - (containerRect?.top ?? 0) + this.scrollOffset() + 4
    this.popoverLeft = rect.left - (containerRect?.left ?? 0)
    this.hoveredCitation = citation
    // Same out-of-zone caveat as the toggle: this listener is bound while the
    // answer streams in, so refresh the popover explicitly.
    this.render()
  }

  public onAnswerLeave(): void {
    this.hoveredCitation = null
    this.render()
  }

  private scrollOffset(): number {
    return this.chatContainer?.nativeElement.scrollTop ?? 0
  }

  /**
   * Keep the cursor in the input so the user can keep replying without having
   * to click back into the box after each answer. Deferred a tick so it runs
   * after the view (re-)renders.
   */
  private focusInput(): void {
    setTimeout(() => this.chatInput?.nativeElement.focus())
  }

  private scrollToBottom(): void {
    setTimeout(() => {
      if (!this.destroyed && this.followOutput && this.chatContainer) {
        this.chatContainer.nativeElement.scrollTop =
          this.chatContainer.nativeElement.scrollHeight
      }
    })
  }
}
