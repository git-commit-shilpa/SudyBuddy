import type {
  AiStatus, Course, Deck, DeckSummary, Job, Material, NotesSet, NotesSummary, Plan, PlanSummary,
  Quiz, QuizResult, QuizSummary, UnitsResponse,
} from './types'

export class ApiError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

async function req<T>(path: string, init: RequestInit = {}): Promise<T> {
  let res: Response
  try {
    res = await fetch(`/api/v1${path}`, init)
  } catch {
    throw new ApiError('Cannot reach the StudyBuddy server. Is it running?', 0)
  }
  if (res.status === 204) return undefined as T
  let body: unknown = null
  try {
    body = await res.json()
  } catch {
    /* non-JSON error body */
  }
  if (!res.ok) {
    const detail = (body as { detail?: unknown } | null)?.detail
    throw new ApiError(typeof detail === 'string' ? detail : `Request failed (${res.status})`, res.status)
  }
  return body as T
}

const json = (method: string, data?: unknown): RequestInit => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: data === undefined ? undefined : JSON.stringify(data),
})

export interface Selection {
  material_ids: number[]
  unit_from?: number | null
  unit_to?: number | null
  title?: string
}
export interface QuizOptions extends Selection {
  count: number
  difficulty: 'easy' | 'medium' | 'hard'
  types: string[]
}
export interface PlanOptions {
  material_ids: number[]
  hours_per_day: number
  exam_date?: string | null
  days_off?: string[]
}

export const api = {
  aiStatus: () => req<AiStatus>('/ai/status'),
  setModel: (model: string) => req<{ model: string }>('/settings/model', json('PUT', { model })),
  setVisionModel: (model: string) => req<{ vision_model: string }>('/settings/vision-model', json('PUT', { model })),

  courses: () => req<Course[]>('/courses'),
  course: (id: number) => req<Course>(`/courses/${id}`),
  createCourse: (d: { name: string; description?: string; color?: string; exam_date?: string | null }) =>
    req<Course>('/courses', json('POST', d)),
  updateCourse: (id: number, d: Record<string, unknown>) => req<Course>(`/courses/${id}`, json('PATCH', d)),
  deleteCourse: (id: number) => req<void>(`/courses/${id}`, { method: 'DELETE' }),

  materials: (cid: number) => req<Material[]>(`/courses/${cid}/materials`),
  upload: (cid: number, file: File) => {
    const fd = new FormData()
    fd.append('file', file)
    return req<Material>(`/courses/${cid}/materials`, { method: 'POST', body: fd })
  },
  units: (mid: number) => req<UnitsResponse>(`/materials/${mid}/units`),
  reprocess: (id: number) => req<Material>(`/materials/${id}/reprocess`, json('POST')),
  deleteMaterial: (id: number) => req<void>(`/materials/${id}`, { method: 'DELETE' }),

  generateNotes: (cid: number, d: Selection) => req<Job>(`/courses/${cid}/notes/generate`, json('POST', d)),
  generateQuiz: (cid: number, d: QuizOptions) => req<Job>(`/courses/${cid}/quizzes/generate`, json('POST', d)),
  generateCards: (cid: number, d: Selection & { count: number }) =>
    req<Job>(`/courses/${cid}/flashcards/generate`, json('POST', d)),
  job: (id: number) => req<Job>(`/jobs/${id}`),
  cancelJob: (id: number) => req<Job>(`/jobs/${id}/cancel`, json('POST')),

  notesList: (cid: number) => req<NotesSummary[]>(`/courses/${cid}/notes`),
  notes: (id: number) => req<NotesSet>(`/notes/${id}`),
  deleteNotes: (id: number) => req<void>(`/notes/${id}`, { method: 'DELETE' }),

  quizzes: (cid: number) => req<QuizSummary[]>(`/courses/${cid}/quizzes`),
  quiz: (id: number, answers = false) => req<Quiz>(`/quizzes/${id}?answers=${answers}`),
  submitQuiz: (id: number, answers: Record<number, number[]>) =>
    req<QuizResult>(`/quizzes/${id}/attempts`, json('POST', { answers })),
  attempts: (id: number) => req<{ id: number; score: number; total: number; created_at: string }[]>(`/quizzes/${id}/attempts`),
  deleteQuiz: (id: number) => req<void>(`/quizzes/${id}`, { method: 'DELETE' }),

  decks: (cid: number) => req<DeckSummary[]>(`/courses/${cid}/flashcard-decks`),
  deck: (id: number) => req<Deck>(`/flashcard-decks/${id}`),
  reviewCard: (id: number, known: boolean) => req<Deck['cards'][number]>(`/flashcards/${id}/review`, json('POST', { known })),
  resetDeck: (id: number) => req<{ ok: boolean }>(`/flashcard-decks/${id}/reset`, json('POST')),
  deleteDeck: (id: number) => req<void>(`/flashcard-decks/${id}`, { method: 'DELETE' }),

  plans: (cid: number) => req<PlanSummary[]>(`/courses/${cid}/schedules`),
  plan: (id: number) => req<Plan>(`/schedules/${id}`),
  createPlan: (cid: number, d: PlanOptions) => req<Plan>(`/courses/${cid}/schedules`, json('POST', d)),
  setSessionDone: (id: number, done: boolean) => req<{ id: number; done: boolean }>(`/plan-sessions/${id}`, json('PATCH', { done })),
  deletePlan: (id: number) => req<void>(`/schedules/${id}`, { method: 'DELETE' }),
}
