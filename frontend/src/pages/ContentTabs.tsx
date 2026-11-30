import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CalendarCheck, FileText, Layers, ListChecks, Plus, Sparkles, Trash2, X } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import GenerateDialog, { MaterialPicker, type Kind } from '../components/GenerateDialog'
import { Badge, ConfirmButton, EmptyState, ErrorBox, Modal, Notice, PageLoader, ProgressBar, useToast } from '../components/ui'
import { fmtDate } from '../lib'

function useMaterials(courseId: number) {
  return useQuery({ queryKey: ['course-content', courseId, 'materials'], queryFn: () => api.materials(courseId) })
}

function Row({ to, icon, title, meta, warnings, onDelete, extra }: {
  to: string; icon: ReactNode; title: string; meta: ReactNode; warnings?: string[]; onDelete: () => void; extra?: ReactNode
}) {
  return (
    <li className="card flex items-center gap-4 p-4 transition hover:shadow-md">
      <div className="rounded-xl bg-brand-50 p-2.5 text-brand-600 dark:bg-brand-900/40">{icon}</div>
      <Link to={to} className="min-w-0 flex-1">
        <div className="truncate font-semibold hover:text-brand-600">{title}</div>
        <div className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-500">{meta}</div>
        {!!warnings?.length && <div className="mt-1"><Badge tone="amber">{warnings.length} note{warnings.length > 1 ? 's' : ''} — open to read</Badge></div>}
      </Link>
      {extra}
      <ConfirmButton className="btn-danger !p-2" label={<Trash2 className="h-4 w-4" aria-label={`Delete ${title}`} />} confirmText={`Delete “${title}”? This cannot be undone.`} onConfirm={onDelete} />
    </li>
  )
}

function Toolbar({ title, hint, button }: { title: string; hint: string; button: ReactNode }) {
  return (
    <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
      <div><h2 className="text-lg font-bold">{title}</h2><p className="text-sm text-slate-500">{hint}</p></div>{button}
    </div>
  )
}

function useRemove(courseId: number, fn: (id: number) => Promise<void>, label: string) {
  const qc = useQueryClient()
  const toast = useToast()
  return useMutation({
    mutationFn: fn,
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['course-content', courseId] }); qc.invalidateQueries({ queryKey: ['courses'] }); toast(`${label} deleted`) },
    onError: (e) => toast((e as Error).message, 'err'),
  })
}

function Generate({ kind, courseId, label }: { kind: Kind; courseId: number; label: string }) {
  const [open, setOpen] = useState(false)
  const mats = useMaterials(courseId)
  return (
    <>
      <button className="btn-primary" onClick={() => setOpen(true)} disabled={mats.isLoading}><Sparkles className="h-4 w-4" /> {label}</button>
      {open && <GenerateDialog kind={kind} courseId={courseId} materials={mats.data ?? []} onClose={() => setOpen(false)} />}
    </>
  )
}

function List<T>({ q, empty, render }: { q: { isLoading: boolean; error: unknown; data?: T[]; refetch: () => void }; empty: ReactNode; render: (t: T) => ReactNode }) {
  if (q.isLoading) return <PageLoader />
  if (q.error) return <ErrorBox error={q.error} retry={q.refetch} />
  if (!q.data?.length) return <>{empty}</>
  return <ul className="space-y-3">{q.data.map(render)}</ul>
}

