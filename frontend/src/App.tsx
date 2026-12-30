import { ClerkProvider } from '@clerk/react'
import type { ReactNode } from 'react'
import { Account } from './components/account/Account.tsx'
import { ServiceStatus } from './components/account/ServiceStatus.tsx'
import { ErrorBoundary } from './components/panel/ErrorBoundary.tsx'

type AppProps = {
  /** Clerk's publishable key; without one the app runs with sign-in off. */
  publishableKey: string | undefined
}

/**
 * The page. Each panel for signed-in people has a boundary of its own; this one
 * is for what throws outside them, so that a sentence stands there and not an
 * empty page.
 */
function App({ publishableKey }: AppProps) {
  return (
    <ErrorBoundary fallback={<PageStopped />}>
      <Content publishableKey={publishableKey} />
    </ErrorBoundary>
  )
}

function PageStopped() {
  return (
    <main>
      <h1>Job board</h1>
      <p role="alert">This page stopped working. Reload it to try again.</p>
    </main>
  )
}

function Content({ publishableKey }: AppProps) {
  const key = publishableKey?.trim()
  // Without a key Clerk is never mounted: it could not load, so its controls
  // would render nothing and never say why.
  if (!key) {
    return (
      <Page>
        <p>
          Sign-in is not configured: set <code>VITE_CLERK_PUBLISHABLE_KEY</code>{' '}
          to turn it on.
        </p>
      </Page>
    )
  }
  return (
    <ClerkProvider publishableKey={key}>
      <Page>
        <Account />
      </Page>
    </ClerkProvider>
  )
}

function Page({ children }: { children: ReactNode }) {
  return (
    <main>
      <h1>Job board</h1>
      <p>
        Describe the work you want, and get job postings scored against it,
        best first.
      </p>
      <ServiceStatus />
      {children}
      {/* The build writes the file (vite.config.ts), so the development server has none. */}
      <footer>
        <a href="/licenses.txt" target="_blank" rel="noopener noreferrer">
          Licenses of the software used here
        </a>
      </footer>
    </main>
  )
}

export default App
