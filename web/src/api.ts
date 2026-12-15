export type Source = { n: number; title?: string | null; link?: string | null; as_of?: string | null }

export type StreamEvent =
  | { type: 'status'; text: string }
  | { type: 'draft'; text: string }
  | { type: 'draft_reset' }
  | {
      type: 'final'
      source: 'register' | 'documents' | 'web' | 'clarify' | 'none'
      answer: string
      sources: Source[]
      reason?: string
      note?: string
      notes?: string[]
      options?: { label: string; append: string }[]
      free_text?: boolean
      parts?: { question: string; source: string }[]
      timings?: Record<string, number>
      cached?: boolean
    }
  | { type: 'error'; text: string }

/** POST /ask/stream and call onEvent for each newline-delimited JSON event. */
export async function askStream(question: string, onEvent: (e: StreamEvent) => void, signal: AbortSignal) {
  const res = await fetch('/ask/stream', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question }),
    signal,
  })
  if (!res.ok || !res.body) throw new Error(`Server error ${res.status}`)
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const lines = buffer.split('\n')
    buffer = lines.pop() ?? ''
    for (const line of lines) if (line.trim()) onEvent(JSON.parse(line))
  }
  if (buffer.trim()) onEvent(JSON.parse(buffer))
}

export async function sendRating(body: {
  question: string
  answer: string
  source: string
  sources: Source[]
  rating: 1 | -1
  comment?: string
}) {
  const res = await fetch('/feedback', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!res.ok) throw new Error(`Server error ${res.status}`)
}
