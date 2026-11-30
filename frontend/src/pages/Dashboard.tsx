import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { BookOpen, CalendarClock, Layers, Plus, Sparkles } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import { EmptyState, ErrorBox, Modal, PageLoader, useToast } from '../components/ui'
import { COLORS, daysUntil } from '../lib'

export function CourseForm({ onDone }: { onDone: (id: number) => void }) {
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [color, setColor] = useState('indigo')
  const [exam, setExam] = useState('')
  const qc = useQueryClient()
  const m = useMutation({
    mutationFn: () => api.createCourse({ name: name.trim(), description, color, exam_date: exam || null }),
    onSuccess: (c) => { qc.invalidateQueries({ queryKey: ['courses'] }); onDone(c.id) },
  })
  return (
    <form onSubmit={(e) => { e.preventDefault(); m.mutate() }} className="space-y-4">
      <div><label className="label" htmlFor="cname">Course name</label>
        <input id="cname" className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={120} required autoFocus placeholder="e.g. Biology 101" /></div>
      <div><label className="label" htmlFor="cdesc">Description <span className="font-normal text-slate-400">(optional)</span></label>
        <textarea id="cdesc" className="input" rows={2} value={description} onChange={(e) => setDescription(e.target.value)} maxLength={2000} /></div>
      <div><label className="label" htmlFor="cexam">Exam date <span className="font-normal text-slate-400">(optional — used for revision plans)</span></label>
        <input id="cexam" type="date" className="input" value={exam} onChange={(e) => setExam(e.target.value)} /></div>
      <fieldset><legend className="label">Colour</legend>
        <div className="flex flex-wrap gap-2">
          {Object.keys(COLORS).map((c) => (
            <button key={c} type="button" aria-label={c} aria-pressed={color === c} onClick={() => setColor(c)}
              className={`h-8 w-8 rounded-full ${COLORS[c].bg} ${color === c ? 'ring-2 ring-offset-2 ring-slate-900 dark:ring-white dark:ring-offset-slate-900' : ''}`} />
          ))}
        </div></fieldset>
      {m.error && <ErrorBox error={m.error} />}
      <div className="flex justify-end"><button className="btn-primary" disabled={!name.trim() || m.isPending}>{m.isPending ? 'Creating…' : 'Create course'}</button></div>
    </form>
  )
}

export default function Dashboard() {
  const { data, isLoading, error, refetch } = useQuery({ queryKey: ['courses'], queryFn: api.courses })
  const [open, setOpen] = useState(false)
  const nav = useNavigate()
  const toast = useToast()

  const upcoming = (data ?? []).filter((c) => c.exam_date && daysUntil(c.exam_date) >= 0).sort((a, b) => a.exam_date!.localeCompare(b.exam_date!))[0]

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold tracking-tight">Welcome back 👋</h1>
          <p className="mt-1 text-slate-500">Upload your materials, then turn them into notes, quizzes, flashcards and a revision plan.</p>
        </div>
        <button className="btn-primary" onClick={() => setOpen(true)}><Plus className="h-4 w-4" /> New course</button>
      </div>

      {upcoming && (
        <Link to={`/courses/${upcoming.id}`} className="card flex items-center gap-4 border-brand-200 bg-gradient-to-r from-brand-50 to-violet-50 p-4 dark:from-brand-900/30 dark:to-violet-900/20">
          <CalendarClock className="h-8 w-8 text-brand-600" />
          <div><div className="font-semibold">Next exam: {upcoming.name}</div>
            <div className="text-sm text-slate-600 dark:text-slate-300">{daysUntil(upcoming.exam_date!) === 0 ? 'Today!' : `${daysUntil(upcoming.exam_date!)} day(s) to go`}</div></div>
        </Link>
      )}

      {isLoading ? <PageLoader /> : error ? <ErrorBox error={error} retry={refetch} /> : !data?.length ? (
        <EmptyState icon={<Sparkles className="h-6 w-6" />} title="Create your first course"
          action={<button className="btn-primary" onClick={() => setOpen(true)}><Plus className="h-4 w-4" /> New course</button>}>
          A course holds your slides, PDFs and Word files, and everything StudyBuddy generates from them.
        </EmptyState>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {data.map((c) => {
            const col = COLORS[c.color] ?? COLORS.indigo
            return (
              <Link key={c.id} to={`/courses/${c.id}`} className="card group overflow-hidden transition hover:-translate-y-0.5 hover:shadow-md">
                <div className={`h-2 ${col.bg}`} />
                <div className="p-5">
                  <h2 className="text-lg font-bold group-hover:text-brand-600">{c.name}</h2>
                  <p className="mt-1 line-clamp-2 min-h-[2.5rem] text-sm text-slate-500">{c.description || 'No description'}</p>
                  <div className="mt-4 flex flex-wrap gap-x-4 gap-y-1 text-xs font-medium text-slate-500">
                    <span className="flex items-center gap-1"><BookOpen className="h-3.5 w-3.5" />{c.counts.materials} files</span>
                    <span className="flex items-center gap-1"><Layers className="h-3.5 w-3.5" />{c.counts.notes + c.counts.quizzes + c.counts.decks + c.counts.plans} saved items</span>
                    {c.exam_date && <span className="flex items-center gap-1"><CalendarClock className="h-3.5 w-3.5" />{daysUntil(c.exam_date) >= 0 ? `${daysUntil(c.exam_date)}d to exam` : 'Exam passed'}</span>}
                  </div>
                </div>
              </Link>
            )
          })}
        </div>
      )}

      {open && <Modal title="New course" onClose={() => setOpen(false)}>
        <CourseForm onDone={(id) => { setOpen(false); toast('Course created'); nav(`/courses/${id}`) }} />
      </Modal>}
    </div>
  )
}
