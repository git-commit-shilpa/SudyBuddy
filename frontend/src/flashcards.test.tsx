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

// A tiny stateful "server": reviews change the stored cards, and api.deck always returns the stored state, like the
// real backend. Rendering twice with fresh QueryClients simulates a full page reload.
function fakeServer(cards: Card[]) {
  const stored = cards.map((c) => ({ ...c }))
  const deckSpy = vi.spyOn(api, 'deck').mockImplementation(async () => deck(stored.map((c) => ({ ...c }))))
  const reviewSpy = vi.spyOn(api, 'reviewCard').mockImplementation(async (cid, known) => {
    const c = stored.find((x) => x.id === cid)!
    c.reviews += 1
    c.box = known ? c.box + 2 : 1 // box >= 3 counts as mastered
    c.due_on = known ? FUTURE : PAST
    return { ...c }
  })
  return { deckSpy, reviewSpy }
}

function mount() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={['/courses/1/decks/5']}>
        <Routes><Route path="courses/:courseId/decks/:id" element={<FlashcardStudy />} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('FlashcardStudy header counts reflect completed reviews', () => {
  it('updates "due today", "mastered" and the Due tab as cards are reviewed', async () => {
    const user = userEvent.setup()
    fakeServer([card(1, PAST), card(2, PAST), card(3, PAST)])
    mount()
    expect(await screen.findByText(/3 cards · 3 due today · 0 mastered/)).toBeInTheDocument()
    await flipAndRate(user, /i knew it/i)
    expect(await screen.findByText(/3 cards · 2 due today · 1 mastered/)).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Due (2)' })).toBeInTheDocument()
    await flipAndRate(user, /i knew it/i)
    expect(await screen.findByText(/3 cards · 1 due today · 2 mastered/)).toBeInTheDocument()
  })

  it('a missed card stays due, and the session position and queue are not reset by the refresh', async () => {
    const user = userEvent.setup()
    const { deckSpy } = fakeServer([card(1, PAST), card(2, PAST)])
    mount()
    expect(await screen.findByText('1 / 2')).toBeInTheDocument()
    await flipAndRate(user, /still learning/i)
    expect(await screen.findByText('2 / 3')).toBeInTheDocument() // card 1 re-queued, we moved on
    await waitFor(() => expect(deckSpy.mock.calls.length).toBeGreaterThan(1)) // the deck was refetched
    expect(screen.getByText(/2 cards · 2 due today · 0 mastered/)).toBeInTheDocument()
    expect(screen.getByText('2 / 3')).toBeInTheDocument() // refetch did not restart the session
    expect(screen.getByText('Q2')).toBeInTheDocument()
  })

  it('refetches the deck after a review so the server stays the source of truth', async () => {
    const user = userEvent.setup()
    const { deckSpy } = fakeServer([card(1, PAST), card(2, PAST)])
    mount()
    await screen.findByText('1 / 2')
    const before = deckSpy.mock.calls.length
    await flipAndRate(user, /i knew it/i)
    await waitFor(() => expect(deckSpy.mock.calls.length).toBeGreaterThan(before))
  })

  it('shows the persisted counts after a reload (fresh cache, same server state)', async () => {
    const user = userEvent.setup()
    fakeServer([card(1, PAST), card(2, PAST)])
    const first = mount()
    await screen.findByText('1 / 2')
    await flipAndRate(user, /i knew it/i)
    expect(await screen.findByText(/2 cards · 1 due today · 1 mastered/)).toBeInTheDocument()
    first.unmount()
    mount() // "reload": new QueryClient, nothing cached
    expect(await screen.findByText(/2 cards · 1 due today · 1 mastered/)).toBeInTheDocument()
    expect(screen.getByText('1 / 1')).toBeInTheDocument() // only the still-due card is queued
  })

  it('still resets through the API and refreshes the counts', async () => {
    const user = userEvent.setup()
    fakeServer([card(1, PAST)])
    vi.spyOn(api, 'resetDeck').mockResolvedValue({ ok: true })
    mount()
    await screen.findByText('1 / 1')
    await flipAndRate(user, /i knew it/i)
    expect(await screen.findByText('Session complete!')).toBeInTheDocument()
    expect(screen.getByText(/1 cards · 0 due today · 1 mastered/)).toBeInTheDocument()
  })
})
