export type UnitKind = 'page' | 'slide' | 'section'

export interface Ref {
  material_id: number
  material_name: string
  unit_kind: UnitKind
  unit_no: number
  unit_to?: number
}

export interface Course {
  id: number
  name: string
  description: string
  color: string
  exam_date: string | null
  created_at: string
  counts: { materials: number; notes: number; quizzes: number; decks: number; plans: number }
}

export interface Material {
  id: number
  course_id: number
  filename: string
  file_type: 'pdf' | 'pptx' | 'docx'
  size_bytes: number
  unit_kind: UnitKind
  unit_count: number
  usable_units: number
  media_total: number
  media_done: number
  status: 'processing' | 'ready' | 'failed'
  warnings: string[]
  error: string | null
  created_at: string
}

export interface MediaText {
  kind: 'image' | 'video_frame' | 'speech'
  label: string
  text: string
}

export interface UnitsResponse {
  material: Material
  units: { unit_no: number; title: string | null; usable: boolean; text: string; media_text: MediaText[] }[]
}

export interface Job {
  id: number
  course_id: number
  kind: 'notes' | 'quiz' | 'flashcards'
  status: 'queued' | 'running' | 'done' | 'failed' | 'cancelled'
  progress: number
  message: string
  warnings: string[]
  error: string | null
  result_id: number | null
  model: string
}

export interface AiStatus {
  available: boolean
  message: string
  model: string
  model_installed: boolean
  vision_model: string
  vision_installed: boolean
  models: { name: string; size: number; parameter_size: string | null }[]
}

export interface NotesSummary { id: number; title: string; model: string; created_at: string; entry_count: number; warnings: string[] }
export interface NotesSet {
  id: number
  title: string
  model: string
  warnings: string[]
  created_at: string
  entries: { id: number; material_name: string; unit_kind: UnitKind; unit_no: number; heading: string; body_md: string }[]
}

export type QuestionType = 'single' | 'multiple' | 'true_false'
export interface Question {
  id: number
  type: QuestionType
  prompt: string
  options: string[]
  refs: Ref[]
  correct?: number[]
  explanation?: string
}
export interface Quiz { id: number; title: string; difficulty: string; requested_count: number; warnings: string[]; model: string; questions: Question[] }
export interface QuizSummary {
  id: number; title: string; difficulty: string; question_count: number; requested_count: number
  model: string; created_at: string; warnings: string[]; attempts: number; best_score: number | null
}
export interface QuizResult {
  id: number
  score: number
  total: number
  results: { question_id: number; chosen: number[]; correct: boolean }[]
  questions: Required<Question>[]
}

export interface Card { id: number; front: string; back: string; refs: Ref[]; box: number; due_on: string | null; reviews: number }
export interface Deck { id: number; title: string; model: string; warnings: string[]; cards: Card[] }
export interface DeckSummary { id: number; title: string; model: string; created_at: string; warnings: string[]; card_count: number; due_count: number; mastered: number }

export interface PlanSession {
  id: number
  day: string
  topic: string
  activity: 'study' | 'review' | 'practice'
  minutes: number
  refs: Ref[]
  done: boolean
}
export interface Plan { id: number; title: string; exam_date: string; hours_per_day: number; warnings: string[]; sessions: PlanSession[] }
export interface PlanSummary { id: number; title: string; exam_date: string; hours_per_day: number; created_at: string; warnings: string[]; session_count: number; done_count: number }
