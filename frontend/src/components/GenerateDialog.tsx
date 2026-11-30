import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import type { Job, Material } from '../api/types'
import { ErrorBox, Modal, Notice, ProgressBar, Spinner, Warnings } from './ui'

export type Kind = 'notes' | 'quiz' | 'flashcards'
const TITLES: Record<Kind, string> = { notes: 'Generate study notes', quiz: 'Generate a quiz', flashcards: 'Generate flashcards' }
const ROUTE: Record<Kind, string> = { notes: 'notes', quiz: 'quizzes', flashcards: 'decks' }
const TYPE_LABELS = { single: 'Single answer', multiple: 'Multiple answers', true_false: 'True / False' } as const

export function MaterialPicker({ materials, selected, onChange }: { materials: Material[]; selected: number[]; onChange: (ids: number[]) => void }) {
  const usable = materials.filter((m) => m.status === 'ready')
  if (!usable.length) return <Notice tone="warn">Upload at least one readable file first.</Notice>
  return (
    <fieldset>
      <legend className="label">Materials to use</legend>
      <div className="space-y-1.5">
        {usable.map((m) => (
          <label key={m.id} className="flex cursor-pointer items-center gap-3 rounded-xl border border-slate-200 px-3 py-2 text-sm hover:bg-slate-50 dark:border-slate-700 dark:hover:bg-slate-800">
            <input type="checkbox" className="h-4 w-4 accent-indigo-600" checked={selected.includes(m.id)}
              onChange={(e) => onChange(e.target.checked ? [...selected, m.id] : selected.filter((i) => i !== m.id))} />
            <span className="min-w-0 flex-1 truncate font-medium">{m.filename}</span>
            <span className="text-xs text-slate-500">{m.usable_units} {m.unit_kind}s</span>
          </label>
        ))}
      </div>
    </fieldset>
  )
}

