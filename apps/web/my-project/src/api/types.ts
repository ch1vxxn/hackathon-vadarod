export type Action = 'confirm' | 'cancel' | 'explain' | 'retry'
export interface Draft {
  draftId: string
  version: number
  amount: string
  currency: string
  payerAccount: string
  recipientName: string
  recipientAccount: string
  purpose: string
  commission: string | null
}
interface Payloads {
  user_text: Record<string, never>
  clarification: { missing: string[] }
  search_result: {
    items: {
      documentId: number
      date: string
      amount: string
      currency: string
      purpose: string
      status: string
    }[]
  }
  draft: Draft
  forecast: {
    asOf: string
    until: string
    balance: string
    currency: string
    remaining: string
    items: { date: string; amount: string; source: string }[]
    assumptions?: string[]
    commission: string | null
  }
  payment_status: { draftId: string; documentId?: number; status: string }
  explanation: { steps: string[]; sources: string[]; assumptions: string[] }
  error: { code: string; currentDraft?: Draft }
  legal_answer: {
    status: string
    asOf: string
    claims: { text: string; sourceIds: string[] }[]
    citations: {
      id: string
      url: string
      title: string
      locator: string
      asOf: string
      excerpt: string
    }[]
  }
}
export type Kind = keyof Payloads
export type Message<K extends Kind = Kind> = {
  [P in K]: {
    kind: P
    messageId: string
    traceId: string
    role: 'assistant' | 'user'
    text: string
    data: Payloads[P]
    actions: Action[]
  }
}[K]
export interface Conversation {
  conversationId: string
  messages: Message[]
  activeDraft: Draft | null
}
export type InputMode = 'text' | 'voice'
export interface Adapter {
  create(): Promise<{ conversationId: string }>
  read(id: string): Promise<Conversation>
  send(id: string, clientMessageId: string, text: string, inputMode: InputMode): Promise<Message>
  decide?(
    id: string,
    actionId: string,
    version: number,
    decision: 'confirm' | 'cancel',
  ): Promise<Message>
  explain?(traceId: string): Promise<Message>
}
export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public currentDraft?: Draft,
    public traceId?: string,
    public code?: string,
  ) {
    super(message)
  }
}
export const money = (amount: string, currency: string) =>
  amount.replace(/\B(?=(\d{3})+(?:\.|$))/g, ' ').replace('.', ',') + ' ' + currency
export const uid = () => crypto.randomUUID()
