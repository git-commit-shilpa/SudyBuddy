import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Check, PartyPopper, RotateCcw, Shuffle, X } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api/client'
import type { Card, Deck } from '../api/types'
import { ErrorBox, PageLoader, ProgressBar, RefChip, Warnings } from '../components/ui'

export function FlipCard({ card, flipped, onFlip }: { card: Card; flipped: boolean; onFlip: () => void }) {
  return (
    <div className="flip-scene">
      <button onClick={onFlip} aria-label={flipped ? 'Show question' : 'Show answer'} aria-pressed={flipped}
        className={`flip-card relative block h-72 w-full text-left sm:h-80 ${flipped ? 'flipped' : ''}`}>
        <div className="flip-face card absolute inset-0 flex flex-col justify-between p-6">
          <span className="text-xs font-bold uppercase tracking-wide text-brand-600">Question</span>
          <p className="text-center text-xl font-semibold">{card.front}</p>
          <span className="text-center text-xs text-slate-400">Tap to reveal the answer</span>
        </div>
        <div className="flip-face flip-back card absolute inset-0 flex flex-col justify-between border-brand-300 bg-brand-50 p-6 dark:bg-brand-900/30">
          <span className="text-xs font-bold uppercase tracking-wide text-brand-600">Answer</span>
          <p className="max-h-40 overflow-y-auto text-center text-lg">{card.back}</p>
          <div className="flex flex-wrap justify-center gap-2">{card.refs.map((r, i) => <RefChip key={i} r={r} />)}</div>
        </div>
      </button>
    </div>
  )
}

// One place for the cache key, so the page that reads the deck and the mutations that change it always agree.
const deckKey = (id: number | string | undefined) => ['deck', String(Number(id))] as const

export default function FlashcardStudy() {
  const { courseId, id } = useParams()
  const deck = useQuery({ queryKey: deckKey(id), queryFn: () => api.deck(Number(id)) })
  const [mode, setMode] = useState<'due' | 'all'>('due')

  if (deck.isLoading || !deck.data) return deck.error ? <ErrorBox error={deck.error} /> : <PageLoader />
  // Session state lives in <StudySession>. A new key (different mode, deck or card count) mounts a fresh
  // session, so the queue is initialised from the data instead of being synced from an effect.
  return (
    <StudySession
      key={`${mode}:${deck.data.id}:${deck.data.cards.length}`}
      deck={deck.data} courseId={courseId} mode={mode} onModeChange={setMode} onReset={() => deck.refetch()}
    />
  )
}

function StudySession({ deck: d, courseId, mode, onModeChange, onReset }: {
  deck: Deck; courseId: string | undefined; mode: 'due' | 'all'; onModeChange: (m: 'due' | 'all') => void; onReset: () => void
}) {
  const qc = useQueryClient()
  const today = new Date().toISOString().slice(0, 10)
  const isDue = (c: Card) => !c.due_on || c.due_on <= today
  const dueCount = d.cards.filter(isDue).length
  const [queue, setQueue] = useState<Card[]>(() => (mode === 'all' ? d.cards : d.cards.filter(isDue)))
  const [i, setI] = useState(0)
  const [flipped, setFlipped] = useState(false)
  const [known, setKnown] = useState(0)

  const review = useMutation({
    mutationFn: ({ cid, ok }: { cid: number; ok: boolean }) => api.reviewCard(cid, ok),
    onSuccess: (updated) => {
      // The header counts ("due today", "mastered", the Due tab) are derived from this deck's cache entry, so
      // write the reviewed card into it now (instant), then refetch so the server stays the source of truth.
      // The session is keyed on mode / deck id / card count, none of which change here, so the queue is kept.
      qc.setQueryData<Deck>(deckKey(d.id), (old) => old && { ...old, cards: old.cards.map((c) => (c.id === updated.id ? updated : c)) })
      qc.invalidateQueries({ queryKey: deckKey(d.id) })
      qc.invalidateQueries({ queryKey: ['course-content', Number(courseId)] })
    },
  })
  const reset = useMutation({
    mutationFn: () => api.resetDeck(d.id),
    onSuccess: () => { onReset(); qc.invalidateQueries({ queryKey: ['course-content', Number(courseId)] }) },
  })

  const card = queue[i]
  const done = i >= queue.length
  const mastered = d.cards.filter((c) => c.box >= 3).length

  const answer = (ok: boolean) => {
    review.mutate({ cid: card.id, ok })
    if (ok) setKnown(known + 1)
    else setQueue([...queue, card]) // see missed cards again this session
    setFlipped(false)
    setI(i + 1)
  }
  const shuffle = () => { setQueue([...queue.slice(i)].sort(() => Math.random() - 0.5)); setI(0); setFlipped(false) }

  return (
    <div className="mx-auto max-w-xl space-y-5">
      <Link to={`/courses/${courseId}?tab=cards`} className="inline-flex items-center gap-1 text-sm font-medium text-slate-500 hover:text-brand-600"><ArrowLeft className="h-4 w-4" /> Back to course</Link>
      <div><h1 className="text-xl font-bold">{d.title}</h1><p className="text-sm text-slate-500">{d.cards.length} cards · {dueCount} due today · {mastered} mastered</p></div>
      <Warnings items={d.warnings} />
      <div className="flex gap-2" role="tablist" aria-label="Study mode">
        {(['due', 'all'] as const).map((m) => (
          <button key={m} role="tab" aria-selected={mode === m} onClick={() => onModeChange(m)} className={`rounded-full px-4 py-1.5 text-sm font-semibold ${mode === m ? 'bg-brand-600 text-white' : 'bg-slate-200/70 dark:bg-slate-800'}`}>{m === 'due' ? `Due (${dueCount})` : `All (${d.cards.length})`}</button>
        ))}
        {!done && <button className="btn-ghost ml-auto !py-1.5" onClick={shuffle}><Shuffle className="h-4 w-4" /> Shuffle</button>}
      </div>

      {done ? (
        <div className="card flex flex-col items-center gap-3 p-10 text-center">
          <PartyPopper className="h-12 w-12 text-amber-500" />
          <h2 className="text-xl font-bold">{queue.length === 0 ? 'Nothing due right now' : 'Session complete!'}</h2>
          <p className="text-slate-500">{queue.length === 0 ? 'Come back later, or study the whole deck.' : `You knew ${known} card${known === 1 ? '' : 's'}. Missed cards come back sooner.`}</p>
          <div className="flex gap-2">
            {mode === 'due' && <button className="btn-primary" onClick={() => onModeChange('all')}>Study all cards</button>}
            <button className="btn-outline" onClick={() => reset.mutate()}><RotateCcw className="h-4 w-4" /> Reset progress</button>
          </div>
        </div>
      ) : (<>
        <div className="flex items-center gap-3 text-sm text-slate-500"><span>{i + 1} / {queue.length}</span><ProgressBar value={i / queue.length} className="flex-1" /></div>
        <FlipCard card={card} flipped={flipped} onFlip={() => setFlipped(!flipped)} />
        <div className="grid grid-cols-2 gap-3">
          <button className="btn-outline !py-3 text-rose-600" disabled={!flipped} onClick={() => answer(false)}><X className="h-5 w-5" /> Still learning</button>
          <button className="btn-primary !py-3 !bg-emerald-600 hover:!bg-emerald-700" disabled={!flipped} onClick={() => answer(true)}><Check className="h-5 w-5" /> I knew it</button>
        </div>
        {!flipped && <p className="text-center text-xs text-slate-400">Flip the card to rate yourself</p>}
      </>)}
    </div>
  )
}
