import { useEffect, useRef, useState } from 'react'
import { askStream, sendRating, type Source, type StreamEvent } from './api'

type Turn = {
  id: number
  question: string
  status?: string
  draft: string
  final?: Extract<StreamEvent, { type: 'final' }>
  error?: string
  started: number
  seconds?: number
  rated?: 1 | -1
}

const EXAMPLES = [
  'When is GSTR-3B due?',
  'Who needs to file GSTR-9C?',
  'Does a One Person Company need to hold an AGM?',
  'What are the ESI contribution rates?',
]

const SOURCE_LABEL = {
  register: 'Compliance register',
  documents: 'Official documents',
  web: 'Official website (live, not reviewed)',
  clarify: 'One question first',
  none: 'No verified answer',
}

/** Show text with [n] citation markers as small links to the matching source. */
function AnswerText({ text, sources, turnId }: { text: string; sources: Source[]; turnId: number }) {
  const parts = text.split(/(\[\d\])/g)
  return (
    <p className="answer-text">
      {parts.map((part, i) => {
        const m = part.match(/^\[(\d)\]$/)
        if (m && sources.some((s) => s.n === Number(m[1])))
          return (
            <a key={i} className="cite" href={`#src-${turnId}-${m[1]}`}>
              {m[1]}
            </a>
          )
        return <span key={i}>{part}</span>
      })}
    </p>
  )
}

function Sources({ sources, turnId }: { sources: Source[]; turnId: number }) {
  if (!sources.length) return null
  return (
    <ol className="sources">
      {sources.map((s) => (
        <li key={s.n} id={`src-${turnId}-${s.n}`}>
          <span className="src-n">{s.n}</span>
          <div>
            {s.link ? (
              <a href={s.link} target="_blank" rel="noreferrer">
                {s.title || s.link}
              </a>
            ) : (
              <span>{s.title}</span>
            )}
            {s.as_of && <div className="as-of">As of: {s.as_of}</div>}
          </div>
        </li>
      ))}
    </ol>
  )
}

function Rating({ turn, onRated }: { turn: Turn; onRated: (r: 1 | -1) => void }) {
  const [asking, setAsking] = useState(false)
  const [comment, setComment] = useState('')
  const [error, setError] = useState('')
  const final = turn.final!

  async function submit(rating: 1 | -1, note?: string) {
    try {
      await sendRating({ question: turn.question, answer: final.answer, source: final.source,
        sources: final.sources, rating, comment: note || undefined })
      onRated(rating)
      setAsking(false)
    } catch {
      setError('Could not save the rating. Is the server running?')
    }
  }

  if (turn.rated)
    return <div className="rated">{turn.rated === 1 ? 'Thanks for the feedback.' : 'Thanks: sent to the reviewer.'}</div>
  return (
    <div className="rating">
      {!asking ? (
        <>
          <span>Was this helpful?</span>
          <button className="ghost" onClick={() => submit(1)} aria-label="Helpful">👍</button>
          <button className="ghost" onClick={() => setAsking(true)} aria-label="Not helpful">👎</button>
        </>
      ) : (
        <form
          className="comment"
          onSubmit={(e) => {
            e.preventDefault()
            submit(-1, comment)
          }}
        >
          <input autoFocus value={comment} maxLength={1000} onChange={(e) => setComment(e.target.value)}
            placeholder="What was wrong? (optional)" />
          <button type="submit">Send</button>
          <button type="button" className="ghost" onClick={() => setAsking(false)}>Cancel</button>
        </form>
      )}
      {error && <span className="error-text">{error}</span>}
    </div>
  )
}

