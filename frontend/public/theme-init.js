// Applies the saved/system colour theme before first paint (external file so the strict CSP allows it).
try {
  var t = localStorage.getItem('theme')
  if (t === 'dark' || (!t && matchMedia('(prefers-color-scheme: dark)').matches)) document.documentElement.classList.add('dark')
} catch (e) { /* storage blocked: fall back to light */ }
