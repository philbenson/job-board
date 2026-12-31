import { render, screen } from '@testing-library/react'
import { afterAll, expect, it, vi } from 'vitest'
import { EVERY_LEAD, type ListedLead } from '../../api/leads.ts'
import { listedLeadWith } from '../../test/listedLeads.ts'
import { dayText } from '../wording/dayText.ts'
import { LeadList } from './LeadList.tsx'

// The zone is read once, as the modules load. Noon in UTC is already the next day there.
vi.hoisted(() => {
  vi.stubEnv('TZ', 'Pacific/Kiritimati')
})

vi.mock('@clerk/react', () => ({ useAuth: () => ({}) }))

afterAll(() => {
  vi.unstubAllEnvs()
})

const DAYS = { published_at: '2026-12-10T12:00:00Z', closed_at: '2026-12-18T12:00:00Z' }

function show(lead: Partial<ListedLead>) {
  render(
    <LeadList
      leads={[listedLeadWith({ ...DAYS, ...lead })]}
      isGone={() => false}
      query={{ ...EVERY_LEAD, closed: true }}
      beside={() => ({ onOpen: () => () => {}, onUnsent: () => () => {}, onWritten: () => {} })}
    >
      {() => null}
    </LeadList>,
  )
}

it('shows the days that the person gave of a job that they added', () => {
  show({ source: 'own' })

  expect(screen.getByText(`Published ${dayText('2026-12-10')}`)).toBeVisible()
  expect(screen.getByText(`You closed this job on ${dayText('2026-12-18')}`)).toBeVisible()
})

it('shows today for a job that the person closed today', () => {
  show({ source: 'own', closed_at: '2026-12-18T10:30:00Z' })

  expect(screen.getByText(`You closed this job on ${dayText('2026-12-19')}`)).toBeVisible()
})

it('shows the day it was here when a board published a job and closed it', () => {
  show({ source: 'greenhouse' })

  expect(screen.getByText(`Published ${dayText('2026-12-11')}`)).toBeVisible()
  expect(
    screen.getByText(`No longer listed on its board since ${dayText('2026-12-19')}`),
  ).toBeVisible()
})
