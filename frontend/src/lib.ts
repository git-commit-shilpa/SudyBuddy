import type { Ref } from './api/types'

export const COLORS: Record<string, { bg: string; soft: string; text: string; ring: string }> = {
  indigo: { bg: 'bg-indigo-500', soft: 'bg-indigo-50 dark:bg-indigo-950', text: 'text-indigo-600 dark:text-indigo-300', ring: 'ring-indigo-200' },
  violet: { bg: 'bg-violet-500', soft: 'bg-violet-50 dark:bg-violet-950', text: 'text-violet-600 dark:text-violet-300', ring: 'ring-violet-200' },
  rose: { bg: 'bg-rose-500', soft: 'bg-rose-50 dark:bg-rose-950', text: 'text-rose-600 dark:text-rose-300', ring: 'ring-rose-200' },
  amber: { bg: 'bg-amber-500', soft: 'bg-amber-50 dark:bg-amber-950', text: 'text-amber-600 dark:text-amber-300', ring: 'ring-amber-200' },
  emerald: { bg: 'bg-emerald-500', soft: 'bg-emerald-50 dark:bg-emerald-950', text: 'text-emerald-600 dark:text-emerald-300', ring: 'ring-emerald-200' },
  sky: { bg: 'bg-sky-500', soft: 'bg-sky-50 dark:bg-sky-950', text: 'text-sky-600 dark:text-sky-300', ring: 'ring-sky-200' },
  teal: { bg: 'bg-teal-500', soft: 'bg-teal-50 dark:bg-teal-950', text: 'text-teal-600 dark:text-teal-300', ring: 'ring-teal-200' },
  orange: { bg: 'bg-orange-500', soft: 'bg-orange-50 dark:bg-orange-950', text: 'text-orange-600 dark:text-orange-300', ring: 'ring-orange-200' },
}

const KIND_LABEL = { page: 'Page', slide: 'Slide', section: 'Section' } as const

/** "Slide 7", "Pages 3–5" */
export function refLabel(r: Pick<Ref, 'unit_kind' | 'unit_no' | 'unit_to'>): string {
  const base = KIND_LABEL[r.unit_kind]
  if (r.unit_to && r.unit_to !== r.unit_no) return `${base}s ${r.unit_no}–${r.unit_to}`
  return `${base} ${r.unit_no}`
}

export function fmtBytes(n: number): string {
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`
  return `${(n / 1024 / 1024).toFixed(1)} MB`
}

export function fmtDate(iso: string, opts: Intl.DateTimeFormatOptions = { day: 'numeric', month: 'short', year: 'numeric' }): string {
  const d = /^\d{4}-\d{2}-\d{2}$/.test(iso) ? new Date(`${iso}T00:00:00`) : new Date(iso.endsWith('Z') ? iso : `${iso}Z`)
  return d.toLocaleDateString(undefined, opts)
}

export function daysUntil(iso: string): number {
  const d = new Date(`${iso}T00:00:00`)
  const t = new Date()
  t.setHours(0, 0, 0, 0)
  return Math.round((d.getTime() - t.getTime()) / 86400000)
}

export function fmtMinutes(m: number): string {
  if (m < 60) return `${m} min`
  const h = Math.floor(m / 60)
  const r = m % 60
  return r ? `${h} h ${r} min` : `${h} h`
}
