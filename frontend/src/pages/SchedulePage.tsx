import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, BookOpenCheck, Brain, Clock, RefreshCw } from 'lucide-react'
import { useMemo } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api/client'
import type { PlanSession } from '../api/types'
import { ErrorBox, PageLoader, ProgressBar, RefChip, Warnings } from '../components/ui'
import { fmtDate, fmtMinutes } from '../lib'

const ACT = {
  study: { label: 'Study', icon: BookOpenCheck, cls: 'bg-indigo-100 text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300' },
  review: { label: 'Review', icon: RefreshCw, cls: 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300' },
  practice: { label: 'Practice', icon: Brain, cls: 'bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300' },
} as const

export default function SchedulePage() {
  const { courseId, id } = useParams()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['plan', id], queryFn: () => api.plan(Number(id)) })
  const toggle = useMutation({
    mutationFn: ({ sid, done }: { sid: number; done: boolean }) => api.setSessionDone(sid, done),
    onMutate: async ({ sid, done }) => {
      await qc.cancelQueries({ queryKey: ['plan', id] })
      const prev = qc.getQueryData<typeof q.data>(['plan', id])
      qc.setQueryData(['plan', id], (p: typeof q.data) => p && { ...p, sessions: p.sessions.map((s) => (s.id === sid ? { ...s, done } : s)) })
      return { prev }
    },
    onError: (_e, _v, ctx) => qc.setQueryData(['plan', id], ctx?.prev),
    onSettled: () => qc.invalidateQueries({ queryKey: ['course-content', Number(courseId)] }),
  })
  const days = useMemo(() => {
    const m = new Map<string, PlanSession[]>()
    q.data?.sessions.forEach((s) => m.set(s.day, [...(m.get(s.day) ?? []), s]))
    return [...m.entries()]
  }, [q.data])

  if (q.isLoading) return <PageLoader />
  if (q.error || !q.data) return <ErrorBox error={q.error} />
  const p = q.data
  const done = p.sessions.filter((s) => s.done).length
  const total = p.sessions.reduce((a, s) => a + s.minutes, 0)
  const today = new Date().toISOString().slice(0, 10)

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <Link to={`/courses/${courseId}?tab=schedule`} className="inline-flex items-center gap-1 text-sm font-medium text-slate-500 hover:text-brand-600"><ArrowLeft className="h-4 w-4" /> Back to course</Link>
      <div><h1 className="text-2xl font-bold">{p.title}</h1>
        <p className="text-sm text-slate-500">Exam {fmtDate(p.exam_date)} · {p.hours_per_day} h/day · {fmtMinutes(total)} planned</p></div>
      <Warnings items={p.warnings} title="Check your plan" />
      <div className="card p-4"><div className="mb-2 flex justify-between text-sm font-medium"><span>Progress</span><span>{done} / {p.sessions.length} sessions</span></div><ProgressBar value={p.sessions.length ? done / p.sessions.length : 0} /></div>
      <div className="flex flex-wrap gap-2 text-xs">{Object.entries(ACT).map(([k, v]) => <span key={k} className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 font-semibold ${v.cls}`}><v.icon className="h-3 w-3" />{v.label}</span>)}</div>

      <ol className="space-y-4">
        {days.map(([day, sessions]) => (
          <li key={day} className={`card p-4 ${day === today ? 'ring-2 ring-brand-400' : ''}`}>
            <div className="mb-3 flex items-center justify-between">
              <h2 className="font-bold">{fmtDate(day, { weekday: 'long', day: 'numeric', month: 'short' })} {day === today && <span className="ml-2 rounded-full bg-brand-600 px-2 py-0.5 text-xs text-white">Today</span>}</h2>
              <span className="flex items-center gap-1 text-xs text-slate-500"><Clock className="h-3.5 w-3.5" />{fmtMinutes(sessions.reduce((a, s) => a + s.minutes, 0))}</span>
            </div>
            <ul className="space-y-2">
              {sessions.map((s) => {
                const a = ACT[s.activity]
                return (
                  <li key={s.id}>
                    <label className={`flex cursor-pointer items-start gap-3 rounded-xl border border-slate-200 p-3 dark:border-slate-700 ${s.done ? 'opacity-60' : ''}`}>
                      <input type="checkbox" className="mt-1 h-5 w-5 accent-indigo-600" checked={s.done} onChange={(e) => toggle.mutate({ sid: s.id, done: e.target.checked })} aria-label={`Mark "${s.topic}" ${s.done ? 'not done' : 'done'}`} />
                      <div className="min-w-0 flex-1">
                        <div className={`text-sm font-semibold ${s.done ? 'line-through' : ''}`}>{s.topic}</div>
                        <div className="mt-1.5 flex flex-wrap items-center gap-2">
                          <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold ${a.cls}`}><a.icon className="h-3 w-3" />{a.label}</span>
                          <span className="text-xs text-slate-500">{fmtMinutes(s.minutes)}</span>
                          {s.refs.map((r, i) => <RefChip key={i} r={r} />)}
                        </div>
                      </div>
                    </label>
                  </li>
                )
              })}
            </ul>
          </li>
        ))}
      </ol>
    </div>
  )
}