export function NotesTab({ courseId }: { courseId: number }) {
  const q = useQuery({ queryKey: ['course-content', courseId, 'notes'], queryFn: () => api.notesList(courseId) })
  const rm = useRemove(courseId, api.deleteNotes, 'Notes')
  return (
    <div>
      <Toolbar title="Study notes" hint="Slide-by-slide / page-by-page notes with references back to the source." button={<Generate kind="notes" courseId={courseId} label="Generate notes" />} />
      <List q={q} empty={<EmptyState icon={<FileText className="h-6 w-6" />} title="No notes yet">Pick your files and StudyBuddy will write notes for each page or slide.</EmptyState>}
        render={(n) => <Row key={n.id} to={`/courses/${courseId}/notes/${n.id}`} icon={<FileText className="h-5 w-5" />} title={n.title}
          meta={<><span>{n.entry_count} {n.entry_count === 1 ? 'entry' : 'entries'}</span><span>{fmtDate(n.created_at)}</span><span>{n.model}</span></>} warnings={n.warnings} onDelete={() => rm.mutate(n.id)} />} />
    </div>
  )
}

export function QuizzesTab({ courseId }: { courseId: number }) {
  const q = useQuery({ queryKey: ['course-content', courseId, 'quizzes'], queryFn: () => api.quizzes(courseId) })
  const rm = useRemove(courseId, api.deleteQuiz, 'Quiz')
  return (
    <div>
      <Toolbar title="Quizzes" hint="Single-select, multiple-select and true/false questions at the difficulty you choose." button={<Generate kind="quiz" courseId={courseId} label="Generate quiz" />} />
      <List q={q} empty={<EmptyState icon={<ListChecks className="h-6 w-6" />} title="No quizzes yet">Choose how many questions and how hard, and test yourself.</EmptyState>}
        render={(z) => <Row key={z.id} to={`/courses/${courseId}/quizzes/${z.id}`} icon={<ListChecks className="h-5 w-5" />} title={z.title}
          meta={<><Badge tone="brand">{z.difficulty}</Badge><span>{z.question_count} questions</span><span>{z.attempts ? `${z.attempts} attempt(s) · best ${z.best_score}/${z.question_count}` : 'Not attempted'}</span></>} warnings={z.warnings} onDelete={() => rm.mutate(z.id)} />} />
    </div>
  )
}

export function CardsTab({ courseId }: { courseId: number }) {
  const q = useQuery({ queryKey: ['course-content', courseId, 'decks'], queryFn: () => api.decks(courseId) })
  const rm = useRemove(courseId, api.deleteDeck, 'Deck')
  return (
    <div>
      <Toolbar title="Flashcards" hint="Flip, mark what you know, and revisit what's due." button={<Generate kind="flashcards" courseId={courseId} label="Generate flashcards" />} />
      <List q={q} empty={<EmptyState icon={<Layers className="h-6 w-6" />} title="No flashcards yet">Create a deck from your materials and study it with spaced repetition.</EmptyState>}
        render={(d) => <Row key={d.id} to={`/courses/${courseId}/decks/${d.id}`} icon={<Layers className="h-5 w-5" />} title={d.title}
          meta={<><span>{d.card_count} cards</span><span>{d.due_count} due</span><span>{d.mastered} mastered</span></>} warnings={d.warnings} onDelete={() => rm.mutate(d.id)}
          extra={<div className="hidden w-24 sm:block"><ProgressBar value={d.card_count ? d.mastered / d.card_count : 0} /></div>} />} />
    </div>
  )
}

