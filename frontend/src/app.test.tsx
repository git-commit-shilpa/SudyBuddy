import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, api } from './api/client'
import type { Card, Question } from './api/types'
import { RefChip, ToastProvider, Warnings } from './components/ui'
import { daysUntil, fmtMinutes, refLabel } from './lib'
import { toMarkdown } from './pages/NotesViewer'
import { FlipCard } from './pages/FlashcardStudy'
import { QuestionView } from './pages/QuizPlay'
import SchedulePage from './pages/SchedulePage'
import { useState } from 'react'

afterEach(() => vi.restoreAllMocks())

describe('references', () => {
  it('labels pages, slides, sections and ranges accurately', () => {
    expect(refLabel({ unit_kind: 'slide', unit_no: 7 })).toBe('Slide 7')
    expect(refLabel({ unit_kind: 'page', unit_no: 3, unit_to: 5 })).toBe('Pages 3–5')
    expect(refLabel({ unit_kind: 'section', unit_no: 2, unit_to: 2 })).toBe('Section 2')
  })
  it('RefChip shows file and location', () => {
    render(<RefChip r={{ unit_kind: 'slide', unit_no: 4, material_name: 'deck.pptx' }} />)
    expect(screen.getByText('deck.pptx · Slide 4')).toBeInTheDocument()
  })
  it('exports notes to markdown with sources', () => {
    const md = toMarkdown({ id: 1, title: 'T', model: 'm', warnings: [], created_at: '', entries: [
      { id: 1, material_name: 'a.pdf', unit_kind: 'page', unit_no: 2, heading: 'H', body_md: '- x' }] })
    expect(md).toContain('## H')
    expect(md).toContain('a.pdf — Page 2')
  })
})

describe('helpers', () => {
  it('formats minutes and day counts', () => {
    expect(fmtMinutes(45)).toBe('45 min')
    expect(fmtMinutes(90)).toBe('1 h 30 min')
    expect(fmtMinutes(120)).toBe('2 h')
    const d = new Date(); d.setDate(d.getDate() + 3)
    expect(daysUntil(d.toLocaleDateString('en-CA'))).toBe(3)
  })
})

describe('Warnings', () => {
  it('renders nothing when empty and lists items otherwise', () => {
    const { container, rerender } = render(<Warnings items={[]} />)
    expect(container).toBeEmptyDOMElement()
    rerender(<Warnings items={['No OCR']} />)
    expect(screen.getByText('No OCR')).toBeInTheDocument()
  })
})

const q = (type: Question['type'], options: string[]): Question => ({ id: 1, type, prompt: 'Pick', options, refs: [] })

function Harness({ question }: { question: Question }) {
  const [v, setV] = useState<number[]>([])
  return <><QuestionView q={question} chosen={v} onChange={setV} /><output data-testid="v">{JSON.stringify(v)}</output></>
}

describe('QuestionView', () => {
  it('single-select replaces the choice', async () => {
    render(<Harness question={q('single', ['A1', 'B1', 'C1'])} />)
    await userEvent.click(screen.getByRole('radio', { name: /A1/ }))
    await userEvent.click(screen.getByRole('radio', { name: /C1/ }))
    expect(screen.getByTestId('v')).toHaveTextContent('[2]')
  })
  it('multiple-select toggles independent choices', async () => {
    render(<Harness question={q('multiple', ['A1', 'B1', 'C1'])} />)
    await userEvent.click(screen.getByRole('checkbox', { name: /A1/ }))
    await userEvent.click(screen.getByRole('checkbox', { name: /C1/ }))
    await userEvent.click(screen.getByRole('checkbox', { name: /A1/ }))
    expect(screen.getByTestId('v')).toHaveTextContent('[2]')
  })
  it('true/false shows both options', () => {
    render(<Harness question={q('true_false', ['True', 'False'])} />)
    expect(screen.getAllByRole('radio')).toHaveLength(2)
  })
  it('review mode shows the explanation, source and locks answers', () => {
    const question = { ...q('single', ['Yes', 'No']), refs: [{ material_id: 1, material_name: 'a.pdf', unit_kind: 'page' as const, unit_no: 5 }] }
    render(<QuestionView q={question} chosen={[1]} result={{ correct: [0], explanation: 'Because page 5 says so.', ok: false }} />)
    expect(screen.getByText('Not quite.')).toBeInTheDocument()
    expect(screen.getByText('Because page 5 says so.')).toBeInTheDocument()
    expect(screen.getByText('a.pdf · Page 5')).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: /Yes/ })).toBeDisabled()
  })
})

describe('FlipCard', () => {
  const card: Card = { id: 1, front: 'Where is the Calvin cycle?', back: 'In the stroma', refs: [{ material_id: 1, material_name: 'b.pptx', unit_kind: 'slide', unit_no: 3 }], box: 0, due_on: null, reviews: 0 }
  it('flips on click and exposes the source slide', async () => {
    function T() { const [f, setF] = useState(false); return <FlipCard card={card} flipped={f} onFlip={() => setF(!f)} /> }
    render(<T />)
    const btn = screen.getByRole('button', { name: 'Show answer' })
    expect(btn).toHaveAttribute('aria-pressed', 'false')
    await userEvent.click(btn)
    expect(screen.getByRole('button', { name: 'Show question' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByText('b.pptx · Slide 3')).toBeInTheDocument()
  })
})

describe('api client', () => {
  it('turns server errors into readable messages', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: 'Model not installed' }), { status: 422 })))
    await expect(api.courses()).rejects.toMatchObject({ message: 'Model not installed', status: 422 })
  })
  it('explains when the server is unreachable', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('failed')))
    await expect(api.courses()).rejects.toBeInstanceOf(ApiError)
    await expect(api.courses()).rejects.toThrow(/Cannot reach/)
  })
})

describe('SchedulePage', () => {
  it('lists sessions by day and persists a tick', async () => {
    const plan = { id: 1, title: 'Plan', exam_date: '2030-01-10', hours_per_day: 2, warnings: ['Time is tight'], sessions: [
      { id: 11, day: '2030-01-05', topic: 'a.pdf: pages 1–3', activity: 'study', minutes: 60, done: false, refs: [{ material_id: 1, material_name: 'a.pdf', unit_kind: 'page', unit_no: 1, unit_to: 3 }] }] }
    const fetchMock = vi.fn(async (_url: string, init?: RequestInit) =>
      new Response(JSON.stringify(init?.method === 'PATCH' ? { id: 11, done: true } : plan), { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <ToastProvider><MemoryRouter initialEntries={['/courses/1/schedules/1']}>
          <Routes><Route path="/courses/:courseId/schedules/:id" element={<SchedulePage />} /></Routes>
        </MemoryRouter></ToastProvider>
      </QueryClientProvider>)
    expect(await screen.findByText('Time is tight')).toBeInTheDocument()
    expect(screen.getByText('a.pdf · Pages 1–3')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('checkbox'))
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith('/api/v1/plan-sessions/11', expect.objectContaining({ method: 'PATCH' })))
    await waitFor(() => expect(screen.getByRole('checkbox')).toBeChecked())
  })
})
