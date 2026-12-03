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
  recipientUnp?: string
  recipientBic?: string
  sourceDocumentId?: number | null
  status?: string
  availableBalance?: string
}
export type DraftRef = Pick<Draft, 'draftId' | 'version'>
export interface SearchItem {
  documentId: number
  date: string
  amount: string
  currency: string
  purpose: string
  status: string
  recipientName?: string
}
export interface ForecastItem {
  date: string
  amount: string
  source: string
  label?: string
  estimated?: boolean
}
export interface Deficit {
  date: string
  amount: string
}
export interface IncomeScenario {
  items: ForecastItem[]
  remaining: string
  firstDeficit: Deficit | null
}
interface Payloads {
  user_text: Record<string, never>
  assistant_text: Record<string, never>
  clarification: {
    missing: string[]
    accounts?: string[]
    suggestedAccount?: string | null
    candidates?: { name: string; unp: string }[]
    payrollOptions?: { label: string; value: string }[]
    items?: SearchItem[]
    sourceDocumentId?: number | null
    deficit?: string
    currency?: string
  }
  search_result: { items: SearchItem[] }
  draft: Draft
  forecast: {
    account?: string
    asOf: string
    until: string
    balance: string
    currency: string
    remaining: string
    items: ForecastItem[]
    assumptions?: string[]
    commission: string | null
    firstDeficit?: Deficit | null
    unknownExpenses?: string[]
    incomeScenario?: IncomeScenario | null
  }
  payment_status: { draftId: string; documentId?: number | null; version?: number; status: string }
  explanation: { steps: string[]; sources: string[]; assumptions: string[] }
  error: { code: string; currentDraft?: Draft }
  legal_answer: {
    forecast?: Payloads['forecast']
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
export interface Operation {
  documentId: number
  executedAt: string
  amount: string
  currency: string | null
  recipientName: string | null
  purpose: string | null
}
export type InputMode = 'text' | 'voice'
export interface SmsChallenge {
  challengeId: string
  maskedPhone: string
  expiresAt: string
  resendAt: string
  demo: boolean
}
export interface SmsProof {
  challengeId: string
  code: string
}
export type GenerationDelta =
  | { type: 'thinking_summary'; text: string; mode: 'append' | 'replace' }
  | { type: 'token'; text: string }
export interface GenerationStream {
  signal: AbortSignal
  accepted(): void
  start(traceId: string): void
  update(event: GenerationDelta): void
}
export interface Adapter {
  recentOperations(): Promise<Operation[]>
  requestSms(id: string, version: number): Promise<SmsChallenge>
  create(): Promise<{ conversationId: string }>
  read(id: string): Promise<Conversation>
  send(
    id: string,
    clientMessageId: string,
    text: string,
    inputMode: InputMode,
    draftRef?: DraftRef,
    stream?: GenerationStream,
  ): Promise<Message>
  decide(
    id: string,
    actionId: string,
    version: number,
    decision: 'confirm' | 'cancel',
    proof?: SmsProof,
  ): Promise<Message>
  explain(traceId: string): Promise<Message<'explanation'>>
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
