import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Cpu, Eye, RefreshCw, ShieldCheck } from 'lucide-react'
import { api } from '../api/client'
import { ErrorBox, Notice, PageLoader, useToast } from '../components/ui'
import { fmtBytes } from '../lib'

export default function SettingsPage() {
  const qc = useQueryClient()
  const toast = useToast()
  const st = useQuery({ queryKey: ['ai-status'], queryFn: api.aiStatus, retry: false })
  const set = useMutation({
    mutationFn: api.setModel,
    onSuccess: (r) => { qc.invalidateQueries({ queryKey: ['ai-status'] }); toast(`Now using ${r.model}`) },
    onError: (e) => toast((e as Error).message, 'err'),
  })
  const setVision = useMutation({
    mutationFn: api.setVisionModel,
    onSuccess: (r) => { qc.invalidateQueries({ queryKey: ['ai-status'] }); toast(`Images and video frames will be read with ${r.vision_model}`) },
    onError: (e) => toast((e as Error).message, 'err'),
  })
  if (st.isLoading) return <PageLoader />
  if (st.error || !st.data) return <ErrorBox error={st.error} retry={st.refetch} />
  const s = st.data
  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <div><h1 className="text-2xl font-bold">Settings</h1><p className="text-slate-500">Choose which local model writes your study material.</p></div>

      <section className="card space-y-4 p-5">
        <div className="flex items-center justify-between">
          <h2 className="flex items-center gap-2 font-bold"><Cpu className="h-5 w-5 text-brand-600" /> AI model (Ollama)</h2>
          <button className="btn-ghost !py-1.5" onClick={() => st.refetch()}><RefreshCw className="h-4 w-4" /> Refresh</button>
        </div>
        {!s.available ? (
          <Notice tone="warn" title="Ollama is not reachable">{s.message} Then press Refresh. Install from ollama.com if you haven't yet.</Notice>
        ) : (<>
          {!s.model_installed && <Notice tone="warn" title="Selected model is not installed">{s.message}</Notice>}
          {s.models.length === 0 ? <Notice tone="warn">No models installed. Run <code>ollama pull qwen2.5:3b</code> in a terminal.</Notice> : (
            <fieldset><legend className="label">Installed models</legend>
              <div className="space-y-2" role="radiogroup">
                {s.models.map((m) => (
                  <label key={m.name} className={`flex cursor-pointer items-center gap-3 rounded-xl border-2 px-4 py-3 text-sm ${m.name === s.model ? 'border-brand-500 bg-brand-50 dark:bg-brand-900/30' : 'border-slate-200 dark:border-slate-700'}`}>
                    <input type="radio" name="model" className="accent-indigo-600" checked={m.name === s.model} disabled={set.isPending} onChange={() => set.mutate(m.name)} />
                    <span className="flex-1 font-semibold">{m.name}</span>
                    <span className="text-xs text-slate-500">{[m.parameter_size, fmtBytes(m.size)].filter(Boolean).join(' · ')}</span>
                  </label>
                ))}
              </div>
              <p className="mt-2 text-xs text-slate-500">Default: qwen2.5:3b. Larger models write better content but are slower and need more memory. Get more with <code>ollama pull &lt;name&gt;</code>.</p>
            </fieldset>
          )}
        </>)}
      </section>

      {s.available && (
        <section className="card space-y-4 p-5">
          <h2 className="flex items-center gap-2 font-bold"><Eye className="h-5 w-5 text-brand-600" /> Vision model (images &amp; video)</h2>
          {!s.vision_installed && <Notice tone="warn" title="Vision model not installed">Images and video frames can't be read until you run <code>ollama pull {s.vision_model}</code> (about 3 GB, one time) or pick another vision model below.</Notice>}
          <p className="text-sm text-slate-500">Reads text, tables, charts and diagrams in pictures, scanned pages and video frames. Pick an Ollama <b>vision</b> model (for example <code>qwen2.5vl:3b</code> or <code>llama3.2-vision</code>) — choosing a text-only model won't work.</p>
          <div className="space-y-2" role="radiogroup" aria-label="Vision model">
            {s.models.map((m) => (
              <label key={m.name} className={`flex cursor-pointer items-center gap-3 rounded-xl border-2 px-4 py-3 text-sm ${m.name === s.vision_model ? 'border-brand-500 bg-brand-50 dark:bg-brand-900/30' : 'border-slate-200 dark:border-slate-700'}`}>
                <input type="radio" name="vision" className="accent-indigo-600" checked={m.name === s.vision_model} disabled={setVision.isPending} onChange={() => setVision.mutate(m.name)} />
                <span className="flex-1 font-semibold">{m.name}</span>
                <span className="text-xs text-slate-500">{[m.parameter_size, fmtBytes(m.size)].filter(Boolean).join(' · ')}</span>
              </label>
            ))}
          </div>
          <p className="text-xs text-slate-500">Speech in videos is transcribed with Whisper (<code>base</code>) on your computer. Its model (~150 MB) is downloaded once, the first time a video is processed — the only time StudyBuddy goes online.</p>
        </section>
      )}

      <section className="card space-y-2 p-5 text-sm">
        <h2 className="flex items-center gap-2 font-bold"><ShieldCheck className="h-5 w-5 text-emerald-600" /> Privacy & limits</h2>
        <ul className="list-disc space-y-1 pl-5 text-slate-600 dark:text-slate-300">
          <li>Everything runs on this computer. Your files and generated content never leave it.</li>
          <li>Images, scanned pages and videos embedded in slides are read by local models. Handwriting, tiny text and complex diagrams may be read imperfectly; check important details against your source.</li>
          <li>Small local models can make mistakes. StudyBuddy checks that each item matches the cited page or slide, but always verify important facts against your source.</li>
        </ul>
      </section>
    </div>
  )
}
