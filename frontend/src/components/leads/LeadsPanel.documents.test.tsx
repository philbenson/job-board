import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { DocumentToWrite, JobDocument } from '../../api/jobDocuments.ts'
import { leadsBody, listedLeadWith } from '../../test/listedLeads.ts'
import { stubFetch } from '../../test/requests.ts'
import { signedIn } from '../../test/signedIn.ts'
import { LeadsPanel } from './LeadsPanel.tsx'

vi.mock('@clerk/react', () => ({ useAuth: () => ({ getToken: signedIn }) }))

const ON_HARBOUR = 'on Harbour Engineer, Ottermere Example, Remote'
const NEW = `a new document ${ON_HARBOUR}`

/** One lead and the documents beside it, kept as they are sent. */
function service() {
  let kept: JobDocument[] = []
  let lists = 0
  stubFetch((url, init) => {
    if (url.endsWith('/documents')) {
      if (init?.method !== 'POST') {
        return Promise.resolve(Response.json(kept))
      }
      const document = { id: 12, ...(JSON.parse(String(init.body)) as DocumentToWrite) }
      kept = [document]
      return Promise.resolve(Response.json(document, { status: 201 }))
    }
    if (init?.method === 'DELETE') {
      kept = []
      return Promise.resolve(new Response(null, { status: 204 }))
    }
    lists += 1
    const lead = listedLeadWith({
      posting_id: 7,
      title: 'Harbour Engineer',
      keeps_documents: kept.length > 0,
    })
    return Promise.resolve(Response.json(leadsBody([lead])))
  })
  return { lists: () => lists }
}

let user: ReturnType<typeof userEvent.setup>
const press = (name: string) => user.click(screen.getByRole('button', { name }))
const panelLine = (role: 'status' | 'alert') => screen.getAllByRole(role)[0]

beforeEach(() => {
  user = userEvent.setup()
})

afterEach(() => {
  vi.unstubAllGlobals()
})

it('adds a document beside a lead and removes it, and the row offers what there is to do then', async () => {
  service()
  render(<LeadsPanel />)
  await user.click(await screen.findByRole('button', { name: `Add a document ${ON_HARBOUR}` }))
  const form = within(await screen.findByRole('form', { name: /^A new document/ }))
  await user.selectOptions(form.getByLabelText('Kind'), 'Cover letter')
  await user.type(form.getByLabelText('Title'), 'Letter')
  await user.type(form.getByLabelText('Text'), 'Dear crew,')
  await press(`Save: ${NEW}`)

  expect(await screen.findByRole('heading', { name: 'Letter' })).toBeVisible()
  expect(panelLine('status')).toHaveTextContent('Document added')
  await press(`Close your documents ${ON_HARBOUR}`)
  await press(`Show your documents ${ON_HARBOUR}`)

  await user.click(await screen.findByRole('button', { name: 'Remove Letter' }))
  await press('Remove it: Letter')
  expect(await screen.findByText('You keep no document beside this job any more.')).toBeVisible()
  await press(`Close your documents ${ON_HARBOUR}`)
  expect(screen.getByRole('button', { name: `Add a document ${ON_HARBOUR}` })).toBeVisible()
})

it('does not search or mark the job while words of a document are not saved', async () => {
  const { lists } = service()
  render(<LeadsPanel />)
  await user.click(await screen.findByRole('button', { name: `Add a document ${ON_HARBOUR}` }))
  await user.type(await screen.findByLabelText('Title'), 'Letter')
  await press('Find leads')

  expect(panelLine('alert')).toHaveTextContent(
    'What you typed beside Harbour Engineer, Ottermere Example, Remote is not saved. Save it or cancel it first.',
  )
  await user.click(screen.getByRole('button', { name: /^I applied to Harbour/ }))
  expect(
    screen.getByText(
      'What you typed beside this job is not saved. Save it, cancel it or take it out first.',
    ),
  ).toBeVisible()
  expect(lists()).toBe(1)
  expect(screen.getByLabelText('Title')).toHaveValue('Letter')
})