export default function GenerateDialog({ kind, courseId, materials, onClose }: { kind: Kind; courseId: number; materials: Material[]; onClose: () => void }) {
  const ready = materials.filter((m) => m.status === 'ready')
  const [selected, setSelected] = useState<number[]>(ready.map((m) => m.id))
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [count, setCount] = useState(kind === 'flashcards' ? 15 : 10)
  const [difficulty, setDifficulty] = useState<'easy' | 'medium' | 'hard'>('medium')
  const [types, setTypes] = useState<string[]>(['single', 'multiple', 'true_false'])
  const [job, setJob] = useState<Job | null>(null)
  const [error, setError] = useState<unknown>(null)
  const nav = useNavigate()
  const qc = useQueryClient()
  const stop = useRef(false)
  const ai = useQuery({ queryKey: ['ai-status'], queryFn: api.aiStatus, retry: false })
  const aiOk = !!ai.data?.available && ai.data.model_installed
  const single = selected.length === 1

  useEffect(() => () => { stop.current = true }, [])

  async function start() {
    setError(null)
    const base = { material_ids: selected, unit_from: single && from ? Number(from) : null, unit_to: single && to ? Number(to) : null }
    try {
      let j = kind === 'notes' ? await api.generateNotes(courseId, base)
        : kind === 'quiz' ? await api.generateQuiz(courseId, { ...base, count, difficulty, types })
          : await api.generateCards(courseId, { ...base, count })
      setJob(j)
      while (!stop.current && (j.status === 'queued' || j.status === 'running')) {
        await new Promise((r) => setTimeout(r, 1200))
        j = await api.job(j.id)
        setJob(j)
      }
      if (j.status === 'done' && j.result_id) {
        qc.invalidateQueries({ queryKey: ['course-content', courseId] })
        qc.invalidateQueries({ queryKey: ['courses'] })
        if (!j.warnings.length) { onClose(); nav(`/courses/${courseId}/${ROUTE[kind]}/${j.result_id}`) }
      }
    } catch (e) { setError(e); setJob(null) }
  }

  const running = job && (job.status === 'queued' || job.status === 'running')
  const toggleType = (t: string) => setTypes((s) => (s.includes(t) ? s.filter((x) => x !== t) : [...s, t]))
  const invalid = !selected.length || (kind === 'quiz' && !types.length)

  return (
    <Modal title={TITLES[kind]} onClose={running ? () => {} : onClose} wide>
      {job?.status === 'done' && job.result_id ? (
        <div className="space-y-4">
          <Notice title="Done — saved to your course.">Everything below was generated only from your material.</Notice>
          <Warnings items={job.warnings} title="Please note" />
          <div className="flex justify-end gap-2">
            <button className="btn-outline" onClick={onClose}>Close</button>
            <button className="btn-primary" onClick={() => { onClose(); nav(`/courses/${courseId}/${ROUTE[kind]}/${job.result_id}`) }}>Open</button>
          </div>
        </div>
      ) : running || job ? (
        <div className="space-y-4" aria-live="polite">
          {running ? (<>
            <div className="flex items-center gap-3"><Spinner /><div className="text-sm font-medium">{job.message || 'Working…'}</div></div>
            <ProgressBar value={job.progress} />
            <p className="text-xs text-slate-500">A local model on your own computer is writing this — it can take a few minutes. Model: {job.model}</p>
            <div className="flex justify-end"><button className="btn-outline" onClick={() => api.cancelJob(job.id)}>Cancel</button></div>
          </>) : (<>
            <ErrorBox error={new Error(job.status === 'cancelled' ? 'Generation was cancelled.' : job.error ?? 'Generation failed.')} />
            <div className="flex justify-end gap-2"><button className="btn-outline" onClick={onClose}>Close</button><button className="btn-primary" onClick={() => setJob(null)}>Try again</button></div>
          </>)}
        </div>
      ) : (
        <form className="space-y-5" onSubmit={(e) => { e.preventDefault(); start() }}>
          {!aiOk && !ai.isLoading && <Notice tone="warn" title="AI is not ready">{ai.data?.message ?? 'Cannot reach Ollama. Start it and try again.'}</Notice>}
          <MaterialPicker materials={materials} selected={selected} onChange={setSelected} />
          {single && (
            <div className="grid grid-cols-2 gap-3">
              <div><label className="label" htmlFor="from">From {ready.find((m) => m.id === selected[0])?.unit_kind} <span className="font-normal text-slate-400">(optional)</span></label>
                <input id="from" type="number" min={1} className="input" value={from} onChange={(e) => setFrom(e.target.value)} /></div>
              <div><label className="label" htmlFor="to">To <span className="font-normal text-slate-400">(optional)</span></label>
                <input id="to" type="number" min={1} className="input" value={to} onChange={(e) => setTo(e.target.value)} /></div>
            </div>
          )}
          {kind !== 'notes' && (
            <div><label className="label" htmlFor="count">{kind === 'quiz' ? 'Number of questions' : 'Number of cards'}: <b>{count}</b></label>
              <input id="count" type="range" className="w-full accent-indigo-600" min={kind === 'quiz' ? 3 : 5} max={kind === 'quiz' ? 50 : 100} value={count} onChange={(e) => setCount(Number(e.target.value))} /></div>
          )}
          {kind === 'quiz' && (<>
            <fieldset><legend className="label">Difficulty</legend>
              <div className="grid grid-cols-3 gap-2" role="radiogroup">
                {(['easy', 'medium', 'hard'] as const).map((d) => (
                  <button type="button" key={d} role="radio" aria-checked={difficulty === d} onClick={() => setDifficulty(d)}
                    className={`rounded-xl border px-3 py-2 text-sm font-semibold capitalize ${difficulty === d ? 'border-brand-500 bg-brand-50 text-brand-700 dark:bg-brand-900/40 dark:text-brand-200' : 'border-slate-300 dark:border-slate-700'}`}>{d}</button>
                ))}</div></fieldset>
            <fieldset><legend className="label">Question types</legend>
              <div className="flex flex-wrap gap-2">
                {Object.entries(TYPE_LABELS).map(([t, label]) => (
                  <label key={t} className={`flex cursor-pointer items-center gap-2 rounded-xl border px-3 py-2 text-sm ${types.includes(t) ? 'border-brand-500 bg-brand-50 dark:bg-brand-900/40' : 'border-slate-300 dark:border-slate-700'}`}>
                    <input type="checkbox" className="accent-indigo-600" checked={types.includes(t)} onChange={() => toggleType(t)} /> {label}</label>
                ))}</div></fieldset>
          </>)}
          <Notice>Content is generated only from the files you select. If they don't contain enough information, you'll get fewer items rather than made-up ones.</Notice>
          {error != null && <ErrorBox error={error} />}
          <div className="flex justify-end gap-2">
            <button type="button" className="btn-outline" onClick={onClose}>Cancel</button>
            <button className="btn-primary" disabled={invalid || !aiOk}>Generate</button>
          </div>
        </form>
      )}
    </Modal>
  )
}
