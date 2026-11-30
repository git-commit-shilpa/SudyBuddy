import { Route, Routes } from 'react-router-dom'
import Layout from './components/Layout'
import CoursePage from './pages/CoursePage'
import Dashboard from './pages/Dashboard'
import FlashcardStudy from './pages/FlashcardStudy'
import NotesViewer from './pages/NotesViewer'
import QuizPlay from './pages/QuizPlay'
import SchedulePage from './pages/SchedulePage'
import SettingsPage from './pages/SettingsPage'
import { EmptyState } from './components/ui'
import { SearchX } from 'lucide-react'

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Dashboard />} />
        <Route path="courses/:courseId" element={<CoursePage />} />
        <Route path="courses/:courseId/notes/:id" element={<NotesViewer />} />
        <Route path="courses/:courseId/quizzes/:id" element={<QuizPlay />} />
        <Route path="courses/:courseId/decks/:id" element={<FlashcardStudy />} />
        <Route path="courses/:courseId/schedules/:id" element={<SchedulePage />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="*" element={<EmptyState icon={<SearchX className="h-6 w-6" />} title="Page not found">That page doesn't exist.</EmptyState>} />
      </Route>
    </Routes>
  )
}
