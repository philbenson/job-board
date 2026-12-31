import { fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Mark } from '../../api/marks.ts'
import { leadWith, markWith, NEWER, NO_RATING, updateWith } from '../../test/markAnswers.ts'
import { comeBack, marksService as service, settle } from '../../test/marksService.ts'
import { dayText } from '../wording/dayText.ts'
import { MarksPanel } from './MarksPanel.tsx'

const clerk = vi.hoisted(() => ({
  getToken: vi.fn<() => Promise<string | null>>(),
}))

vi.mock('@clerk/react', () => ({
  useAuth: () => ({ isLoaded: true, isSignedIn: true, getToken: clerk.getToken }),
}))

type Service = ReturnType<typeof service>

function job(posting_id: number): Mark {
  return markWith({ lead: leadWith({ posting_id, title: `Job ${posting_id}` }) })
}

function numbered(count: number): Mark[] {
  return Array.from({ length: count }, (_, place) => job(place + 1))
}

function titles(): (string | null)[] {
  return screen.queryAllByRole('heading', { level: 3 }).map((title) => title.textContent)
}

function undoOf(title: string): HTMLElement {
  return screen.getByRole('button', {
    name: `Undo the mark on ${title}, Ottermere Example, Remote`,
  })
}

function titleOf(title: string): HTMLElement {
  return screen.getByRole('heading', { level: 3, name: title })
}