function PlanDialog({ courseId, examDate, onClose }: { courseId: number; examDate: string | null; onClose: () => void }) {
  const mats = useMaterials(courseId)
  const [selected, setSelected] = useState<number[] | null>(null)
  const [exam, setExam] = useState(examDate ?? '')
  const [hours, setHours] = useState(2)
  const [off, setOff] = useState<string[]>([])
  const [offInput, setOffInput] = useState('')
  const qc = useQueryClient()
  const nav = useNavigate()
  const ready = (mats.data ?? []).filter((m) => m.status === 'ready')
  const ids = selected ?? ready.map((m) => m.id)
  const today = new Date().toISOString().slice(0, 10)
  const m = useMutation({
    mutationFn: () => api.createPlan(courseId, { material_ids: ids, hours_per_day: hours, exam_date: exam, days_off: off }),
    onSuccess: (p) => { qc.invalidateQueries({ queryKey: ['course-content', courseId] }); qc.invalidateQueries({ queryKey: ['courses'] }); onClose(); nav(`/courses/${courseId}/schedules/${p.id}`) },
  })
  return (
    <Modal title="Create a revision plan" onClose={onClose} wide>
      <form className="space-y-5" onSubmit={(e) => { e.preventDefault(); m.mutate() }}>
        <MaterialPicker materials={mats.data ?? []} selected={ids} onChange={setSelected} />
        <div className="grid gap-4 sm:grid-cols-2">
          <div><label className="label" htmlFor="exam">Exam date</label><input id="exam" type="date" className="input" min={today} required value={exam} onChange={(e) => setExam(e.target.value)} /></div>
          <div><label className="label" htmlFor="hours">Study hours per day: <b>{hours}</b></label>
            <input id="hours" type="range" min={0.5} max={10} step={0.5} className="w-full accent-indigo-600" value={hours} onChange={(e) => setHours(Number(e.target.value))} /></div>
        </div>
        <div><label className="label" htmlFor="off">Days off <span className="font-normal text-slate-400">(optional)</span></label>
          <div className="flex gap-2"><input id="off" type="date" className="input" min={today} value={offInput} onChange={(e) => setOffInput(e.target.value)} />
            <button type="button" className="btn-outline" disabled={!offInput || off.includes(offInput)} onClick={() => { setOff([...off, offInput]); setOffInput('') }}>Add</button></div>
          {!!off.length && <div className="mt-2 flex flex-wrap gap-2">{off.map((d) => <span key={d} className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2.5 py-1 text-xs font-medium dark:bg-slate-800">{fmtDate(d)}<button type="button" aria-label={`Remove ${d}`} onClick={() => setOff(off.filter((x) => x !== d))}><X className="h-3 w-3" /></button></span>)}</div>}
        </div>
        <Notice>The plan is calculated from how much text each topic contains, the days left and your daily hours — study first, then review, then practice — and every session links back to its pages or slides.</Notice>
        {m.error && <ErrorBox error={m.error} />}
        <div className="flex justify-end gap-2"><button type="button" className="btn-outline" onClick={onClose}>Cancel</button>
          <button className="btn-primary" disabled={!ids.length || !exam || m.isPending}>{m.isPending ? 'Planning…' : 'Create plan'}</button></div>
      </form>
    </Modal>
  )
}

export function ScheduleTab({ courseId, examDate }: { courseId: number; examDate: string | null }) {
  const [open, setOpen] = useState(false)
  const q = useQuery({ queryKey: ['course-content', courseId, 'plans'], queryFn: () => api.plans(courseId) })
  const rm = useRemove(courseId, api.deletePlan, 'Plan')
  return (
    <div>
      <Toolbar title="Revision plans" hint="A day-by-day plan based on your exam date, daily hours and materials." button={<button className="btn-primary" onClick={() => setOpen(true)}><Plus className="h-4 w-4" /> New plan</button>} />
      <List q={q} empty={<EmptyState icon={<CalendarCheck className="h-6 w-6" />} title="No revision plan yet">Tell StudyBuddy your exam date and hours, and get a plan you can tick off.</EmptyState>}
        render={(p) => <Row key={p.id} to={`/courses/${courseId}/schedules/${p.id}`} icon={<CalendarCheck className="h-5 w-5" />} title={p.title}
          meta={<><span>Exam {fmtDate(p.exam_date)}</span><span>{p.hours_per_day} h/day</span><span>{p.done_count}/{p.session_count} done</span></>} warnings={p.warnings} onDelete={() => rm.mutate(p.id)}
          extra={<div className="hidden w-24 sm:block"><ProgressBar value={p.session_count ? p.done_count / p.session_count : 0} /></div>} />} />
      {open && <PlanDialog courseId={courseId} examDate={examDate} onClose={() => setOpen(false)} />}
    </div>
  )
}
