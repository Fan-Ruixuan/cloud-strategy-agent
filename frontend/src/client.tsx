import { StrictMode, startTransition } from 'react'
import { createRoot } from 'react-dom/client'
import { StartClient } from '@tanstack/react-start/client'

startTransition(() => {
  const container = document.getElementById('root')
  if (!container) {
    console.error('[client] #root element not found')
    return
  }
  const root = createRoot(container)
  root.render(
    <StrictMode>
      <StartClient />
    </StrictMode>,
  )
})
