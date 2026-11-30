import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, ChevronDown, FileText, Film, Image as ImageIcon, Mic, Presentation, RefreshCw, ScrollText, Trash2, UploadCloud, XCircle } from 'lucide-react'
import { useRef, useState } from 'react'
import { api } from '../api/client'
import type { Material } from '../api/types'
import { Badge, ConfirmButton, EmptyState, ErrorBox, Modal, Notice, PageLoader, ProgressBar, Spinner, Warnings, useToast } from '../components/ui'
import { fmtBytes } from '../lib'

const ICON = { pdf: FileText, pptx: Presentation, docx: ScrollText }
const ACCEPT = '.pdf,.pptx,.docx'

function UnitPreview({ material, onClose }: { material: Material; onClose: () => void }) {
  const q = useQuery({ queryKey: ['units', material.id], queryFn: () => api.units(material.id) })
  return (
    <Modal title={`${material.filename} — extracted text`} onClose={onClose} wide>
      <p className="mb-3 text-sm text-slate-500">This is exactly what StudyBuddy can read. Generated content only uses this text.</p>
      {q.isLoading ? <PageLoader /> : q.error ? <ErrorBox error={q.error} /> : (
        <ol className="space-y-3">
          {q.data!.units.map((u) => (
            <li key={u.unit_no} className="rounded-xl border border-slate-200 p-3 dark:border-slate-700">
              <div className="mb-1 flex items-center gap-2 text-xs font-bold uppercase tracking-wide text-brand-600">
                {material.unit_kind} {u.unit_no} {!u.usable && <Badge tone="amber">no readable text</Badge>}
              </div>
              {u.title && <div className="font-semibold">{u.title}</div>}
              <p className="mt-1 max-h-40 overflow-y-auto whitespace-pre-wrap text-sm text-slate-600 dark:text-slate-300">{u.text || (u.media_text.length ? '' : '—')}</p>
              {u.media_text.map((m, i) => (
                <div key={i} className="mt-2 rounded-lg bg-brand-50 p-2 dark:bg-brand-900/30">
                  <div className="mb-0.5 flex items-center gap-1 text-xs font-bold text-brand-700 dark:text-brand-200">
                    {m.kind === 'speech' ? <Mic className="h-3 w-3" /> : m.kind === 'video_frame' ? <Film className="h-3 w-3" /> : <ImageIcon className="h-3 w-3" />} {m.label}
                  </div>
                  <p className="max-h-32 overflow-y-auto whitespace-pre-wrap text-sm text-slate-700 dark:text-slate-200">{m.text}</p>
                </div>
              ))}
            </li>
          ))}
        </ol>
      )}
    </Modal>
  )
}

function MaterialRow({ m, onDelete, onReread }: { m: Material; onDelete: () => void; onReread: () => void }) {
  const [open, setOpen] = useState(false)
  const [preview, setPreview] = useState(false)
  const Icon = ICON[m.file_type]
  return (
    <li className="card p-4">
      <div className="flex items-start gap-3">
        <div className="rounded-xl bg-brand-50 p-2.5 text-brand-600 dark:bg-brand-900/40"><Icon className="h-5 w-5" /></div>
        <div className="min-w-0 flex-1">
          <div className="truncate font-semibold" title={m.filename}>{m.filename}</div>
          <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-slate-500">
            <span>{fmtBytes(m.size_bytes)}</span>
            <span>·</span>
            <span>{m.unit_count} {m.unit_kind}{m.unit_count === 1 ? '' : 's'}{m.status === 'ready' && m.usable_units < m.unit_count ? ` (${m.usable_units} readable)` : ''}</span>
            {m.status === 'ready' ? <Badge tone="green"><CheckCircle2 className="mr-1 h-3 w-3" />Ready</Badge> : m.status === 'failed' ? <Badge tone="rose"><XCircle className="mr-1 h-3 w-3" />Unusable</Badge> : <Badge tone="brand"><Spinner className="mr-1 h-3 w-3" />Reading images &amp; video</Badge>}
          </div>
        </div>
        <div className="flex shrink-0 items-center">
          {m.status !== 'processing' && (m.media_total > 0 || m.status === 'failed') && (
            <button className="btn-ghost !px-2.5 !py-1.5 text-xs" onClick={onReread} title="Read the images and videos again (for example after changing the vision model)"><RefreshCw className="mr-1 h-3.5 w-3.5" />Read again</button>
          )}
          {m.status !== 'processing' && <button className="btn-ghost !px-2.5 !py-1.5 text-xs" onClick={() => setPreview(true)}>View text</button>}
          <ConfirmButton className="btn-danger !p-2" label={<Trash2 className="h-4 w-4" aria-label={`Delete ${m.filename}`} />} confirmText={`Remove “${m.filename}”? Notes, quizzes and cards already generated from it are kept.`} onConfirm={onDelete} />
        </div>
      </div>
      {m.status === 'processing' && (
        <div className="mt-3 space-y-1" aria-live="polite">
          <ProgressBar value={m.media_total ? m.media_done / m.media_total : 0} />
          <p className="text-xs text-slate-500">Reading {m.media_done} of {m.media_total} images / videos with a local model — videos can take a few minutes. You can keep using other files meanwhile.</p>
        </div>
      )}
      {m.error && <div className="mt-3"><ErrorBox error={new Error(m.error)} /></div>}
      {m.warnings.length > 0 && (
        <div className="mt-3">
          <button className="flex items-center gap-1 text-xs font-semibold text-amber-700 dark:text-amber-300" onClick={() => setOpen(!open)} aria-expanded={open}>
            <ChevronDown className={`h-3.5 w-3.5 transition ${open ? 'rotate-180' : ''}`} /> {m.warnings.length} processing note{m.warnings.length > 1 ? 's' : ''}
          </button>
          {open && <div className="mt-2"><Warnings items={m.warnings} title="What StudyBuddy could and couldn't read" /></div>}
        </div>
      )}
      {preview && <UnitPreview material={m} onClose={() => setPreview(false)} />}
    </li>
  )
}

