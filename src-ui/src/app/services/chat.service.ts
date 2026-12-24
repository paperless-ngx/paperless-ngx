import {
  HttpClient,
  HttpDownloadProgressEvent,
  HttpEventType,
} from '@angular/common/http'
import { inject, Injectable } from '@angular/core'
import { distinctUntilChanged, filter, map, Observable } from 'rxjs'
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

export interface ParsedChatResponse {
  content: string
  isError?: boolean
  references?: ChatReference[]
}

export const CHAT_METADATA_DELIMITER = '\n\n__PAPERLESS_CHAT_METADATA__'

export function parseChatResponse(response: string): ParsedChatResponse {
  const delimiterIndex = response.indexOf(CHAT_METADATA_DELIMITER)

  if (delimiterIndex === -1) {
    return { content: response }
  }

  const metadataString = response.slice(
    delimiterIndex + CHAT_METADATA_DELIMITER.length
  )

  try {
    const metadata = JSON.parse(metadataString) as {
      error?: boolean
      references?: ChatReference[]
    }

    return {
      content: response.slice(0, delimiterIndex),
      isError: metadata.error === true,
      references: metadata.references ?? [],
    }
  } catch {
    return {
      content: response.slice(0, delimiterIndex),
    }
  }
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
  ): Observable<string> {
    return this.http
      .post(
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
      .pipe(
        map((event) => {
          if (event.type === HttpEventType.DownloadProgress) {
            return (event as HttpDownloadProgressEvent).partialText!
          }
          // The final progress event may not include the metadata trailer.
          if (event.type === HttpEventType.Response) return event.body
        }),
        filter((chunk) => !!chunk),
        distinctUntilChanged()
      )
  }
}
