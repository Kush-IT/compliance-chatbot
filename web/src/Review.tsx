import { useEffect, useState } from 'react'

type Update = {
  id: number; found_on: string; url: string; title: string | null; site: string | null; change: string
  kind: string; due_date: string; register_rows: string | null; excerpt: string | null; status: string
  importance: number | null; reviewed_on?: string | null; note?: string | null
}
type WebAnswer = { id: number; created_at: string; question: string; answer: string; sources: string | null }
type Rated = { id: number; created_at: string; question: string; answer: string; comment: string | null; source: string | null }
type Items = { updates: Update[]; routine: Update[]; decided: Update[]; web_answers: WebAnswer[]; ratings: Rated[] }

async function post(url: string, body: unknown) {
  const res = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  if (!res.ok) throw new Error(`Server error ${res.status}`)
  return res.json()
}

function link(url: string) {
  return url.startsWith('http') ? <a href={url} target="_blank" rel="noreferrer">{url}</a> : <code>{url}</code>
}

function UpdateCard({ u, onDone }: { u: Update; onDone: () => void }) {
  const [note, setNote] = useState('')
  const [full, setFull] = useState<string | null>(null)
  const [error, setError] = useState('')
  async function decide(action: 'approve' | 'reject') {
    try {
      await post('/review/updates', { ids: [u.id], action, note: note || undefined })
      onDone()
    } catch (e) { setError((e as Error).message) }
  }
  async function showFull() {
    const res = await fetch(`/review/updates/${u.id}/text`)
    setFull(res.ok ? (await res.json()).text : 'No saved copy.')
  }
  return (
    <div className="card">
      <div className="card-head">
        <span className={`tag ${u.due_date === 'yes' ? 'due' : ''}`}>{u.due_date === 'yes' ? 'Due date / late fee' : u.kind}</span>
        <strong>{u.title || '(no title)'}</strong>
      </div>
      <div className="meta">{u.change} page · {u.site} · found {u.found_on} · {link(u.url)}</div>
      {u.register_rows && <div className="meta">May affect register: <b>{u.register_rows}</b> (edit the register yourself, then re-import)</div>}
      {u.excerpt && <pre className="excerpt">{u.excerpt}</pre>}
      {full === null ? <button className="ghost small" onClick={showFull}>Show full text</button> : <pre className="excerpt full">{full}</pre>}
      <div className="actions">
        <input value={note} maxLength={1000} onChange={(e) => setNote(e.target.value)} placeholder="Note (optional), e.g. register #5 updated" />
        <button onClick={() => decide('approve')}>Approve: bot may use it</button>
        <button className="ghost" onClick={() => decide('reject')}>Reject</button>
      </div>
      {error && <span className="error-text">{error}</span>}
    </div>
  )
}

export default function Review() {
  const [items, setItems] = useState<Items | null>(null)
  const [weekly, setWeekly] = useState('')
  const [error, setError] = useState('')
  const [showRoutine, setShowRoutine] = useState(false)

  async function load() {
    try {
      const res = await fetch('/review/items')
      if (!res.ok) throw new Error(`Server error ${res.status}`)
      setItems(await res.json())
    } catch (e) { setError((e as Error).message) }
  }
  async function loadWeekly() {
    const res = await fetch('/review/weekly')
    if (res.ok) setWeekly((await res.json()).markdown)
  }
  useEffect(() => { load() }, [])

  async function approveRoutine() {
    if (!items?.routine.length) return
    await post('/review/updates', { ids: items.routine.map((u) => u.id), action: 'approve', note: 'routine change' })
    load()
  }
  async function mark(kind: 'web_answers' | 'ratings', id: number, status: string) {
    await post(`/review/${kind}`, { id, status })
    load()
  }

  return (
    <div className="app review">
      <header>
        <h1>Expert review</h1>
        <p>New official pages wait here until you approve them; the bot does not use them before that. <a href="#">Back to chat</a></p>
      </header>
      <main>
        {error && <p className="error-text">{error}</p>}
        {!items ? <p className="muted">Loading…</p> : (
          <>
            <h2>Possible rule changes ({items.updates.length})</h2>
            {items.updates.length === 0 && <p className="muted">Nothing waiting.</p>}
            {items.updates.map((u) => <UpdateCard key={u.id} u={u} onDone={load} />)}

            <h2>Routine page changes ({items.routine.length})</h2>
            <p className="muted">Layout or ordinary page changes with nothing that looks like a new rule.</p>
            {items.routine.length > 0 && (
              <div className="actions">
                <button className="ghost" onClick={() => setShowRoutine(!showRoutine)}>{showRoutine ? 'Hide' : 'Show'} them</button>
                <button onClick={approveRoutine}>Approve all {items.routine.length}</button>
              </div>
            )}
            {showRoutine && items.routine.map((u) => <UpdateCard key={u.id} u={u} onDone={load} />)}

            <h2>Answers taken from live websites ({items.web_answers.length})</h2>
            {items.web_answers.map((w) => (
              <div className="card" key={w.id}>
                <div className="meta">{w.created_at.slice(0, 16).replace('T', ' ')}</div>
                <div><b>Q:</b> {w.question}</div>
                <div className="answer-text"><b>A:</b> {w.answer}</div>
                <div className="actions">
                  <button onClick={() => mark('web_answers', w.id, 'approved')}>Correct</button>
                  <button className="ghost" onClick={() => mark('web_answers', w.id, 'rejected')}>Wrong</button>
                </div>
              </div>
            ))}

            <h2>Answers users marked not helpful ({items.ratings.length})</h2>
            {items.ratings.map((r) => (
              <div className="card" key={r.id}>
                <div className="meta">{r.created_at.slice(0, 16).replace('T', ' ')} · from {r.source}</div>
                <div><b>Q:</b> {r.question}</div>
                <div className="answer-text"><b>A:</b> {r.answer}</div>
                {r.comment && <div className="meta">User said: {r.comment}</div>}
                <div className="actions">
                  <button onClick={() => mark('ratings', r.id, 'correct')}>Answer was correct</button>
                  <button className="ghost" onClick={() => mark('ratings', r.id, 'wrong')}>Answer was wrong</button>
                </div>
              </div>
            ))}

            {items.decided.length > 0 && (
              <>
                <h2>Recently decided</h2>
                <ul className="decided">
                  {items.decided.map((u) => (
                    <li key={u.id}>{u.reviewed_on} · <b>{u.status}</b> · {u.title || u.url}{u.note ? ` — ${u.note}` : ''}</li>
                  ))}
                </ul>
              </>
            )}

            <h2>Weekly freshness report</h2>
            <button className="ghost" onClick={loadWeekly}>{weekly ? 'Refresh' : 'Show'} report</button>
            {weekly && <pre className="excerpt full">{weekly}</pre>}
          </>
        )}
      </main>
    </div>
  )
}