export default function MaterialsTab({ courseId }: { courseId: number }) {
  const qc = useQueryClient()
  const toast = useToast()
  const input = useRef<HTMLInputElement>(null)
  const [drag, setDrag] = useState(false)
  const [busy, setBusy] = useState<string[]>([])
  const list = useQuery({
    queryKey: ['course-content', courseId, 'materials'],
    queryFn: () => api.materials(courseId),
    refetchInterval: (q) => (q.state.data?.some((m) => m.status === 'processing') ? 2000 : false),
  })
  const refresh = () => { qc.invalidateQueries({ queryKey: ['course-content', courseId] }); qc.invalidateQueries({ queryKey: ['courses'] }); qc.invalidateQueries({ queryKey: ['course', courseId] }) }
  const again = useMutation({ mutationFn: api.reprocess, onSuccess: () => { refresh(); toast('Reading images and videos again…') }, onError: (e) => toast((e as Error).message, 'err') })
  const del = useMutation({ mutationFn: api.deleteMaterial, onSuccess: () => { refresh(); toast('File removed') }, onError: (e) => toast((e as Error).message, 'err') })

  async function upload(files: FileList | File[]) {
    for (const f of Array.from(files)) {
      setBusy((b) => [...b, f.name])
      try {
        const m = await api.upload(courseId, f)
        toast(m.status === 'failed' ? `${f.name} was added but can't be used` : m.status === 'processing' ? `Added ${f.name} — reading its images and videos…` : `Added ${f.name}`, m.status === 'failed' ? 'err' : 'ok')
      } catch (e) { toast(`${f.name}: ${(e as Error).message}`, 'err') }
      setBusy((b) => b.filter((n) => n !== f.name))
      refresh()
    }
  }

  return (
    <div className="space-y-5">
      <div role="button" tabIndex={0} aria-label="Upload files"
        onClick={() => input.current?.click()} onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && input.current?.click()}
        onDragOver={(e) => { e.preventDefault(); setDrag(true) }} onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); upload(e.dataTransfer.files) }}
        className={`flex cursor-pointer flex-col items-center rounded-2xl border-2 border-dashed px-6 py-10 text-center transition ${drag ? 'border-brand-500 bg-brand-50 dark:bg-brand-900/20' : 'border-slate-300 hover:border-brand-400 dark:border-slate-700'}`}>
        <UploadCloud className="mb-2 h-10 w-10 text-brand-500" />
        <div className="font-semibold">Drop files here or click to browse</div>
        <div className="mt-1 text-sm text-slate-500">PDF, PowerPoint (.pptx) or Word (.docx) · up to 50 MB each</div>
        <input ref={input} type="file" accept={ACCEPT} multiple hidden onChange={(e) => { if (e.target.files) upload(e.target.files); e.target.value = '' }} />
      </div>
      <Notice title="What StudyBuddy can read">
        Text, <b>images</b> (read with a local vision model — scanned pages, photos of slides, charts, diagrams) and <b>videos or audio embedded in PowerPoint slides</b> (speech is transcribed, on-screen text is read).
        Everything is tied to its page or slide. Handwriting, tiny text and complex diagrams may be read imperfectly; videos inside PDF or Word files, and linked (not embedded) videos, aren't supported.
        PDFs are referenced by <b>page</b>, PowerPoint by <b>slide</b>, Word by numbered <b>sections</b>.
      </Notice>
      {busy.map((n) => <div key={n} className="card flex items-center gap-3 p-4 text-sm"><Spinner /> Reading {n}…</div>)}
      {list.isLoading ? <PageLoader /> : list.error ? <ErrorBox error={list.error} retry={list.refetch} /> : !list.data?.length && !busy.length ? (
        <EmptyState icon={<FileText className="h-6 w-6" />} title="No materials yet">Upload your lecture slides, readings or notes to get started.</EmptyState>
      ) : (
        <ul className="space-y-3">{list.data!.map((m) => <MaterialRow key={m.id} m={m} onDelete={() => del.mutate(m.id)} onReread={() => again.mutate(m.id)} />)}</ul>
      )}
    </div>
  )
}