function TurnView({ turn, onRated, now, onAsk, last }: {
  turn: Turn; onRated: (r: 1 | -1) => void; now: number; onAsk: (q: string) => void; last: boolean
}) {
  return (
    <div className="turn">
      <div className="question">{turn.question}</div>
      <div className="bot">
        {turn.final ? (
          <>
            <div className={`badge ${turn.final.source}`}>
              {SOURCE_LABEL[turn.final.source]}
              {turn.seconds !== undefined && <span className="secs"> · {turn.seconds.toFixed(0)} s</span>}
            </div>
            {turn.final.notes?.map((n) => <p key={n} className="period-note">{n}</p>)}
            <AnswerText text={turn.final.answer} sources={turn.final.sources} turnId={turn.id} />
            {turn.final.source === 'clarify' ? (
              <div className="examples">
                {turn.final.options?.map((o) => (
                  <button key={o.label} className="chip" disabled={!last} onClick={() => onAsk(turn.question + o.append)}>
                    {o.label}
                  </button>
                ))}
                {turn.final.free_text && last && <span className="hint">or type your answer below with the State name</span>}
              </div>
            ) : (
              <Sources sources={turn.final.sources} turnId={turn.id} />
            )}
            {turn.final.note && <p className="web-note">{turn.final.note}</p>}
            {turn.final.source !== 'none' && turn.final.source !== 'clarify' && (
              <p className="disclaimer">Draft dataset, not legal advice. Check the source before relying on it.</p>
            )}
            {turn.final.source !== 'clarify' && <Rating turn={turn} onRated={onRated} />}
          </>
        ) : turn.error ? (
          <div className="error-text">{turn.error}</div>
        ) : (
          <>
            <div className="status">
              <span className="spinner" /> {turn.status || 'Working'}… {Math.floor((now - turn.started) / 1000)} s
            </div>
            {turn.draft && (
              <div className="draft">
                <div className="draft-label">Draft, checking against the sources</div>
                <p>{turn.draft}</p>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  )
}

export default function App() {
  const [turns, setTurns] = useState<Turn[]>([])
  const [input, setInput] = useState('')
  const [now, setNow] = useState(Date.now())
  const abortRef = useRef<AbortController | null>(null)
  const endRef = useRef<HTMLDivElement>(null)
  const busy = turns.some((t) => !t.final && !t.error)

  useEffect(() => {
    if (!busy) return
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [busy])

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" })
  }, [turns.length, turns[turns.length - 1]?.final])

  const update = (id: number, change: (t: Turn) => Partial<Turn>) =>
    setTurns((all) => all.map((t) => (t.id === id ? { ...t, ...change(t) } : t)))

  async function ask(question: string) {
    question = question.trim()
    if (question.length < 3 || busy) return
    const id = Date.now()
    setTurns((all) => [...all, { id, question, draft: '', started: Date.now() }])
    setInput('')
    const controller = new AbortController()
    abortRef.current = controller
    try {
      await askStream(
        question,
        (e) => {
          if (e.type === 'status') update(id, () => ({ status: e.text }))
          else if (e.type === 'draft') update(id, (t) => ({ draft: t.draft + e.text }))
          else if (e.type === 'draft_reset') update(id, () => ({ draft: '' }))
          else if (e.type === 'final') update(id, (t) => ({ final: e, seconds: (Date.now() - t.started) / 1000 }))
          else if (e.type === 'error') update(id, () => ({ error: e.text }))
        },
        controller.signal,
      )
      update(id, (t) => (t.final || t.error ? {} : { error: 'The answer was cut off. Try again.' }))
    } catch (err) {
      const stopped = (err as Error).name === 'AbortError'
      update(id, () => ({ error: stopped ? 'Stopped.' : 'Could not reach the server. Is it running?' }))
    }
  }

  return (
    <div className="app">
      <header>
        <a className="header-link" href="#review">Expert review</a>
        <h1>Compliance assistant</h1>
        <p>GST, TDS, Companies Act, EPF and ESI. Answers come only from the compliance register and official documents.</p>
      </header>

      <main>
        {turns.length === 0 && (
          <div className="empty">
            <p>Try a question:</p>
            <div className="examples">
              {EXAMPLES.map((q) => (
                <button key={q} className="chip" onClick={() => ask(q)}>
                  {q}
                </button>
              ))}
            </div>
          </div>
        )}
        {turns.map((t, i) => (
          <TurnView key={t.id} turn={t} now={now} onAsk={ask} last={i === turns.length - 1}
            onRated={(r) => update(t.id, () => ({ rated: r }))} />
        ))}
        <div ref={endRef} />
      </main>

      <form
        className="composer"
        onSubmit={(e) => {
          e.preventDefault()
          ask(input)
        }}
      >
        <textarea
          value={input}
          maxLength={500}
          rows={2}
          placeholder="Ask about a due date, form, penalty or rule…"
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault()
              ask(input)
            }
          }}
        />
        {busy ? (
          <button type="button" onClick={() => abortRef.current?.abort()}>Stop</button>
        ) : (
          <button type="submit" disabled={input.trim().length < 3}>Ask</button>
        )}
      </form>
    </div>
  )
}
