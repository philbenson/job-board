import { render, screen, within } from '@testing-library/react'
import type { FunctionComponent, ReactNode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { never } from '../../test/requests.ts'
import { Account } from './Account.tsx'

vi.mock('@clerk/react', () => ({
  ClerkLoading: () => null,
  ClerkFailed: () => null,
  Show: (props: { when: string; children: ReactNode }) =>
    props.when === 'signed-in' ? props.children : null,
  SignInButton: (props: { children: ReactNode }) => props.children,
  UserButton: () => <button type="button" aria-label="Open user menu" />,
  useAuth: () => ({ getToken }),
}))

const getToken = vi.hoisted(() => () => new Promise<string | null>(() => {}))

// Each panel is the real one, but for the one a test has throw as it draws.
const { broken, breakable } = vi.hoisted(() => {
  const broken = { panel: '' }
  return {
    broken,
    breakable: (name: string, module: object) => {
      const Real = (module as Record<string, FunctionComponent>)[name]
      if (Real === undefined) {
        throw new Error(`no component ${name} in its module`)
      }
      return {
        ...module,
        [name]: (props: object) => {
          if (broken.panel === name) {
            throw new Error(`${name} broke`)
          }
          return <Real {...props} />
        },
      }
    },
  }
})

vi.mock('./AccountPanel.tsx', async (real) => breakable('AccountPanel', await real()))
vi.mock('../modelKey/ModelKeyPanel.tsx', async (real) => breakable('ModelKeyPanel', await real()))
vi.mock('../modelKey/UsagePanel.tsx', async (real) => breakable('UsagePanel', await real()))
vi.mock('../resume/ResumePanel.tsx', async (real) => breakable('ResumePanel', await real()))
vi.mock('../interview/InterviewPanel.tsx', async (real) => breakable('InterviewPanel', await real()))
vi.mock('../profile/ProfilePanel.tsx', async (real) => breakable('ProfilePanel', await real()))
vi.mock('../leads/LeadWeightsPanel.tsx', async (real) => breakable('LeadWeightsPanel', await real()))
vi.mock('../leads/LeadsPanel.tsx', async (real) => breakable('LeadsPanel', await real()))
vi.mock('../questions/QuestionPanel.tsx', async (real) => breakable('QuestionPanel', await real()))
vi.mock('../marks/MarksPanel.tsx', async (real) => breakable('MarksPanel', await real()))
vi.mock('../links/LinksPanel.tsx', async (real) => breakable('LinksPanel', await real()))
vi.mock('../ownJobs/OwnJobsPanel.tsx', async (real) => breakable('OwnJobsPanel', await real()))
vi.mock('../filters/FilteredOutPanel.tsx', async (real) => breakable('FilteredOutPanel', await real()))
vi.mock('./DeleteMyDataPanel.tsx', async (real) => breakable('DeleteMyDataPanel', await real()))

const STOPPED = 'This part of the page stopped working. Reload the page to try again.'

function headings(): (string | null)[] {
  return screen.getAllByRole('heading', { level: 2 }).map((heading) => heading.textContent)
}

describe('a panel that throws as it is drawn', () => {
  beforeEach(() => {
    vi.stubGlobal(
      'fetch',
      vi.fn(never),
    )
    // React writes each error that a boundary caught.
    vi.spyOn(console, 'error').mockImplementation(() => {})
  })

  afterEach(() => {
    broken.panel = ''
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it.each([
    ['ModelKeyPanel', ['Model key']],
    ['UsagePanel', ['What your key was used for']],
    ['ResumePanel', ['Resume']],
    ['InterviewPanel', ['Interview']],
    ['ProfilePanel', ['Your profile']],
    ['LeadWeightsPanel', ['How your leads are ranked']],
    ['LeadsPanel', ['Your leads']],
    ['QuestionPanel', ['Ask about your leads']],
    ['MarksPanel', ['Jobs you applied to', 'Jobs you passed on']],
    ['LinksPanel', ['Add a job by its link']],
    ['OwnJobsPanel', ['Jobs you added']],
    ['FilteredOutPanel', ['Filtered out']],
    ['DeleteMyDataPanel', ['Delete my data']],
  ])('keeps its heading, says so there, and leaves the rest of the page: %s', (panel, itsOwn) => {
    const { unmount } = render(<Account />)
    const whole = headings()
    unmount()
    broken.panel = panel

    render(<Account />)

    expect(headings()).toEqual(whole)
    expect(screen.getAllByText(STOPPED)).toHaveLength(itsOwn.length)
    const parts = screen.getByRole('navigation', { name: 'On this page' })
    for (const name of itsOwn) {
      expect(within(screen.getByRole('region', { name })).getByRole('alert')).toHaveTextContent(
        STOPPED,
      )
      const heading = screen.getByRole('heading', { level: 2, name })
      expect(heading).toHaveAttribute('tabindex', '-1')
      expect(within(parts).getByRole('link', { name })).toHaveAttribute('href', `#${heading.id}`)
    }
    expect(screen.getByRole('button', { name: 'Open user menu' })).toBeInTheDocument()
  })

  it('leaves every panel when the line on the sign-in is what throws', () => {
    const { unmount } = render(<Account />)
    const whole = headings()
    unmount()
    broken.panel = 'AccountPanel'

    render(<Account />)

    expect(headings()).toEqual(whole)
    expect(screen.getByText(STOPPED)).toBeInTheDocument()
  })
})
