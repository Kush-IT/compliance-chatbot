import { Fragment, useEffect, useRef, useState, type ReactNode } from 'react'
import { askStream, sendRating, type Source, type StreamEvent } from './api'

type Final = Extract<StreamEvent, { type: 'final' }>

type Turn = {
  id: number
  question: string
  status?: string
  draft: string
  final?: Final
  error?: string
  started: number
  seconds?: number
  rated?: 1 | -1
}

const EXAMPLES = [
  'When is GSTR-3B due?',
  'What is the TDS rate on rent?',
  'When is LLP Form 11 due and what is the late fee?',
  'When are AOC-4 and MGT-7 due?',
  'What are the ESI contribution rates?',
  'Can I claim ITC on a car for the director?',
]

const MAX_QUESTION = 400 // characters; the server enforces the same limit
const STORE_KEY = 'compliance-chat'

const SOURCE_LABEL: Record<Final['source'], string> = {
  register: 'Compliance register',
  documents: 'Official documents',
  web: 'Official website (live, not reviewed)',
  clarify: 'One question first',
  none: 'No verified answer',
}

// Field labels of a register answer ("Due: ...", "Rate: ...") shown in bold.
const LABEL = /^(Due|Rate|Rates|Late fee \/ penalty|Applies to|Where|Relief|Note|Caution|Source|Related):\s*/
const LINK_OR_CITE = /(https?:\/\/[^\s,;)]+|\[\d+\])/g

/** One line: [n] markers become links to the source below, URLs become links. */
function Inline({ text, sources, turnId }: { text: string; sources: Source[]; turnId: number }) {
  return (
    <>
      {text.split(LINK_OR_CITE).map((part, i) => {
        const cite = part.match(/^\[(\d+)\]$/)
        if (cite && sources.some((s) => s.n === Number(cite[1])))
          return (
            <a key={i} className="cite" href={`#src-${turnId}-${cite[1]}`} aria-label={`Source ${cite[1]}`}>
              {cite[1]}
            </a>
          )
        if (/^https?:\/\//.test(part))
          return (
            <a key={i} href={part} target="_blank" rel="noreferrer" className="url">
              {part.replace(/^https?:\/\/(www\.)?/, '')}
            </a>
          )
        return <Fragment key={i}>{part}</Fragment>
      })}
    </>
  )
}

/** The answer, line by line: part headings for split questions, bold field labels, a highlighted caution. */
function AnswerText({ final, turnId }: { final: Final; turnId: number }) {
  const multi = (final.parts?.length ?? 0) > 1
  const blocks: ReactNode[] = []
  final.answer.split('\n').forEach((line, i) => {
    if (!line.trim()) return
    if (multi && /^\d+\.\s.+\?$/.test(line)) {
      blocks.push(<h3 key={i} className="part-q">{line}</h3>)
      return
    }
    const label = line.match(LABEL)
    const rest = label ? line.slice(label[0].length) : line
    blocks.push(
      <p key={i} className={label?.[1] === 'Caution' ? 'line caution' : 'line'}>
        {label && <strong>{label[1]}: </strong>}
        <Inline text={rest} sources={final.sources} turnId={turnId} />
      </p>,
    )
  })
  return <div className="answer-text">{blocks}</div>
}

function Sources({ sources, turnId }: { sources: Source[]; turnId: number }) {
  if (!sources.length) return null
  return (
    <details className="sources" open>
      <summary>Sources ({sources.length})</summary>
      <ol>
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
    </details>
  )
}

function CopyButton({ text }: { text: string }) {
  const [done, setDone] = useState(false)
  return (
    <button
      className="ghost small"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text)
          setDone(true)
          setTimeout(() => setDone(false), 1500)
        } catch {
          /* clipboard not allowed: nothing to do */
        }
      }}
    >
      {done ? 'Copied' : 'Copy'}
    </button>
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

  if (turn.rated) return <span className="rated">Thanks for the feedback.</span>
  return (
    <span className="rating">
      {!asking ? (
        <>
          <span>Helpful?</span>
          <button className="ghost small" onClick={() => submit(1)} aria-label="Helpful">👍</button>
          <button className="ghost small" onClick={() => setAsking(true)} aria-label="Not helpful">👎</button>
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
          <button type="submit" className="small">Send</button>
          <button type="button" className="ghost small" onClick={() => setAsking(false)}>Cancel</button>
        </form>
      )}
      {error && <span className="error-text">{error}</span>}
    </span>
  )
}

