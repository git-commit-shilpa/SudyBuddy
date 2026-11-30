import { useQuery } from '@tanstack/react-query'
import { ArrowLeft, Download, Search } from 'lucide-react'
import { useMemo, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api/client'
import type { NotesSet } from '../api/types'
import { ErrorBox, EmptyState, PageLoader, RefChip, Warnings } from '../components/ui'
import { fmtDate, refLabel } from '../lib'

export function toMarkdown(n: NotesSet): string {
  return `# ${n.title}\n\n` + n.entries.map((e) => `## ${e.heading}\n*Source: ${e.material_name} — ${refLabel(e)}*\n\n${e.body_md}\n`).join('\n')
}

export default function NotesViewer() {
  const { courseId, id } = useParams()
  const q = useQuery({ queryKey: ['notes', id], queryFn: () => api.notes(Number(id)) })
  const [filter, setFilter] = useState('')
  const entries = useMemo(() => {
    const f = filter.trim().toLowerCase()
    return (q.data?.entries ?? []).filter((e) => !f || `${e.heading} ${e.body_md}`.toLowerCase().includes(f))
  }, [q.data, filter])

  if (q.isLoading) return <PageLoader />
  if (q.error || !q.data) return <ErrorBox error={q.error} />
  const n = q.data

  const download = () => {
    const url = URL.createObjectURL(new Blob([toMarkdown(n)], { type: 'text/markdown' }))
    const a = Object.assign(document.createElement('a'), { href: url, download: `${n.title.replace(/[^\w\- ]+/g, '')}.md` })
    a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <Link to={`/courses/${courseId}?tab=notes`} className="inline-flex items-center gap-1 text-sm font-medium text-slate-500 hover:text-brand-600"><ArrowLeft className="h-4 w-4" /> Back to course</Link>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div><h1 className="text-2xl font-bold">{n.title}</h1><p className="text-sm text-slate-500">{n.entries.length} entries · {fmtDate(n.created_at)} · written by {n.model}</p></div>
        <button className="btn-outline" onClick={download}><Download className="h-4 w-4" /> Export Markdown</button>
      </div>
      <Warnings items={n.warnings} title="Not covered" />
      <div className="relative">
        <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
        <input className="input !pl-9" placeholder="Search these notes…" aria-label="Search notes" value={filter} onChange={(e) => setFilter(e.target.value)} />
      </div>
      {entries.length === 0 ? <EmptyState icon={<Search className="h-6 w-6" />} title="Nothing matches">Try a different search.</EmptyState> : (
        <div className="space-y-4">
          {entries.map((e) => (
            <article key={e.id} className="card p-5">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-lg font-bold">{e.heading}</h2>
                <RefChip r={e} />
              </div>
              <div className="prose-notes text-sm leading-relaxed text-slate-700 dark:text-slate-200"><ReactMarkdown skipHtml>{e.body_md}</ReactMarkdown></div>
              <div className="mt-3 text-xs text-slate-400">Source file: {e.material_name}</div>
            </article>
          ))}
        </div>
      )}
    </div>
  )
}
