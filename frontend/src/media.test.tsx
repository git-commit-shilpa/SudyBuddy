import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { AiStatus, Material } from './api/types'
import { ToastProvider } from './components/ui'
import MaterialsTab from './pages/MaterialsTab'
import SettingsPage from './pages/SettingsPage'

afterEach(() => vi.restoreAllMocks())

const mat = (over: Partial<Material>): Material => ({
  id: 1, course_id: 1, filename: 'deck.pptx', file_type: 'pptx', size_bytes: 1000, unit_kind: 'slide', unit_count: 3,
  usable_units: 3, media_total: 0, media_done: 0, status: 'ready', warnings: [], error: null, created_at: '2026-01-01T00:00:00', ...over,
})

function wrap(ui: React.ReactElement) {
  return (
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ToastProvider><MemoryRouter>{ui}</MemoryRouter></ToastProvider>
    </QueryClientProvider>
  )
}

function mockFetch(routes: Record<string, unknown>) {
  const fn = vi.fn(async (url: string, init?: RequestInit) => {
    const key = `${init?.method ?? 'GET'} ${url}`
    const hit = Object.entries(routes).find(([k]) => key.startsWith(k))
    return new Response(JSON.stringify(hit ? hit[1] : {}), { status: hit ? 200 : 404 })
  })
  vi.stubGlobal('fetch', fn)
  return fn
}

describe('MaterialsTab with images and videos', () => {
  it('shows reading progress while images/videos are being processed', async () => {
    mockFetch({ 'GET /api/v1/courses/1/materials': [mat({ status: 'processing', media_total: 8, media_done: 3 })] })
    render(wrap(<MaterialsTab courseId={1} />))
    expect(await screen.findByText(/Reading images & video/)).toBeInTheDocument()
    expect(screen.getByText(/Reading 3 of 8 images \/ videos/)).toBeInTheDocument()
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '38')
    expect(screen.queryByText('View text')).not.toBeInTheDocument() // not clickable until finished
  })

  it('offers "Read again" for files with media and calls the reprocess endpoint', async () => {
    const fn = mockFetch({
      'GET /api/v1/courses/1/materials': [mat({ media_total: 2, media_done: 2 })],
      'POST /api/v1/materials/1/reprocess': mat({ status: 'processing' }),
    })
    render(wrap(<MaterialsTab courseId={1} />))
    await userEvent.click(await screen.findByRole('button', { name: /Read again/ }))
    await waitFor(() => expect(fn).toHaveBeenCalledWith('/api/v1/materials/1/reprocess', expect.objectContaining({ method: 'POST' })))
  })

  it('does not offer "Read again" for a plain text file', async () => {
    mockFetch({ 'GET /api/v1/courses/1/materials': [mat({ media_total: 0 })] })
    render(wrap(<MaterialsTab courseId={1} />))
    await screen.findByText('deck.pptx')
    expect(screen.queryByRole('button', { name: /Read again/ })).not.toBeInTheDocument()
  })

  it('shows what was read from images, video frames and speech in the text preview', async () => {
    mockFetch({
      'GET /api/v1/courses/1/materials': [mat({ media_total: 2 })],
      'GET /api/v1/materials/1/units': { material: mat({}), units: [
        { unit_no: 1, title: 'Intro', usable: true, text: 'Slide text here', media_text: [{ kind: 'image', label: 'Image 1', text: 'Calvin cycle diagram' }] },
        { unit_no: 2, title: 'Video', usable: true, text: '', media_text: [
          { kind: 'video_frame', label: 'Video 1 — on-screen at 00:10', text: 'Thylakoid' },
          { kind: 'speech', label: 'Video 1 — speech', text: '[00:00] ATP is made here' }] },
      ] },
    })
    render(wrap(<MaterialsTab courseId={1} />))
    await userEvent.click(await screen.findByRole('button', { name: 'View text' }))
    const dlg = await screen.findByRole('dialog')
    expect(within(dlg).getByText('Image 1')).toBeInTheDocument()
    expect(within(dlg).getByText('Calvin cycle diagram')).toBeInTheDocument()
    expect(within(dlg).getByText('Video 1 — on-screen at 00:10')).toBeInTheDocument()
    expect(within(dlg).getByText('[00:00] ATP is made here')).toBeInTheDocument()
  })

  it('tells the user honestly what is and is not supported', async () => {
    mockFetch({ 'GET /api/v1/courses/1/materials': [] })
    render(wrap(<MaterialsTab courseId={1} />))
    expect(await screen.findByText(/videos inside PDF or Word files/)).toBeInTheDocument()
    expect(screen.getByText(/read imperfectly/)).toBeInTheDocument()
  })
})

describe('Settings vision model', () => {
  const status = (over: Partial<AiStatus>): AiStatus => ({
    available: true, message: 'Ready', model: 'qwen2.5:3b', model_installed: true, vision_model: 'qwen2.5vl:3b', vision_installed: true,
    models: [{ name: 'qwen2.5:3b', size: 1.9e9, parameter_size: '3B' }, { name: 'qwen2.5vl:3b', size: 3.2e9, parameter_size: '3B' }], ...over,
  })

  it('lets the user pick the vision model', async () => {
    const fn = mockFetch({ 'GET /api/v1/ai/status': status({}), 'PUT /api/v1/settings/vision-model': { vision_model: 'qwen2.5:3b' } })
    render(wrap(<SettingsPage />))
    const group = await screen.findByRole('radiogroup', { name: 'Vision model' })
    expect(within(group).getByRole('radio', { name: /qwen2.5vl:3b/ })).toBeChecked()
    await userEvent.click(within(group).getByRole('radio', { name: /^qwen2.5:3b/ }))
    await waitFor(() => expect(fn).toHaveBeenCalledWith('/api/v1/settings/vision-model', expect.objectContaining({ method: 'PUT', body: JSON.stringify({ model: 'qwen2.5:3b' }) })))
  })

  it('warns with the exact pull command when the vision model is missing', async () => {
    mockFetch({ 'GET /api/v1/ai/status': status({ vision_installed: false }) })
    render(wrap(<SettingsPage />))
    expect(await screen.findByText('Vision model not installed')).toBeInTheDocument()
    expect(screen.getAllByText('ollama pull qwen2.5vl:3b').length).toBeGreaterThan(0)
  })
})