/** Seconds since the question was asked, ticking while the answer is on its way. */
function Elapsed({ started }: { started: number }) {
  const [now, setNow] = useState(Date.now())
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(t)
  }, [])
  return <span className="elapsed">{Math.max(0, Math.round((now - started) / 1000))} s</span>
}

function TurnView({ turn, onRated, onAsk, last }: {
  turn: Turn; onRated: (r: 1 | -1) => void; onAsk: (q: string) => void; last: boolean
}) {
  const final = turn.final
  return (
    <div className="turn">
      <div className="question">{turn.question}</div>
      <div className="bot">
        {final ? (
          <>
            <div className={`badge ${final.source}`}>
              {SOURCE_LABEL[final.source]}
              {turn.seconds !== undefined && <span className="secs"> · {turn.seconds.toFixed(0)} s</span>}
            </div>
            {final.notes?.map((n) => <p key={n} className="period-note">{n}</p>)}
            <AnswerText final={final} turnId={turn.id} />
            {final.source === 'clarify' ? (
              <div className="examples">
                {final.options?.map((o) => (
                  <button key={o.label} className="chip" disabled={!last} onClick={() => onAsk(turn.question + o.append)}>
                    {o.label}
                  </button>
                ))}
                {final.free_text && last && <span className="hint">or type your answer below with the State name</span>}
              </div>
            ) : (
              <Sources sources={final.sources} turnId={turn.id} />
            )}
            {final.note && <p className="web-note">{final.note}</p>}
            {final.source !== 'none' && final.source !== 'clarify' && (
              <p className="disclaimer">Draft dataset, not legal advice. Check the source before relying on it.</p>
            )}
            {final.source !== 'clarify' && (
              <div className="actions">
                <CopyButton text={final.answer} />
                <Rating turn={turn} onRated={onRated} />
              </div>
            )}
          </>
        ) : turn.error ? (
          <div className="error-text">{turn.error}</div>
        ) : (
          <>
            <div className="status" role="status" aria-live="polite">
              <span className="spinner" />
              <span>{turn.status || 'Searching…'}</span>
              <Elapsed started={turn.started} />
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

/** Finished turns from this browser tab, so a reload keeps the chat. */
function loadTurns(): Turn[] {
  try {
    const saved = JSON.parse(sessionStorage.getItem(STORE_KEY) || '[]') as Turn[]
    return saved.filter((t) => t.final || t.error)
  } catch {
    return []
  }
}

export default function App() {
  const [turns, setTurns] = useState<Turn[]>(loadTurns)
  const [input, setInput] = useState('')
  const abortRef = useRef<AbortController | null>(null)
  const endRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)
  const busy = turns.some((t) => !t.final && !t.error)
  const lastFinal = turns[turns.length - 1]?.final

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [turns.length, lastFinal])

  useEffect(() => {
    sessionStorage.setItem(STORE_KEY, JSON.stringify(turns.filter((t) => t.final || t.error)))
  }, [turns])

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
    inputRef.current?.focus()
  }

  function newChat() {
    abortRef.current?.abort()
    setTurns([])
    setInput('')
    inputRef.current?.focus()
  }

  return (
    <div className="app">
      <header>
        <div>
          <h1>Compliance assistant</h1>
          <p>GST, TDS and income tax, Companies Act, LLP, FEMA, EPF, ESI and labour. Answers come only from the
            compliance register and official documents.</p>
        </div>
        {turns.length > 0 && (
          <button className="ghost" onClick={newChat}>New chat</button>
        )}
      </header>

      <main>
        {turns.length === 0 && (
          <div className="empty">
            <p>Ask about a due date, rate, form or penalty. You can ask two or three things at once.</p>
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
          <TurnView key={t.id} turn={t} onAsk={ask} last={i === turns.length - 1}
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
        <div className="question-box">
          <textarea
            ref={inputRef}
            autoFocus
            value={input}
            maxLength={MAX_QUESTION}
            rows={2}
            aria-label="Your question"
            placeholder="Ask about a due date, form, rate, penalty or rule…  (Enter to send, Shift+Enter for a new line)"
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault()
                ask(input)
              }
            }}
          />
          <span className={input.length >= MAX_QUESTION ? 'counter full' : 'counter'}>{input.length}/{MAX_QUESTION}</span>
        </div>
        {busy ? (
          <button type="button" onClick={() => abortRef.current?.abort()}>Stop</button>
        ) : (
          <button type="submit" disabled={input.trim().length < 3}>Ask</button>
        )}
      </form>
    </div>
  )
}
