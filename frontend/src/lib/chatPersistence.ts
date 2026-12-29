import type { ReplyTarget } from './chatRequests.ts'
import { holdSaveDuringRetry } from './chatRetry.ts'
import { serializeConversation, type ChatMessage, type writeConversation } from './conversation.ts'
import { apiCorpus, CORPORA, type Corpus } from './topics.ts'

export function createChatPersistence(write: typeof writeConversation) {
  // Ignore timestamps when comparing saves, and never write per streamed token.
  const saved: Partial<Record<Corpus, string | null>> = {}

  function remember(corpus: Corpus, messages: ChatMessage[]) {
    saved[corpus] = serializeConversation(messages, 0)
  }

  function save(conversations: Record<Corpus, ChatMessage[]>, retry: ReplyTarget | null) {
    for (const corpus of CORPORA) {
      const messages = conversations[corpus]
      const signature = serializeConversation(messages, 0)
      if (!(corpus in saved)) {
        // First render after load. Rewriting here would only extend expiry.
        saved[corpus] = signature
        continue
      }
      if (saved[corpus] === signature) continue
      // Keep the failed attempt on disk until its replacement settles so a
      // reload mid-retry still shows the failure reply and offers Retry.
      if (retry?.corpus === corpus && holdSaveDuringRetry(messages, retry.messageId)) continue
      saved[corpus] = signature
      write(apiCorpus(corpus), signature === null ? null : serializeConversation(messages))
    }
  }

  return { remember, save }
}
