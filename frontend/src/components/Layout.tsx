import { useQuery } from '@tanstack/react-query'
import { GraduationCap, LayoutDashboard, Moon, Settings as SettingsIcon, Sun } from 'lucide-react'
import { useState } from 'react'
import { NavLink, Outlet } from 'react-router-dom'
import { api } from '../api/client'

function ThemeToggle() {
  const [dark, setDark] = useState(() => document.documentElement.classList.contains('dark'))
  return (
    <button className="btn-ghost !p-2" aria-label={dark ? 'Switch to light mode' : 'Switch to dark mode'}
      onClick={() => {
        const next = !dark
        document.documentElement.classList.toggle('dark', next)
        try { localStorage.setItem('theme', next ? 'dark' : 'light') } catch { /* storage blocked */ }
        setDark(next)
      }}>
      {dark ? <Sun className="h-5 w-5" /> : <Moon className="h-5 w-5" />}
    </button>
  )
}

export function AiPill() {
  const { data, isLoading } = useQuery({ queryKey: ['ai-status'], queryFn: api.aiStatus, refetchInterval: 15000, retry: false })
  const ok = !!data?.available && data.model_installed
  const label = isLoading ? 'Checking AI…' : ok ? data!.model : data?.available ? 'Model missing' : 'AI offline'
  return (
    <NavLink to="/settings" title={data?.message ?? 'Checking Ollama'} className="flex items-center gap-2 rounded-full border border-slate-200 px-3 py-1 text-xs font-semibold dark:border-slate-700">
      <span className={`h-2 w-2 rounded-full ${isLoading ? 'bg-slate-400' : ok ? 'bg-emerald-500' : 'bg-rose-500'}`} />
      {label}
    </NavLink>
  )
}

const nav = [
  { to: '/', label: 'Courses', icon: LayoutDashboard, end: true },
  { to: '/settings', label: 'Settings', icon: SettingsIcon, end: false },
]

export default function Layout() {
  return (
    <div className="min-h-screen lg:flex">
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 flex-col border-r border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900 lg:flex">
        <NavLink to="/" className="mb-8 flex items-center gap-3 px-2 pt-2">
          <span className="grid h-10 w-10 place-items-center rounded-xl bg-gradient-to-br from-brand-500 to-violet-600 text-white shadow"><GraduationCap className="h-6 w-6" /></span>
          <span><span className="block text-lg font-bold leading-tight">StudyBuddy</span><span className="block text-xs text-slate-500">Your study companion</span></span>
        </NavLink>
        <nav className="space-y-1" aria-label="Main">
          {nav.map(({ to, label, icon: Icon, end }) => (
            <NavLink key={to} to={to} end={end} className={({ isActive }) => `flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-semibold ${isActive ? 'bg-brand-50 text-brand-700 dark:bg-brand-900/40 dark:text-brand-200' : 'text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800'}`}>
              <Icon className="h-5 w-5" /> {label}
            </NavLink>
          ))}
        </nav>
        <div className="mt-auto flex items-center justify-between"><AiPill /><ThemeToggle /></div>
      </aside>

      <div className="min-w-0 flex-1">
        <header className="sticky top-0 z-30 flex items-center justify-between border-b border-slate-200 bg-white/80 px-4 py-3 backdrop-blur dark:border-slate-800 dark:bg-slate-900/80 lg:hidden">
          <NavLink to="/" className="flex items-center gap-2 font-bold"><GraduationCap className="h-6 w-6 text-brand-600" /> StudyBuddy</NavLink>
          <div className="flex items-center gap-1"><AiPill /><ThemeToggle /></div>
        </header>
        <main className="mx-auto w-full max-w-6xl px-4 py-6 pb-24 sm:px-6 lg:px-8 lg:py-10 lg:pb-10"><Outlet /></main>
        <nav className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-2 border-t border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900 lg:hidden" aria-label="Main mobile">
          {nav.map(({ to, label, icon: Icon, end }) => (
            <NavLink key={to} to={to} end={end} className={({ isActive }) => `flex flex-col items-center gap-0.5 py-2 text-xs font-semibold ${isActive ? 'text-brand-600' : 'text-slate-500'}`}>
              <Icon className="h-5 w-5" /> {label}
            </NavLink>
          ))}
        </nav>
      </div>
    </div>
  )
}
