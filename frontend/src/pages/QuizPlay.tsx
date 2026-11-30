import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, ArrowRight, CheckCircle2, RotateCcw, Trophy, XCircle } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api/client'
import type { Question, QuizResult } from '../api/types'
import { Badge, ErrorBox, PageLoader, ProgressBar, RefChip, Warnings } from '../components/ui'

const TYPE_HINT = { single: 'Choose one answer', multiple: 'Select all that apply', true_false: 'True or false' } as const

export function QuestionView({ q, chosen, onChange, result }: {
  q: Question; chosen: number[]; onChange?: (v: number[]) => void
  result?: { correct: number[]; explanation: string; ok: boolean }
}) {
  const multi = q.type === 'multiple'
  const toggle = (i: number) => {
    if (!onChange) return
    onChange(multi ? (chosen.includes(i) ? chosen.filter((x) => x !== i) : [...chosen, i]) : [i])
  }
  return (
    <div>
      <div className="mb-1 flex items-center gap-2"><Badge tone="brand">{TYPE_HINT[q.type]}</Badge></div>
      <h2 className="text-lg font-semibold leading-snug" id={`q-${q.id}`}>{q.prompt}</h2>
      <div className="mt-4 space-y-2" role={multi ? 'group' : 'radiogroup'} aria-labelledby={`q-${q.id}`}>
        {q.options.map((o, i) => {
          const on = chosen.includes(i)
          const right = result?.correct.includes(i)
          const tone = result
            ? right ? 'border-emerald-500 bg-emerald-50 dark:bg-emerald-950' : on ? 'border-rose-500 bg-rose-50 dark:bg-rose-950' : 'border-slate-200 dark:border-slate-700'
            : on ? 'border-brand-500 bg-brand-50 dark:bg-brand-900/40' : 'border-slate-200 hover:border-brand-300 dark:border-slate-700'
          return (
            <button key={i} type="button" disabled={!!result} role={multi ? 'checkbox' : 'radio'} aria-checked={on} onClick={() => toggle(i)}
              className={`flex w-full items-center gap-3 rounded-xl border-2 px-4 py-3 text-left text-sm font-medium transition ${tone}`}>
              <span className={`grid h-6 w-6 shrink-0 place-items-center border-2 text-xs font-bold ${multi ? 'rounded-md' : 'rounded-full'} ${on ? 'border-brand-600 bg-brand-600 text-white' : 'border-slate-300'}`}>
                {q.type === 'true_false' ? o[0] : String.fromCharCode(65 + i)}
              </span>
              <span className="flex-1">{o}</span>
              {result && right && <CheckCircle2 className="h-5 w-5 text-emerald-600" aria-label="Correct answer" />}
              {result && on && !right && <XCircle className="h-5 w-5 text-rose-600" aria-label="Your wrong answer" />}
            </button>
          )
        })}
      </div>
      {result && (
        <div className={`mt-4 rounded-xl p-4 text-sm ${result.ok ? 'bg-emerald-50 text-emerald-900 dark:bg-emerald-950 dark:text-emerald-100' : 'bg-amber-50 text-amber-900 dark:bg-amber-950 dark:text-amber-100'}`}>
          <div className="font-semibold">{result.ok ? 'Correct!' : 'Not quite.'}</div>
          {result.explanation && <p className="mt-1">{result.explanation}</p>}
          <div className="mt-2 flex flex-wrap gap-2">{q.refs.map((r, i) => <RefChip key={i} r={r} />)}</div>
        </div>
      )}
    </div>
  )
}

function Results({ r, onRetry, backTo }: { r: QuizResult; onRetry: () => void; backTo: string }) {
  const pct = Math.round((r.score / Math.max(r.total, 1)) * 100)
  return (
    <div className="space-y-6">
      <div className="card flex flex-col items-center gap-2 p-8 text-center">
        <Trophy className={`h-12 w-12 ${pct >= 70 ? 'text-amber-500' : 'text-slate-400'}`} />
        <div className="text-4xl font-extrabold">{r.score} / {r.total}</div>
        <div className="text-slate-500">{pct >= 90 ? 'Outstanding!' : pct >= 70 ? 'Nice work!' : pct >= 50 ? 'Getting there — review the explanations below.' : 'Keep going — check the references and try again.'}</div>
        <div className="mt-3 flex gap-2"><button className="btn-primary" onClick={onRetry}><RotateCcw className="h-4 w-4" /> Try again</button><Link className="btn-outline" to={backTo}>Back to course</Link></div>
      </div>
      {r.questions.map((q, i) => {
        const res = r.results.find((x) => x.question_id === q.id)!
        return <div key={q.id} className="card p-5"><div className="mb-2 text-xs font-bold uppercase text-slate-400">Question {i + 1}</div>
          <QuestionView q={q} chosen={res.chosen} result={{ correct: q.correct, explanation: q.explanation, ok: res.correct }} /></div>
      })}
    </div>
  )
}

export default function QuizPlay() {
  const { courseId, id } = useParams()
  const quiz = useQuery({ queryKey: ['quiz', id], queryFn: () => api.quiz(Number(id)) })
  const [idx, setIdx] = useState(0)
  const [answers, setAnswers] = useState<Record<number, number[]>>({})
  const [result, setResult] = useState<QuizResult | null>(null)
  const qc = useQueryClient()
  const submit = useMutation({
    mutationFn: () => api.submitQuiz(Number(id), answers),
    onSuccess: (r) => { setResult(r); qc.invalidateQueries({ queryKey: ['course-content', Number(courseId)] }) },
  })
  const back = `/courses/${courseId}?tab=quizzes`

  if (quiz.isLoading) return <PageLoader />
  if (quiz.error || !quiz.data) return <ErrorBox error={quiz.error} />
  const z = quiz.data
  const reset = () => { setResult(null); setAnswers({}); setIdx(0) }
  if (result) return <div className="mx-auto max-w-2xl"><Results r={result} onRetry={reset} backTo={back} /></div>

  const q = z.questions[idx]
  const answered = Object.values(answers).filter((a) => a.length).length
  const last = idx === z.questions.length - 1

  return (
    <div className="mx-auto max-w-2xl space-y-5">
      <Link to={back} className="inline-flex items-center gap-1 text-sm font-medium text-slate-500 hover:text-brand-600"><ArrowLeft className="h-4 w-4" /> Back to course</Link>
      <div><h1 className="text-xl font-bold">{z.title}</h1><p className="text-sm capitalize text-slate-500">{z.difficulty} · {z.questions.length} questions</p></div>
      <Warnings items={z.warnings} />
      <div className="flex items-center gap-3 text-sm font-medium text-slate-500"><span>Question {idx + 1} of {z.questions.length}</span><ProgressBar value={(idx + 1) / z.questions.length} className="flex-1" /></div>
      <div className="card p-5 sm:p-6"><QuestionView q={q} chosen={answers[q.id] ?? []} onChange={(v) => setAnswers({ ...answers, [q.id]: v })} /></div>
      {submit.error && <ErrorBox error={submit.error} />}
      <div className="flex items-center justify-between">
        <button className="btn-outline" disabled={idx === 0} onClick={() => setIdx(idx - 1)}><ArrowLeft className="h-4 w-4" /> Previous</button>
        {last
          ? <button className="btn-primary" disabled={submit.isPending} onClick={() => submit.mutate()}>{submit.isPending ? 'Marking…' : `Finish (${answered}/${z.questions.length} answered)`}</button>
          : <button className="btn-primary" onClick={() => setIdx(idx + 1)}>Next <ArrowRight className="h-4 w-4" /></button>}
      </div>
    </div>
  )
}