beforeEach(() => {
  clerk.getToken.mockReset()
  clerk.getToken.mockResolvedValue('header.payload.signature')
})

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('MarksPanel', () => {
  it.each([
    ['applied', 'Jobs you applied to', 'Loading the jobs you applied to…', 'A lead you say you applied to moves here.'],
    ['passed', 'Jobs you passed on', 'Loading the jobs you passed on…', 'A lead you pass on moves here.'],
  ] as const)('says it is loading the jobs %s, then that there are none', async (kind, heading, loading, none) => {
    const { asked } = service([])

    render(<MarksPanel kind={kind} />)

    expect(screen.getByRole('heading', { level: 2, name: heading })).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent(loading)
    expect(await screen.findByText(`None yet. ${none}`)).toBeInTheDocument()
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
    expect(asked).toEqual([`GET ?kind=${kind}&offset=0`])
  })

  it('shows a job with its lead as it stood, when it was marked, why, and that it has closed', async () => {
    const marked_at = '2026-11-07T12:00:00Z'
    service([
      markWith({
        kind: 'passed',
        reason: 'Too junior.',
        still_open: false,
        marked_at,
        lead: leadWith({ title: 'Harbour Engineer', rank: 74 }),
      }),
    ])

    render(<MarksPanel kind="passed" />)

    const list = await screen.findByRole('list', { name: 'Jobs you passed on, newest first' })
    expect(within(list).getByRole('link', { name: 'Harbour Engineer' })).toHaveAttribute(
      'href',
      'https://boards.example.com/jobs/7',
    )
    const day = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(
      new Date(marked_at),
    )
    expect(list).toHaveTextContent('Ottermere Example · Remote')
    expect(list).toHaveTextContent(`Marked ${day} · No longer listed on its board`)
    expect(list).toHaveTextContent('Your reason: Too junior.')
    expect(within(list).getByText('Overall 74 out of 100')).toBeInTheDocument()
    expect(within(list).getByText('Eight years of Go')).toBeInTheDocument()
  })

  it.each([
    ['applied', 'Applied', 'Jobs you applied to, newest first'],
    ['passed', 'Passed on', 'Jobs you passed on, newest first'],
  ] as const)('shows the day a job was %s, where the person gave one, in place of the day of the mark', async (kind, said, name) => {
    service([markWith({ kind, marked_at: '2026-11-07T12:00:00Z', happened_on: '2026-11-02' })])

    render(<MarksPanel kind={kind} />)

    const list = await screen.findByRole('list', { name })
    expect(within(list).getByText(`${said} ${dayText('2026-11-02')}`)).toBeInTheDocument()
    expect(list).not.toHaveTextContent('Marked')
  })

  it('says of a job that the person added that they closed it, since no board lists it', async () => {
    service([markWith({ lead: leadWith({ source: 'own' }), still_open: false })])

    render(<MarksPanel kind="applied" />)

    const list = await screen.findByRole('list', { name: /^Jobs you applied to/ })
    expect(list).toHaveTextContent('· You closed this job')
    expect(list).not.toHaveTextContent('No longer listed')
  })

  it('says what the person thinks of a job now, beside what they thought when they marked it', async () => {
    service([
      markWith({
        lead: leadWith({ own_fit: 2 }),
        own_fit: 4,
        still_weighing: 'The commute.',
        noted: true,
        keeps_documents: true,
      }),
    ])

    render(<MarksPanel kind="applied" />)

    expect(await screen.findByText('Still weighing: The commute.')).toBeVisible()
    expect(screen.getByRole('button', { name: /^Show your note/ })).toBeVisible()
    expect(screen.getByRole('button', { name: /^Show your documents/ })).toBeVisible()
    expect(screen.getByText('Your fit 4 out of 5')).toBeVisible()
    expect(screen.getByText('Your fit 2 out of 5').closest('details')).not.toBeNull()
  })

  it('never says how a job was rated that had no rating when it was marked', async () => {
    service([
      markWith({ lead: leadWith({ posting_id: 1, title: 'Rated' }) }),
      markWith({ lead: leadWith({ posting_id: 2, title: 'Unrated', ...NO_RATING }) }),
    ])

    render(<MarksPanel kind="applied" />)

    const place = 'Ottermere Example, Remote'
    await screen.findByText('This job has no rating.')
    const summaries = Array.from(document.querySelectorAll('summary'), (one) => one.textContent)
    expect(summaries).toContain(`How it was rated for Rated, ${place}`)
    expect(summaries).toContain(`Details of Unrated, ${place}`)
    expect(summaries).not.toContain(`How it was rated for Unrated, ${place}`)
  })

  it('says nothing of a reason or a closing there is none of', async () => {
    service([markWith()])

    render(<MarksPanel kind="applied" />)

    await screen.findByRole('link', { name: 'Harbour Engineer' })
    expect(screen.queryByText(/Your reason/)).not.toBeInTheDocument()
    expect(screen.queryByText(/No longer listed/)).not.toBeInTheDocument()
  })

  it("credits a job board's feed that asks for it", async () => {
    service([markWith({ lead: leadWith({ source: 'jobicy' }) })])

    render(<MarksPanel kind="applied" />)

    expect(await screen.findByRole('link', { name: 'Jobicy' })).toBeInTheDocument()
  })

  it('takes a mark back, says so, tells the page, and puts focus on the title of the next job', async () => {
    const user = userEvent.setup()
    const onUndone = vi.fn()
    const { asked } = service(numbered(2))
    render(<MarksPanel kind="applied" onUndone={onUndone} onAsk={() => {}} />)
    await screen.findByText('Showing 2 of 2.')

    await user.click(undoOf('Job 1'))
    await settle()

    expect(asked[1]).toBe('DELETE /1')
    expect(titles()).toEqual(['Job 2'])
    expect(screen.getByRole('status')).toHaveTextContent(/^Undone$/)
    expect(screen.getByText('Showing 1 of 1.')).toBeInTheDocument()
    expect(titleOf('Job 2')).toHaveFocus()
    expect(onUndone).toHaveBeenCalledTimes(1)
  })

  it.each([
    ['pressed twice', '{Enter}', '{Enter}'],
    ['held down', '{Enter>}', '{Enter>6/}'],
  ])('takes back one mark and no other when Enter is %s on Undo', async (_how, first, then) => {
    const user = userEvent.setup()
    const { asked } = service(numbered(2))
    render(<MarksPanel kind="applied" />)
    await screen.findByText('Showing 2 of 2.')
    undoOf('Job 1').focus()

    await user.keyboard(first)
    await settle()
    await user.keyboard(then)
    await settle()

    expect(asked.filter((request) => request.startsWith('DELETE'))).toEqual(['DELETE /1'])
    expect(titles()).toEqual(['Job 2'])
  })

  it('puts focus on the job before when the last is undone, then on the heading when none is left', async () => {
    const user = userEvent.setup()
    service(numbered(2))
    render(<MarksPanel kind="applied" />)
    await screen.findByText('Showing 2 of 2.')

    await user.click(undoOf('Job 2'))
    await settle()
    expect(titleOf('Job 1')).toHaveFocus()

    await user.click(undoOf('Job 1'))
    await settle()
    expect(screen.getByRole('heading', { level: 2 })).toHaveFocus()
    expect(screen.getByText(/^None yet\./)).toBeInTheDocument()
  })

  it('leaves focus where the person has gone meanwhile', async () => {
    const user = userEvent.setup()
    const api = service(numbered(2))
    render(
      <>
        <MarksPanel kind="applied" />
        <input aria-label="elsewhere" />
      </>,
    )
    await screen.findByText('Showing 2 of 2.')
    const go = api.hold()
    await user.click(undoOf('Job 1'))
    await user.click(screen.getByLabelText('elsewhere'))

    go()
    await settle()

    expect(titles()).toEqual(['Job 2'])
    expect(screen.getByLabelText('elsewhere')).toHaveFocus()
  })

  it('says where an undone job that has closed is found', async () => {
    const user = userEvent.setup()
    service([markWith({ still_open: false, lead: leadWith({ title: 'Job 1' }) })])
    render(<MarksPanel kind="applied" />)
    await screen.findByText('Showing 1 of 1.')

    await user.click(undoOf('Job 1'))
    await settle()

    expect(screen.getByRole('status')).toHaveTextContent(
      'Undone. This job has closed, so it is back among your closed jobs, unless another board lists it.',
    )
  })

  it('holds every button while an undo runs, and sends it once', async () => {
    const user = userEvent.setup()
    const api = service(numbered(2))
    render(<MarksPanel kind="applied" />)
    await screen.findByText('Showing 2 of 2.')
    const go = api.hold()

    await user.click(undoOf('Job 1'))

    expect(screen.getByRole('status')).toHaveTextContent('Undoing…')
    expect(undoOf('Job 1')).toHaveAttribute('aria-disabled', 'true')
    expect(undoOf('Job 2')).toHaveAttribute('aria-disabled', 'true')
    await user.click(undoOf('Job 2'))
    go()
    await settle()
    expect(api.asked.filter((one) => one.startsWith('DELETE'))).toEqual(['DELETE /1'])
    expect(undoOf('Job 2')).toHaveAttribute('aria-disabled', 'false')
  })

  it('keeps a job whose undo failed, and says so beside it', async () => {
    const user = userEvent.setup()
    const onUndone = vi.fn()
    const api = service(numbered(2))
    render(<MarksPanel kind="applied" onUndone={onUndone} />)
    await screen.findByText('Showing 2 of 2.')
    api.fail()

    await user.click(undoOf('Job 2'))
    await settle()

    const item = undoOf('Job 2').closest('li')
    expect(item).toHaveTextContent('That is not undone yet. Try again.')
    expect(undoOf('Job 1').closest('li')).not.toHaveTextContent('not undone')
    expect(api.asked.slice(1)).toEqual(['DELETE /2', 'GET /api/leads/2/standing'])
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
    expect(titles()).toEqual(['Job 1', 'Job 2'])
    // It may be made yet.
    expect(onUndone).toHaveBeenCalledTimes(1)

    await user.click(undoOf('Job 2'))
    await settle()
    expect(titles()).toEqual(['Job 1'])
    expect(screen.queryByText(/not undone/)).not.toBeInTheDocument()
  })

  it('lets a job go whose undo was made but its answer lost, as after any undo', async () => {
    const user = userEvent.setup()
    const onUndone = vi.fn()
    const api = service(numbered(2))
    render(<MarksPanel kind="applied" onUndone={onUndone} />)
    await screen.findByText('Showing 2 of 2.')
    api.lose()

    await user.click(undoOf('Job 1'))
    await settle()

    expect(titles()).toEqual(['Job 2'])
    expect(screen.getByRole('status')).toHaveTextContent(/^Undone$/)
    expect(titleOf('Job 2')).toHaveFocus()
    expect(onUndone).toHaveBeenCalledTimes(1)
  })

  it('says it could not tell when how the job stands was not answered either, and then reads the whole list for more', async () => {
    const user = userEvent.setup()
    const onUndone = vi.fn()
    const api = service(numbered(4))
    render(<MarksPanel kind="applied" onUndone={onUndone} />)
    await screen.findByText('Showing 2 of 4.')
    api.lose()
    api.loseStanding()

    await user.click(undoOf('Job 1'))
    await settle()

    expect(undoOf('Job 1').closest('li')).toHaveTextContent(
      'We could not tell whether that was undone. Try again: it is safe to press twice.',
    )
    expect(undoOf('Job 1')).toHaveFocus()
    // It may be a lead again.
    expect(onUndone).toHaveBeenCalledTimes(1)

    // One marked in another tab hides from the total that the other has gone.
    api.add(job(9))
    await user.click(screen.getByRole('button', { name: /Show more/ }))
    await settle()
    expect(titles()).toEqual(['Job 9', 'Job 2', 'Job 3', 'Job 4'])
  })

  it.each([
    ['after a list without it', true],
    ['with no list loaded between', false],
  ])('says nothing of an undo of before beside a job marked again, %s', async (_, loaded) => {
    const user = userEvent.setup()
    const api = service(numbered(2))
    render(<MarksPanel kind="applied" />)
    await screen.findByText('Showing 2 of 2.')
    api.lose()
    api.loseStanding()
    await user.click(undoOf('Job 1'))
    await settle()
    expect(screen.getByText(/We could not tell/)).toBeInTheDocument()
    if (loaded) {
      comeBack()
      await settle()
      expect(titles()).toEqual(['Job 2'])
    }

    api.add({ ...job(1), marked_at: '2026-12-20T12:00:00Z' })
    comeBack()
    await settle()

    expect(titles()).toEqual(['Job 1', 'Job 2'])
    expect(screen.queryByText(/We could not tell/)).not.toBeInTheDocument()
  })

  it('says how a job is marked now, and never that it was undone, when it has another mark', async () => {
    const user = userEvent.setup()
    const onUndone = vi.fn()
    const applied = { ...job(1), updates: [updateWith()] }
    const api = service([applied, job(2)])
    render(<MarksPanel kind="applied" onUndone={onUndone} />)
    await screen.findByText('Showing 2 of 2.')
    await user.click(undoOf('Job 1'))
    // Undone and marked again in another tab.
    api.remove(1)
    api.add({ ...job(1), marked_at: '2026-12-20T12:00:00Z', reason: 'New.' })
    api.fail()

    await user.click(screen.getByRole('button', { name: /^Undo it/ }))
    await settle()

    expect(screen.getByRole('status')).toHaveTextContent(
      /^Job 1, Ottermere Example, Remote: This job has another mark now: you applied to it\.$/,
    )
    // As it is marked now, with nothing asked about the updates that went.
    expect(screen.getByText('Your reason: New.')).toBeInTheDocument()
    expect(undoOf('Job 1')).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 2 })).toHaveFocus()
    expect(onUndone).toHaveBeenCalledTimes(1)
  })

  it.each([
    ['the same kind', 'applied', 0, ['Job 1']],
    ['the other kind', 'passed', 1, []],
  ] as const)('takes nothing back when the job has a newer mark of %s, and says so', async (_, newer, told, left) => {
    const user = userEvent.setup()
    const onUndone = vi.fn()
    const onOtherKind = vi.fn()
    const api = service(numbered(1))
    render(<MarksPanel kind="applied" onUndone={onUndone} onOtherKind={onOtherKind} />)
    await screen.findByText('Showing 1 of 1.')
    // Undone and marked again in another tab.
    api.remove(1)
    api.add({ ...job(1), kind: newer, marked_at: '2026-12-20T12:00:00Z', reason: 'New.' })

    await user.click(undoOf('Job 1'))
    await settle()

    expect(screen.getByRole('status').textContent).toBe(
      `Job 1, Ottermere Example, Remote: ${NEWER[newer]}`,
    )
    // The list there is now.
    expect(titles()).toEqual(left)
    expect(screen.queryAllByText('Your reason: New.')).toHaveLength(left.length)
    expect(onUndone).toHaveBeenCalledTimes(1)
    expect(onOtherKind).toHaveBeenCalledTimes(told)
  })

  it('takes a newer mark back once the list shows it', async () => {
    const user = userEvent.setup()
    const api = service(numbered(1))
    render(<MarksPanel kind="applied" />)
    await screen.findByText('Showing 1 of 1.')
    api.remove(1)
    api.add({ ...job(1), marked_at: '2026-12-20T12:00:00Z', reason: 'New.' })
    await user.click(undoOf('Job 1'))
    expect(await screen.findByText('Your reason: New.')).toBeInTheDocument()

    await user.click(undoOf('Job 1'))
    await settle()

    expect(screen.getByRole('status')).toHaveTextContent(/^Undone$/)
    expect(titles()).toEqual([])
  })

  it.each([
    ['applied', 'Look among the jobs you applied to.', 0, ['Job 1']],
    ['passed', 'Look among the jobs you passed on.', 1, []],
  ] as const)('says where to look when the newer mark, of the kind %s, cannot be read, and has that list read again', async (newer, look, told, left) => {
    const user = userEvent.setup()
    const onUndone = vi.fn()
    const onOtherKind = vi.fn()
    const api = service(numbered(1))
    render(<MarksPanel kind="applied" onUndone={onUndone} onOtherKind={onOtherKind} />)
    await screen.findByText('Showing 1 of 1.')
    api.remove(1)
    api.add({ ...job(1), kind: newer, marked_at: '2026-12-20T12:00:00Z', reason: 'New.' })
    api.loseStanding()

    await user.click(undoOf('Job 1'))
    await settle()

    expect(screen.getByRole('status').textContent).toBe(
      `Job 1, Ottermere Example, Remote: ${NEWER[newer]} ${look}`,
    )
    expect(titles()).toEqual(left)
    expect(screen.queryAllByText('Your reason: New.')).toHaveLength(left.length)
    expect(onUndone).toHaveBeenCalledTimes(1)
    expect(onOtherKind).toHaveBeenCalledTimes(told)
  })

  it('says beside the job to sign in again when the session has ended, and asks nothing after', async () => {
    const user = userEvent.setup()
    const api = service(numbered(1))
    render(<MarksPanel kind="applied" />)
    await screen.findByText('Showing 1 of 1.')
    api.refuse(401, { detail: 'sign-in required' })

    await user.click(undoOf('Job 1'))
    await settle()

    expect(undoOf('Job 1').closest('li')).toHaveTextContent(
      'The service did not accept your sign-in. Sign in again.',
    )
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
    expect(api.asked.slice(1)).toEqual(['DELETE /1'])
  })

  it('still says an undo is not known to be made while the job keeps that mark', async () => {
    const user = userEvent.setup()
    const api = service(numbered(2))
    render(<MarksPanel kind="applied" />)
    await screen.findByText('Showing 2 of 2.')
    api.fail()
    api.loseStanding()
    await user.click(undoOf('Job 1'))
    await settle()

    comeBack()
    await settle()

    expect(undoOf('Job 1').closest('li')).toHaveTextContent('We could not tell')
  })

  it('no longer asks about the updates that would go once the job was marked anew', async () => {
    const user = userEvent.setup()
    const applied = { ...job(1), updates: [updateWith()] }
    const api = service([applied, job(2)])
    render(<MarksPanel kind="applied" />)
    await screen.findByText('Showing 2 of 2.')
    await user.click(undoOf('Job 1'))
    expect(screen.queryByRole('button', { name: /Undo the mark on Job 1/ })).not.toBeInTheDocument()

    api.remove(1)
    api.add({ ...applied, marked_at: '2026-12-20T12:00:00Z' })
    comeBack()
    await settle()

    expect(undoOf('Job 1')).toBeInTheDocument()
  })

  it('never shows a list asked for before an undo, which still holds the job', async () => {
    const user = userEvent.setup()
    const api = service(numbered(2))
    render(<MarksPanel kind="applied" />)
    await screen.findByText('Showing 2 of 2.')
    const go = api.hold()
    comeBack()
    await settle()

    await user.click(undoOf('Job 1'))
    await settle()
    go()
    await settle()

    expect(titles()).toEqual(['Job 2'])
  })

  it('shows more when asked, keeping what is shown, and puts focus on the count once all are', async () => {
    const user = userEvent.setup()
    const { asked } = service(numbered(5))
    render(<MarksPanel kind="applied" />)
    await screen.findByText('Showing 2 of 5.')
    const more = () => screen.getByRole('button', { name: 'Show more of the jobs you applied to' })

    await user.click(more())
    await settle()
    expect(titles()).toEqual(['Job 1', 'Job 2', 'Job 3', 'Job 4'])
    expect(more()).toHaveFocus()
    expect(screen.getByRole('status')).toHaveTextContent(/^Showing 4 of 5$/)

    await user.click(more())
    await settle()
    expect(titles()).toHaveLength(5)
    expect(screen.queryByRole('button', { name: /Show more/ })).not.toBeInTheDocument()
    // Focus on the count reads it out, so the status line need not.
    expect(screen.getByText('Showing 5 of 5.')).toHaveFocus()
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
    expect(asked).toEqual([0, 2, 4].map((offset) => `GET ?kind=applied&offset=${offset}`))
  })

  it('says how many it shows once all are, to a person who has left the button since', async () => {
    const user = userEvent.setup()
    service(numbered(4))
    render(<MarksPanel kind="applied" />)
    await screen.findByText('Showing 2 of 4.')

    // Safari gives no focus to a button that is pressed.
    fireEvent.click(screen.getByRole('button', { name: /Show more/ }))
    await settle()

    expect(screen.getByRole('status')).toHaveTextContent(/^Showing 4 of 4$/)
    expect(document.body).toHaveFocus()

    await user.click(undoOf('Job 1'))
    await settle()
    expect(screen.getByRole('status')).not.toHaveTextContent('Showing')
  })

  it('misses none, and shows each once, when one joined the list and another left it between two pages', async () => {
    const user = userEvent.setup()
    const api = service(numbered(4))
    render(<MarksPanel kind="applied" />)
    await screen.findByText('Showing 2 of 4.')
    api.add(job(9))
    api.remove(4)

    await user.click(screen.getByRole('button', { name: /Show more/ }))
    await settle()

    expect(titles()).toEqual(['Job 9', 'Job 1', 'Job 2', 'Job 3'])
    expect(screen.getByText('Showing 4 of 4.')).toBeInTheDocument()
  })

  it.each([
    ['grew', (api: Service) => api.add(job(9)), ['Job 9', 'Job 1', 'Job 2', 'Job 3'], 'Showing 4 of 5.'],
    ['shrank', (api: Service) => api.remove(1), ['Job 2', 'Job 3', 'Job 4'], 'Showing 3 of 3.'],
  ] as const)('reads the list from its start when it %s before the next page', async (_, change, jobs, count) => {
    const user = userEvent.setup()
    const api = service(numbered(4))
    render(<MarksPanel kind="applied" />)
    await screen.findByText('Showing 2 of 4.')
    change(api)

    await user.click(screen.getByRole('button', { name: /Show more/ }))
    await settle()

    expect(titles()).toEqual(jobs)
    expect(screen.getByText(count)).toBeInTheDocument()
  })

  it.each([
    ['failed', (api: Service): void => api.fail()],
    ['is still out', (api: Service): void => void api.hold()],
  ] as const)('shows what a refresh that %s would have, when more are asked for', async (_, spoil) => {
    const user = userEvent.setup()
    const api = service(numbered(4))
    render(<MarksPanel kind="applied" />)
    await screen.findByText('Showing 2 of 4.')
    // The same total, so only the refresh says the list is another.
    api.add(job(9))
    api.remove(4)
    spoil(api)
    comeBack()
    await settle()

    await user.click(screen.getByRole('button', { name: /Show more/ }))
    await settle()

    expect(titles()).toEqual(['Job 9', 'Job 1', 'Job 2', 'Job 3'])
    expect(screen.getByText('Showing 4 of 4.')).toHaveFocus()
    expect(screen.getByRole('alert')).toBeEmptyDOMElement()
  })

  it('says more could not be loaded when the list read for it fails, and reads it whole again', async () => {
    const user = userEvent.setup()
    const api = service(numbered(4))
    render(<MarksPanel kind="applied" />)
    await screen.findByText('Showing 2 of 4.')
    api.add(job(9))
    api.remove(4)
    api.fail()
    comeBack()
    await settle()
    api.fail()

    await user.click(screen.getByRole('button', { name: /Show more/ }))
    await settle()
    expect(screen.getByRole('alert')).toHaveTextContent('Could not load more. Try again.')
    expect(titles()).toEqual(['Job 1', 'Job 2'])

    await user.click(screen.getByRole('button', { name: /Show more/ }))
    await settle()
    expect(titles()).toEqual(['Job 9', 'Job 1', 'Job 2', 'Job 3'])
  })

  it('moves focus to the heading when a job undone elsewhere leaves with it', async () => {
    const api = service(numbered(2))
    render(<MarksPanel kind="applied" />)
    await screen.findByText('Showing 2 of 2.')
    undoOf('Job 1').focus()
    api.remove(1)

    comeBack()
    await settle()

    expect(titles()).toEqual(['Job 2'])
    expect(screen.getByRole('heading', { level: 2 })).toHaveFocus()
  })

  it('reads as many pages again as are shown when the page changes or comes back into view', async () => {
    const user = userEvent.setup()
    const api = service(numbered(5))
    const { rerender } = render(<MarksPanel kind="applied" changes={0} />)
    await screen.findByText('Showing 2 of 5.')
    await user.click(screen.getByRole('button', { name: /Show more/ }))
    await settle()
    api.add(markWith({ lead: leadWith({ posting_id: 9, title: 'Job 9' }) }))

    rerender(<MarksPanel kind="applied" changes={1} />)
    expect(screen.getByRole('status')).toHaveTextContent('Showing 4 of 5')
    await settle()
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
    expect(titles()).toEqual(['Job 9', 'Job 1', 'Job 2', 'Job 3'])

    api.add(markWith({ lead: leadWith({ posting_id: 10, title: 'Job 10' }) }))
    comeBack()
    await settle()
    expect(titles()).toEqual(['Job 10', 'Job 9', 'Job 1', 'Job 2'])
  })

  it('keeps what is shown when the next page fails, says so there, and tries it again', async () => {
    const user = userEvent.setup()
    const api = service(numbered(3))
    render(<MarksPanel kind="applied" />)
    await screen.findByText('Showing 2 of 3.')
    api.fail()

    await user.click(screen.getByRole('button', { name: /Show more/ }))
    await settle()
    expect(screen.getByRole('alert')).toHaveTextContent('Could not load more. Try again.')
    expect(titles()).toHaveLength(2)
    expect(screen.queryByRole('button', { name: /Retry/ })).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /Show more/ }))
    await settle()
    expect(titles()).toHaveLength(3)
    expect(screen.queryByText(/Could not load more/)).not.toBeInTheDocument()
  })

  it('says it could not load, and loads on Retry, with focus on the heading', async () => {
    const user = userEvent.setup()
    const api = service([{ ...job(1), kind: 'passed' }])
    api.fail()
    render(<MarksPanel kind="passed" />)
    expect(await screen.findByText('Could not load the jobs you passed on.')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Retry the jobs you passed on' }))
    await settle()

    expect(titles()).toEqual(['Job 1'])
    expect(screen.getByRole('alert')).toBeEmptyDOMElement()
    expect(screen.queryByRole('button', { name: /Retry/ })).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 2 })).toHaveFocus()
  })

  it('keeps the list when a refresh fails, and says so', async () => {
    const api = service(numbered(1))
    render(<MarksPanel kind="applied" />)
    await screen.findByText('Showing 1 of 1.')
    api.fail()

    comeBack()
    await settle()

    expect(titles()).toEqual(['Job 1'])
    expect(screen.getByRole('alert')).toHaveTextContent(
      'Could not refresh the jobs you applied to.',
    )
  })
})
