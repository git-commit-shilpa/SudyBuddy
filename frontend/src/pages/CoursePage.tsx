import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, BookOpen, CalendarCheck, CalendarClock, FileText, Files, Layers, ListChecks, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api } from '../api/client'
import { ErrorBox, ConfirmButton, PageLoader, useToast } from '../components/ui'
import { COLORS, daysUntil, fmtDate } from '../lib'
import { CardsTab, NotesTab, QuizzesTab, ScheduleTab } from './ContentTabs'
import MaterialsTab from './MaterialsTab'

const TABS = [
  { id: 'materials', label: 'Materials', icon: Files },
  { id: 'notes', label: 'Notes', icon: FileText },
  { id: 'quizzes', label: 'Quizzes', icon: ListChecks },
  { id: 'cards', label: 'Flashcards', icon: Layers },
  { id: 'schedule', label: 'Revision plan', icon: CalendarCheck },
] as const

export default function CoursePage() {
  const id = Number(useParams().courseId)
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') ?? 'materials'
  const nav = useNavigate()
  const qc = useQueryClient()
  const toast = useToast()
  const [editingExam, setEditingExam] = useState(false)
  const course = useQuery({ queryKey: ['course', id], queryFn: () => api.course(id) })
  const del = useMutation({
    mutationFn: () => api.deleteCourse(id),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['courses'] }); toast('Course deleted'); nav('/') },
    onError: (e) => toast((e as Error).message, 'err'),
  })
  const setExam = useMutation({
    mutationFn: (v: string) => api.updateCourse(id, v ? { exam_date: v } : { clear_exam_date: true }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['course', id] }); qc.invalidateQueries({ queryKey: ['courses'] }); setEditingExam(false) },
  })

  if (course.isLoading) return <PageLoader />
  if (course.error || !course.data) return <ErrorBox error={course.error ?? new Error('Course not found')} />
  const c = course.data
  const col = COLORS[c.color] ?? COLORS.indigo
  const left = c.exam_date ? daysUntil(c.exam_date) : null

  return (
    <div className="space-y-6">
      <Link to="/" className="inline-flex items-center gap-1 text-sm font-medium text-slate-500 hover:text-brand-600"><ArrowLeft className="h-4 w-4" /> All courses</Link>
      <div className="card overflow-hidden">
        <div className={`h-2 ${col.bg}`} />
        <div className="flex flex-wrap items-start justify-between gap-4 p-5">
          <div className="min-w-0">
            <h1 className="flex items-center gap-2 text-2xl font-bold"><BookOpen className={`h-6 w-6 ${col.text}`} /> {c.name}</h1>
            {c.description && <p className="mt-1 max-w-2xl text-sm text-slate-500">{c.description}</p>}
            <div className="mt-3 flex flex-wrap items-center gap-3 text-sm">
              {editingExam ? (
                <form className="flex items-center gap-2" onSubmit={(e) => { e.preventDefault(); setExam.mutate((new FormData(e.currentTarget).get('exam') as string) ?? '') }}>
                  <input name="exam" type="date" aria-label="Exam date" className="input !w-auto" defaultValue={c.exam_date ?? ''} />
                  <button className="btn-primary !py-1.5">Save</button>
                  <button type="button" className="btn-ghost !py-1.5" onClick={() => setEditingExam(false)}>Cancel</button>
                </form>
              ) : (
                <button className="inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-3 py-1 font-medium hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700" onClick={() => setEditingExam(true)}>
                  <CalendarClock className="h-4 w-4" />
                  {c.exam_date ? `Exam ${fmtDate(c.exam_date)} · ${left! >= 0 ? `${left} day(s) left` : 'passed'}` : 'Set exam date'}
                </button>
              )}
            </div>
          </div>
          <ConfirmButton label={<><Trash2 className="h-4 w-4" /> Delete</>} confirmText={`Delete “${c.name}” and everything saved in it (files, notes, quizzes, flashcards, plans)? This cannot be undone.`} onConfirm={() => del.mutate()} />
        </div>
      </div>

      <div role="tablist" aria-label="Course sections" className="-mx-4 flex gap-1 overflow-x-auto px-4 sm:mx-0 sm:px-0">
        {TABS.map(({ id: t, label, icon: Icon }) => (
          <button key={t} role="tab" aria-selected={tab === t} onClick={() => setParams({ tab: t }, { replace: true })}
            className={`flex shrink-0 items-center gap-2 rounded-xl px-4 py-2 text-sm font-semibold ${tab === t ? 'bg-brand-600 text-white shadow-sm' : 'text-slate-600 hover:bg-slate-200/60 dark:text-slate-300 dark:hover:bg-slate-800'}`}>
            <Icon className="h-4 w-4" /> {label}
          </button>
        ))}
      </div>

      <section role="tabpanel">
        {tab === 'materials' && <MaterialsTab courseId={id} />}
        {tab === 'notes' && <NotesTab courseId={id} />}
        {tab === 'quizzes' && <QuizzesTab courseId={id} />}
        {tab === 'cards' && <CardsTab courseId={id} />}
        {tab === 'schedule' && <ScheduleTab courseId={id} examDate={c.exam_date} />}
      </section>
    </div>
  )
}
