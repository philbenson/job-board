import { render, screen } from '@testing-library/react'
import { createRef, type ReactNode } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { TOKEN } from '../test/signedIn.ts'
import { DroppedPostings } from './DroppedPostings.tsx'
import { FilterWords } from './FilterWords.tsx'
import { InterviewPanel } from './InterviewPanel.tsx'
import { LeadsPanel } from './LeadsPanel.tsx'
import { LeadWeightsPanel } from './LeadWeightsPanel.tsx'
import { LinksPanel } from './LinksPanel.tsx'
import { MarksPanel } from './MarksPanel.tsx'
import { ModelKeyPanel } from './ModelKeyPanel.tsx'
import { ProfilePanel } from './ProfilePanel.tsx'
import { QuestionPanel } from './QuestionPanel.tsx'
import { ResumePanel } from './ResumePanel.tsx'
import { ResumeTextCheck } from './ResumeTextCheck.tsx'
import { UsagePanel } from './UsagePanel.tsx'

const getToken = vi.hoisted(() => vi.fn<() => Promise<string | null>>())

vi.mock('@clerk/react', () => ({
  useAuth: () => ({ isLoaded: true, isSignedIn: true, getToken }),
}))

const nothing = () => {}

const PANELS: [string, () => ReactNode][] = [
  ['the dropped postings', () => <DroppedPostings />],
  ['the filter words', () => <FilterWords />],
  ['the interview', () => <InterviewPanel />],
  ['the leads', () => <LeadsPanel />],
  ['the weights', () => <LeadWeightsPanel />],
  ['the links', () => <LinksPanel />],
  ['the marks', () => <MarksPanel kind="applied" />],
  ['the key', () => <ModelKeyPanel />],
  ['the profile', () => <ProfilePanel />],
  [
    'the last question',
    () => (
      <QuestionPanel
        box={createRef()}
        about={null}
        onBack={nothing}
        onForget={nothing}
        onEnded={nothing}
      />
    ),
  ],
  ['the resume', () => <ResumePanel />],
  ["the resume's text", () => <ResumeTextCheck />],
  ['the usage', () => <UsagePanel />],
]

describe('a panel whose service no longer accepts the sign-in', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it.each(PANELS)('says to sign in again where it would show %s', async (_what, show) => {
    getToken.mockResolvedValue(TOKEN)
    vi.stubGlobal('fetch', () => Promise.resolve(new Response('<html>', { status: 401 })))

    render(show())

    expect(
      await screen.findByText('The service did not accept your sign-in. Sign in again.'),
    ).toBeInTheDocument()
  })
})
