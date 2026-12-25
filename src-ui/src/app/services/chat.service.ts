import { HttpClient, HttpEventType } from '@angular/common/http'
import { inject, Injectable } from '@angular/core'
import { defer, mergeMap, Observable } from 'rxjs'
import { environment } from 'src/environments/environment'

export interface ChatMessage {
  role: 'user' | 'assistant'
  content: string
  isStreaming?: boolean
  isError?: boolean
  references?: ChatReference[]
}

export interface ChatHistoryMessage {
  role: 'user' | 'assistant'
  content: string
}

// Must not exceed the backend's MAX_CHAT_HISTORY_MESSAGES and
// MAX_CHAT_HISTORY_MESSAGE_LENGTH
export const CHAT_HISTORY_MAX_MESSAGES = 6
export const CHAT_HISTORY_MAX_MESSAGE_LENGTH = 4000

export interface ChatReference {
  id: number
  title: string
}

export enum ChatEventType {
  CONTENT = 'content',
  REFERENCES = 'references',
  ERROR = 'error',
}

export type ChatEvent =
  | { type: ChatEventType.CONTENT | ChatEventType.ERROR; data: string }
  | { type: ChatEventType.REFERENCES; data: ChatReference[] }

function parseChatEvent(frame: string): ChatEvent {
  const match = /^event: ([^\r\n]+)\r?\ndata: (.+)$/.exec(frame)
  if (!match) throw new Error('Invalid chat event')
  const [, type, payload] = match
  const data = JSON.parse(payload)
  if (type === ChatEventType.REFERENCES && Array.isArray(data))
    return { type, data }
  if (
    (type === ChatEventType.CONTENT || type === ChatEventType.ERROR) &&
    typeof data === 'string'
  ) {
    return { type, data }
  }
  throw new Error('Invalid chat event data')
}

@Injectable({
  providedIn: 'root',
})
export class ChatService {
  private http: HttpClient = inject(HttpClient)

  streamChat(
    documentId: number,
    prompt: string,
    history: ChatHistoryMessage[] = []
  ): Observable<ChatEvent> {
    const response = this.http.post(
      `${environment.apiBaseUrl}documents/chat/`,
      {
        document_id: documentId,
        q: prompt,
        history,
      },
      {
        observe: 'events',
        reportProgress: true,
        responseType: 'text',
        withCredentials: true,
      }
    )

    return defer(() => {
      let offset = 0
      return response.pipe(
        mergeMap((event) => {
          if (
            event.type !== HttpEventType.DownloadProgress &&
            event.type !== HttpEventType.Response
          ) {
            return []
          }
          const final = event.type === HttpEventType.Response
          const text = final ? event.body : event.partialText
          if (!text) return []
          const frames = text.slice(offset).split(/\r?\n\r?\n/)
          const pending = frames.pop()!
          if (final && pending) throw new Error('Incomplete chat event')
          offset = text.length - pending.length
          return frames.map(parseChatEvent)
        })
      )
    })
  }
}
