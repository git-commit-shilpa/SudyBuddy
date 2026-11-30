import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { api } from './api/client'
import type { Card, Deck } from './api/types'
import FlashcardStudy from './pages/FlashcardStudy'

afterEach(() => vi.restoreAllMocks())

const PAST = '2000-01-01'
const FUTURE = '2999-01-01'
const card = (id: number, due_on: string | null): Card => ({
  id, front: `Q${id}`, back: `A${id}`, refs: [], box: 1, due_on, reviews: 0,
})
const deck = (cards: Card[]): Deck => ({ id: 5, title: 'Deck', model: 'm', warnings: [], cards })

function renderStudy(d: Deck) {
  vi.spyOn(api, 'deck').mockResolvedValue(d)
  const review = vi.spyOn(api, 'reviewCard').mockResolvedValue(d.cards[0])
  const reset = vi.spyOn(api, 'resetDeck').mockResolvedValue({ ok: true })
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={['/courses/1/decks/5']}>
        <Routes><Route path="courses/:courseId/decks/:id" element={<FlashcardStudy />} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return { review, reset }
}

const flipAndRate = async (user: ReturnType<typeof userEvent.setup>, label: RegExp) => {
  await user.click(screen.getByRole('button', { name: /show answer/i }))
  await user.click(screen.getByRole('button', { name: label }))
}

describe('FlashcardStudy session', () => {
  it('starts with only the due cards and offers the whole deck as a tab', async () => {
    renderStudy(deck([card(1, null), card(2, PAST), card(3, FUTURE)]))
    expect(await screen.findByText('1 / 2')).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Due (2)' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByRole('tab', { name: 'All (3)' })).toHaveAttribute('aria-selected', 'false')
  })

  it('records answers, advances, and re-queues missed cards', async () => {
    const user = userEvent.setup()
    const { review } = renderStudy(deck([card(1, null), card(2, null)]))
    expect(await screen.findByText('1 / 2')).toBeInTheDocument()
    await flipAndRate(user, /still learning/i)
    expect(review).toHaveBeenCalledWith(1, false)
    expect(await screen.findByText('2 / 3')).toBeInTheDocument() // the missed card comes back
    await flipAndRate(user, /i knew it/i)
    expect(review).toHaveBeenCalledWith(2, true)
    expect(await screen.findByText('3 / 3')).toBeInTheDocument()
  })

  it('finishes with a summary of cards known', async () => {
    const user = userEvent.setup()
    renderStudy(deck([card(1, null), card(2, null)]))
    await screen.findByText('1 / 2')
    await flipAndRate(user, /i knew it/i)
    await flipAndRate(user, /i knew it/i)
    expect(await screen.findByText('Session complete!')).toBeInTheDocument()
    expect(screen.getByText(/You knew 2 cards/)).toBeInTheDocument()
  })

  it('switching mode restarts the session from the first card', async () => {
    const user = userEvent.setup()
    renderStudy(deck([card(1, null), card(2, FUTURE), card(3, FUTURE)]))
    await screen.findByText('1 / 1')
    await flipAndRate(user, /i knew it/i)
    expect(await screen.findByText('Session complete!')).toBeInTheDocument()
    await user.click(screen.getByRole('tab', { name: 'All (3)' }))
    expect(await screen.findByText('1 / 3')).toBeInTheDocument()
    expect(screen.queryByText('Session complete!')).not.toBeInTheDocument()
  })

  it('says nothing is due and lets you study the whole deck', async () => {
    const user = userEvent.setup()
    renderStudy(deck([card(1, FUTURE), card(2, FUTURE)]))
    expect(await screen.findByText('Nothing due right now')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Study all cards' }))
    expect(await screen.findByText('1 / 2')).toBeInTheDocument()
  })

  it('resets progress through the API', async () => {
    const user = userEvent.setup()
    const { reset } = renderStudy(deck([card(1, FUTURE)]))
    await user.click(await screen.findByRole('button', { name: /reset progress/i }))
    await waitFor(() => expect(reset).toHaveBeenCalledWith(5))
  })

  it('shuffle keeps the remaining cards and returns to the first', async () => {
    const user = userEvent.setup()
    renderStudy(deck([card(1, null), card(2, null), card(3, null)]))
    await screen.findByText('1 / 3')
    await flipAndRate(user, /i knew it/i)
    expect(await screen.findByText('2 / 3')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /shuffle/i }))
    expect(await screen.findByText('1 / 2')).toBeInTheDocument()
  })
})
