import { act, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { FilteredPosting, FilteredPostings, FilterPreview } from '../../api/filters.ts'
import { announces } from '../../test/announcing.ts'
import { asksBeforeLeaving } from '../../test/leaving.ts'
import { never } from '../../test/requests.ts'
import { FilteredOutPanel } from './FilteredOutPanel.tsx'

const clerk = vi.hoisted(() => ({
  getToken: vi.fn<() => Promise<string | null>>(),
}))

vi.mock('@clerk/react', () => ({
  useAuth: () => ({ isLoaded: true, isSignedIn: true, getToken: clerk.getToken }),
}))

const WORDS = 'GET /api/filters/words'
const SAVE = 'PUT /api/filters/words'
const CHECK = 'POST /api/filters/words/preview'
const DROPPED = 'GET /api/filters/dropped'

const NO_WORDS_LOADED = 'Could not load your words.'
const SAVED =
  'Saved. Your list applies from the next scoring run. A posting you let back is rated in its turn, newest first.'
const NOT_SAVED = 'Could not save your words; your changes are still here'
const KEPT_YOURS =
  'Your words were changed elsewhere while you were editing them. Save keeps your version; reloading the page shows the other one, and loses anything not yet saved on the page.'
const SAVE_UNSURE =
  'Could not tell whether that was saved. Your changes are still here: save them again.'
const NOT_CHECKED = 'Could not check your words; your changes are still here'
const CHECKS_BUSY =
  'A check is already running. Try again in a moment; your changes are still here.'
const NO_CHANGE = 'This list would change nothing among the open postings not yet rated.'
const LOADING_DROPPED = 'Loading the postings filtered out…'
const DROPPED_NOT_LOADED = 'Could not load the postings filtered out.'
const DROPPED_NOT_REFRESHED = 'Could not refresh the postings filtered out.'
const NONE_DROPPED = 'No open posting is filtered out.'

const SALES = {
  posting_id: 7,
  title: 'Sales Engineer',
  company: 'Example Co',
  url: 'https://boards.example.com/jobs/7',
  source: 'greenhouse',
  kind: 'word',
  word: 'sales',
} satisfies FilteredPosting

const RUBY = {
  posting_id: 8,
  title: 'Ruby Engineer',
  company: 'example-board',
  url: 'https://boards.example.com/jobs/8',
  source: 'lever',
  kind: 'language',
  word: 'Ruby',
} satisfies FilteredPosting

const JUNIOR = {
  posting_id: 9,
  title: 'Junior Engineer',
  company: 'Example Works',
  url: 'https://boards.example.com/jobs/9',
  source: 'ashby',
  kind: 'level',
  word: 'junior',
} satisfies FilteredPosting

const NOTHING: FilteredPostings = { postings: [], total: 0 }

function answer(status: number, body: unknown): Promise<Response> {
  return Promise.resolve(
    new Response(JSON.stringify(body), {
      status,
      headers: { 'Content-Type': 'application/json' },
    }),
  )
}

const list = (...words: string[]) => answer(200, { words })
const postings = (...shown: FilteredPosting[]) =>
  answer(200, { postings: shown, total: shown.length } satisfies FilteredPostings)
const preview = (drops: FilteredPostings, lets_back: FilteredPostings) =>
  answer(200, { drops, lets_back } satisfies FilterPreview)
const down = () => answer(503, { detail: 'down' })

// A reply the test sends when it chooses.
function laterAnswer(): {
  reply: Promise<Response>
  send: (response: Promise<Response>) => void
} {
  let send: (response: Promise<Response>) => void = () => {}
  const reply = new Promise<Response>((resolve) => {
    send = resolve
  })
  return { reply, send }
}

// Each route answers its requests with its next reply in turn, then never.
function service(replies: Record<string, Array<() => Promise<Response>>>) {
  const fetchMock = vi.fn((url: string, init?: RequestInit) => {
    const reply = replies[`${init?.method ?? 'GET'} ${url}`]?.shift()
    return (reply ?? never)()
  })
  vi.stubGlobal('fetch', fetchMock)
  return {
    sent: (route: string): unknown[] =>
      fetchMock.mock.calls
        .filter(([url, init]) => `${init?.method ?? 'GET'} ${url}` === route)
        .map(([, init]) =>
          typeof init?.body === 'string' ? (JSON.parse(init.body) as unknown) : undefined,
        ),
  }
}

function showPage(state: DocumentVisibilityState): void {
  vi.spyOn(document, 'visibilityState', 'get').mockReturnValue(state)
  act(() => {
    document.dispatchEvent(new Event('visibilitychange'))
  })
}

// Lets settled requests reach the component before the page is read.
async function settle(): Promise<void> {
  await act(() => new Promise((resolve) => setTimeout(resolve, 0)))
}

const wordsPart = () => screen.getByRole('region', { name: 'Words that rule a title out' })
const droppedPart = () => screen.getByRole('region', { name: 'Postings filtered out' })

function wordsShown(): string[] {
  const shown = within(wordsPart()).queryByRole('list', { name: 'Your words' })
  return shown === null
    ? []
    : within(shown)
        .getAllByRole('button')
        .map((button) => (button.getAttribute('aria-label') ?? '').replace('Remove ', ''))
}

function itemsIn(name: string): string[] {
  return within(screen.getByRole('list', { name }))
    .getAllByRole('listitem')
    .map((item) => item.textContent ?? '')
}

async function opened(): Promise<ReturnType<typeof userEvent.setup>> {
  const user = userEvent.setup()
  render(<FilteredOutPanel />)
  await settle()
  return user
}

async function add(user: ReturnType<typeof userEvent.setup>, word: string): Promise<void> {
  await user.type(screen.getByLabelText('Add a word or phrase'), word)
  await user.click(screen.getByRole('button', { name: 'Add word' }))
}

const check = () => screen.getByRole('button', { name: 'Check words' })
const save = () => screen.getByRole('button', { name: 'Save words' })

beforeEach(() => {
  clerk.getToken.mockReset()
  clerk.getToken.mockResolvedValue('header.payload.signature')
})

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('the words', () => {
  it('says it is loading, then lists the saved words', async () => {
    service({ [WORDS]: [() => list('sales', 'account executive')] })

    render(<FilteredOutPanel />)

    expect(screen.getByRole('heading', { level: 2, name: 'Filtered out' })).toBeInTheDocument()
    expect(within(wordsPart()).getByText('Loading your words…')).toBeInTheDocument()
    await settle()
    expect(wordsShown()).toEqual(['sales', 'account executive'])
    expect(screen.queryByText('Loading your words…')).not.toBeInTheDocument()
  })

  it('says a list nobody has saved is empty', async () => {
    service({ [WORDS]: [() => list()] })

    await opened()

    expect(within(wordsPart()).getByText('No words yet, so no title is ruled out by one.')).toBeVisible()
  })

  it('offers no list to change when the saved one could not be read, so none is saved over', async () => {
    service({ [WORDS]: [down] })

    await opened()

    expect(within(wordsPart()).getByRole('alert')).toHaveTextContent(NO_WORDS_LOADED)
    expect(screen.queryByLabelText('Add a word or phrase')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Save words' })).not.toBeInTheDocument()
  })

  it('shows what a change would drop and let back, saving nothing', async () => {
    const sent = service({
      [WORDS]: [() => list('ruby')],
      [CHECK]: [
        () => preview({ postings: [SALES], total: 3 }, { postings: [RUBY], total: 1 }),
      ],
    }).sent
    const user = await opened()
    await user.click(screen.getByRole('button', { name: 'Remove ruby' }))
    await add(user, 'sales')

    await user.click(check())
    await settle()

    expect(sent(CHECK)).toEqual([{ words: ['sales'] }])
    expect(sent(SAVE)).toEqual([])
    expect(
      within(wordsPart()).getByText('This list would drop 3 more postings and let 1 back.'),
    ).toHaveAttribute('role', 'status')
    expect(itemsIn('Would be dropped, newest first')).toEqual([
      'Sales EngineerExample CoThe word sales in this list',
    ])
    expect(screen.getByText('Showing 1 of 3, the newest.')).toBeVisible()
    expect(itemsIn('Would come back, newest first')).toEqual([
      'Ruby Engineerexample-boardAsks for Ruby, which is not in your skills',
    ])
  })

  it.each([
    [{ postings: [SALES], total: 1 }, NOTHING, 'This list would drop 1 more posting.'],
    [NOTHING, { postings: [SALES], total: 1 }, 'This list would let 1 posting back.'],
    [NOTHING, NOTHING, NO_CHANGE],
  ])('says in a line what a check found', async (drops, letsBack, line) => {
    service({ [WORDS]: [() => list('sales')], [CHECK]: [() => preview(drops, letsBack)] })
    const user = await opened()

    await user.click(check())
    await settle()

    expect(within(wordsPart()).getByText(line)).toBeVisible()
  })

  it('names the saved list as what dropped a posting that would come back', async () => {
    service({
      [WORDS]: [() => list('sales')],
      [CHECK]: [() => preview(NOTHING, { postings: [SALES], total: 1 })],
    })
    const user = await opened()
    await user.click(screen.getByRole('button', { name: 'Remove sales' }))

    await user.click(check())
    await settle()

    expect(itemsIn('Would come back, newest first')).toEqual([
      'Sales EngineerExample CoThe word sales in your saved list',
    ])
  })

  it('takes a check off the page once the list is changed, since it spoke of another', async () => {
    service({
      [WORDS]: [() => list('sales', 'manager')],
      [CHECK]: [() => preview({ postings: [SALES], total: 1 }, NOTHING)],
    })
    const user = await opened()
    await user.click(check())
    await settle()
    expect(screen.getByText('This list would drop 1 more posting.')).toBeVisible()

    await user.click(screen.getByRole('button', { name: 'Remove manager' }))

    expect(screen.queryByText('This list would drop 1 more posting.')).not.toBeInTheDocument()
    expect(screen.queryByRole('list', { name: 'Would be dropped, newest first' })).toBeNull()
  })

  it('saves the list whole, shows it as stored, and says when it applies', async () => {
    const sent = service({
      [WORDS]: [() => list('sales')],
      [CHECK]: [() => preview({ postings: [SALES], total: 1 }, NOTHING)],
      [SAVE]: [() => list('sales', 'Account Manager')],
    }).sent
    const user = await opened()
    await add(user, '  Account  Manager ')
    await user.click(check())
    await settle()

    await user.click(save())
    await settle()

    expect(sent(SAVE)).toEqual([{ words: ['sales', 'Account  Manager'] }])
    expect(wordsShown()).toEqual(['sales', 'Account Manager'])
    expect(within(wordsPart()).getByText(SAVED)).toBeVisible()
    expect(screen.queryByRole('list', { name: 'Would be dropped, newest first' })).toBeNull()
  })

  it.each([
    ['check', check, CHECK, 'Checking…'],
    ['save', save, SAVE, 'Saving…'],
  ])('holds the list while a %s is out, keeping focus', async (_name, button, route, line) => {
    const later = laterAnswer()
    const words = () => list('sales')
    const sent = service({ [WORDS]: [words, words], [route]: [() => later.reply] }).sent
    const user = await opened()

    await user.click(button())

    expect(within(wordsPart()).getByText(line)).toBeVisible()
    expect(button()).toHaveFocus()
    expect(button()).toHaveAttribute('aria-disabled', 'true')
    await user.click(screen.getByRole('button', { name: 'Remove sales' }))
    await user.click(check())
    await user.click(save())
    expect(wordsShown()).toEqual(['sales'])
    expect(sent(CHECK).length + sent(SAVE).length).toBe(1)

    later.send(down())
    await settle()
    expect(button()).toHaveAttribute('aria-disabled', 'false')
  })

  it.each([
    ['check', check, CHECK, NOT_CHECKED],
    ['save', save, SAVE, NOT_SAVED],
  ])('keeps an unsaved change when a %s fails, and says so', async (_name, button, route, line) => {
    service({ [WORDS]: [() => list('sales'), () => list('sales')], [route]: [down] })
    const user = await opened()
    await add(user, 'manager')

    await user.click(button())
    await settle()

    expect(within(wordsPart()).getByText(line)).toBeVisible()
    expect(wordsShown()).toEqual(['sales', 'manager'])
  })

  it('goes on with a save that had no answer once the words read are those sent', async () => {
    service({
      [WORDS]: [() => list('sales'), () => list('sales', 'manager')],
      [SAVE]: [down],
    })
    const user = await opened()
    await add(user, 'manager')

    await user.click(save())
    await settle()

    expect(within(wordsPart()).getByText(/^Saved\. /)).toBeVisible()
    expect(wordsShown()).toEqual(['sales', 'manager'])
  })

  it('says when a check is already running, keeping the change', async () => {
    const busy = { detail: 'A check is already running; try again in a moment' }
    service({ [WORDS]: [() => list('sales')], [CHECK]: [() => answer(503, busy)] })
    const user = await opened()
    await add(user, 'manager')

    await user.click(check())
    await settle()

    expect(within(wordsPart()).getByText(CHECKS_BUSY)).toBeVisible()
    expect(wordsShown()).toEqual(['sales', 'manager'])
    expect(check()).toHaveAttribute('aria-disabled', 'false')
  })

  it.each([
    ['check', check, CHECK],
    ['save', save, SAVE],
  ])("says the service's own rule when it refuses a %s, naming the entry", async (_name, button, route) => {
    const refusal = {
      detail: [
        {
          type: 'word_unreadable',
          loc: ['body', 'words', 1],
          msg: 'A word must have a letter or a number in it',
        },
      ],
    }
    service({ [WORDS]: [() => list('sales')], [route]: [() => answer(422, refusal)] })
    const user = await opened()
    await add(user, '--')

    await user.click(button())
    await settle()

    expect(
      within(wordsPart()).getByText('A word must have a letter or a number in it: --'),
    ).toBeVisible()
    expect(wordsShown()).toEqual(['sales', '--'])
  })

  it('checks and saves nothing while the box holds a word not added, and says which box', async () => {
    const sent = service({
      [WORDS]: [() => list('sales')],
      [CHECK]: [() => preview({ postings: [SALES], total: 1 }, NOTHING)],
      [SAVE]: [() => list('sales', 'marketing')],
    }).sent
    const user = await opened()
    await user.click(check())
    await settle()
    expect(screen.getByRole('heading', { name: 'Would be dropped' })).toBeVisible()
    await user.type(screen.getByLabelText('Add a word or phrase'), 'marketing')

    await user.click(save())

    const line = within(wordsPart()).getByText(
      'Nothing was saved: “Add a word or phrase” holds text that is not in your list. Press Add or clear it, then save again.',
    )
    expect(screen.queryByRole('heading', { name: 'Would be dropped' })).not.toBeInTheDocument()
    await user.click(check())
    expect(line).toHaveTextContent(
      'Nothing was checked: “Add a word or phrase” holds text that is not in your list. Press Add or clear it, then check again.',
    )
    expect(sent(CHECK)).toHaveLength(1)
    expect(sent(SAVE)).toEqual([])

    await user.click(screen.getByRole('button', { name: 'Add word' }))
    await user.click(save())
    await settle()
    expect(sent(SAVE)).toEqual([{ words: ['sales', 'marketing'] }])
    expect(line).toHaveTextContent(SAVED)
  })

  it('reads the saved list again as the page comes back into view, so a save keeps what another page added', async () => {
    const sent = service({
      [WORDS]: [() => list('sales'), () => list('sales', 'recruiter')],
      [SAVE]: [() => list('sales', 'recruiter', 'marketing')],
    }).sent
    const user = await opened()
    showPage('hidden')
    expect(sent(WORDS)).toHaveLength(1)

    showPage('visible')
    await settle()

    expect(wordsShown()).toEqual(['sales', 'recruiter'])
    await add(user, 'marketing')
    await user.click(save())
    await settle()
    expect(sent(SAVE)).toEqual([{ words: ['sales', 'recruiter', 'marketing'] }])
  })

  it('keeps an unsaved change over a list saved elsewhere, and says so until the list is the one saved', async () => {
    const sent = service({
      [WORDS]: [() => list('sales'), () => list('sales', 'recruiter')],
      [DROPPED]: [() => postings(SALES), () => postings(RUBY)],
    }).sent
    const user = await opened()
    await add(user, 'manager')

    showPage('visible')
    await settle()

    expect(wordsShown()).toEqual(['sales', 'manager'])
    expect(within(wordsPart()).getByText(KEPT_YOURS)).toBeVisible()
    expect(sent(WORDS)).toHaveLength(2)
    expect(screen.getByRole('link', { name: 'Ruby Engineer' })).toBeVisible()
    await add(user, 'director')
    expect(within(wordsPart()).getByText(`director added. ${KEPT_YOURS}`)).toBeVisible()
    await add(user, 'director')
    expect(
      within(wordsPart()).getByText(`director is already in your list. ${KEPT_YOURS}`),
    ).toBeVisible()
    await user.clear(screen.getByLabelText('Add a word or phrase'))
    await user.click(screen.getByRole('button', { name: 'Remove director' }))
    await user.click(screen.getByRole('button', { name: 'Remove manager' }))
    expect(within(wordsPart()).getByText(KEPT_YOURS)).toBeVisible()
    await add(user, 'recruiter')
    expect(within(wordsPart()).getByText('recruiter added')).toBeVisible()
    // The list is the one saved, so what is changed from here replaces nothing unseen.
    await add(user, 'director')
    expect(within(wordsPart()).getByText('director added')).toBeVisible()
  })

  it('announces a refusal for a word not added at each press, and takes it off once the box is cleared', async () => {
    service({ [WORDS]: [() => list('sales')] })
    const user = await opened()
    const box = screen.getByLabelText('Add a word or phrase')
    await user.type(box, 'manager')
    await user.click(check())
    const line = within(wordsPart()).getByText(/^Nothing was checked: “Add a word or phrase” holds/)

    await announces(line, () => user.click(check()))
    expect(line).toHaveTextContent(/^Nothing was checked:/)
    await user.clear(box)

    expect(line).toHaveTextContent(/^$/)
  })

  it('has the browser ask before the page is left with a change not saved, or a word not added', async () => {
    service({ [WORDS]: [() => list('sales')], [SAVE]: [() => list('sales', 'manager')] })
    const user = await opened()
    expect(asksBeforeLeaving()).toBe(false)

    await user.type(screen.getByLabelText('Add a word or phrase'), 'manager')
    expect(asksBeforeLeaving()).toBe(true)
    await user.click(screen.getByRole('button', { name: 'Add word' }))
    expect(asksBeforeLeaving()).toBe(true)
    await user.click(save())
    await settle()
    expect(asksBeforeLeaving()).toBe(false)

    await user.click(screen.getByRole('button', { name: 'Remove manager' }))
    expect(asksBeforeLeaving()).toBe(true)
    await add(user, 'manager')
    expect(asksBeforeLeaving()).toBe(false)
  })

  it('stops saying so once the unsaved change is saved', async () => {
    service({
      [WORDS]: [() => list('sales'), () => list('sales', 'recruiter')],
      [SAVE]: [() => list('sales', 'manager')],
    })
    const user = await opened()
    await add(user, 'manager')
    showPage('visible')
    await settle()
    await user.click(save())
    await settle()

    expect(within(wordsPart()).getByText(SAVED)).toBeVisible()
    expect(screen.queryByText(KEPT_YOURS)).not.toBeInTheDocument()
    await add(user, 'director')
    expect(within(wordsPart()).getByText('director added')).toBeVisible()
  })

  it('calls nothing unsaved when a read brings the list that the edits already made', async () => {
    service({ [WORDS]: [() => list('sales'), () => list('sales', 'manager')] })
    const user = await opened()
    await add(user, 'manager')
    expect(asksBeforeLeaving()).toBe(true)

    showPage('visible')
    await settle()

    expect(wordsShown()).toEqual(['sales', 'manager'])
    expect(within(wordsPart()).queryByText(KEPT_YOURS, { exact: false })).not.toBeInTheDocument()
    expect(asksBeforeLeaving()).toBe(false)
  })

  it('changes nothing, and says nothing, when a read on return fails or brings the list it has', async () => {
    const sent = service({
      [WORDS]: [() => list('sales'), down, () => list('sales')],
      [CHECK]: [() => preview({ postings: [SALES], total: 1 }, NOTHING)],
    }).sent
    const user = await opened()
    await user.type(screen.getByLabelText('Add a word or phrase'), 'manager{Enter}')
    await user.click(check())
    await settle()

    showPage('visible')
    await settle()
    expect(wordsShown()).toEqual(['sales', 'manager'])
    expect(within(wordsPart()).getByRole('alert')).toHaveTextContent(/^$/)
    showPage('visible')
    await settle()

    expect(sent(WORDS)).toHaveLength(3)
    expect(wordsShown()).toEqual(['sales', 'manager'])
    expect(screen.getByRole('heading', { name: 'Would be dropped' })).toBeVisible()
    expect(within(wordsPart()).getByRole('alert')).toHaveTextContent(/^$/)
    expect(screen.queryByText(KEPT_YOURS)).not.toBeInTheDocument()
  })

  it('says that a save which had no answer was made once a later read brings its list', async () => {
    service({
      [WORDS]: [() => list('sales'), down, () => list('sales', 'manager')],
      [SAVE]: [down],
    })
    const user = await opened()
    await add(user, 'manager')
    await user.click(save())
    await settle()
    expect(within(wordsPart()).getByText(SAVE_UNSURE)).toBeVisible()

    showPage('visible')
    await settle()

    expect(wordsShown()).toEqual(['sales', 'manager'])
    expect(screen.queryByText(KEPT_YOURS)).not.toBeInTheDocument()
    expect(within(wordsPart()).getByText(SAVED)).toBeVisible()
  })

  it('knows a save that had no answer for its own when a later read brings it under a new edit', async () => {
    service({
      [WORDS]: [() => list('sales'), down, () => list('sales', 'manager')],
      [SAVE]: [down],
      [CHECK]: [() => preview({ postings: [SALES], total: 1 }, NOTHING)],
    })
    const user = await opened()
    await add(user, 'manager')
    await user.click(save())
    await settle()
    await add(user, 'director')
    await user.click(check())
    await settle()
    expect(screen.getByRole('heading', { name: 'Would be dropped' })).toBeVisible()

    showPage('visible')
    await settle()

    expect(wordsShown()).toEqual(['sales', 'manager', 'director'])
    // The check compared with the list stored before.
    expect(screen.queryByRole('heading', { name: 'Would be dropped' })).not.toBeInTheDocument()
    expect(within(wordsPart()).queryByText(KEPT_YOURS, { exact: false })).not.toBeInTheDocument()
    expect(asksBeforeLeaving()).toBe(true)
  })

  it('keeps a list put back by hand when a later read brings the save it took back', async () => {
    service({
      [WORDS]: [() => list('sales'), down, () => list('sales', 'manager')],
      [SAVE]: [down],
    })
    const user = await opened()
    await add(user, 'manager')
    await user.click(save())
    await settle()
    await user.click(screen.getByRole('button', { name: 'Remove manager' }))

    showPage('visible')
    await settle()

    expect(wordsShown()).toEqual(['sales'])
    expect(asksBeforeLeaving()).toBe(true)
    expect(within(wordsPart()).queryByText(SAVED)).not.toBeInTheDocument()
  })

  it('no longer says the words were changed elsewhere once a read brings the save that had no answer', async () => {
    service({
      [WORDS]: [
        () => list('sales'),
        down,
        () => list('recruiter'),
        () => list('sales', 'manager'),
      ],
      [SAVE]: [down],
    })
    const user = await opened()
    await add(user, 'manager')
    await user.click(save())
    await settle()
    showPage('visible')
    await settle()
    await add(user, 'director')
    expect(within(wordsPart()).getByText(KEPT_YOURS, { exact: false })).toBeVisible()

    showPage('visible')
    await settle()

    expect(wordsShown()).toEqual(['sales', 'manager', 'director'])
    expect(within(wordsPart()).queryByText(KEPT_YOURS, { exact: false })).not.toBeInTheDocument()
    expect(asksBeforeLeaving()).toBe(true)
  })

  it('shows an earlier save that had no answer when a read brings it after a later one was stored', async () => {
    service({
      [WORDS]: [() => list('sales'), down, () => list('sales', 'manager')],
      [SAVE]: [down, () => list('sales', 'manager', 'director')],
    })
    const user = await opened()
    await add(user, 'manager')
    await user.click(save())
    await settle()
    await add(user, 'director')
    await user.click(save())
    await settle()
    expect(within(wordsPart()).getByText(SAVED)).toBeVisible()

    showPage('visible')
    await settle()

    expect(wordsShown()).toEqual(['sales', 'manager'])
    expect(within(wordsPart()).queryByText(SAVED)).not.toBeInTheDocument()
    expect(asksBeforeLeaving()).toBe(false)
  })

  it('shows a first list that could not be read once a read on return brings it', async () => {
    service({ [WORDS]: [down, () => list('sales')] })
    await opened()
    expect(within(wordsPart()).getByRole('alert')).toHaveTextContent(NO_WORDS_LOADED)

    showPage('visible')
    await settle()

    expect(wordsShown()).toEqual(['sales'])
    expect(within(wordsPart()).getByRole('alert')).toHaveTextContent(/^$/)
    expect(document.body).toHaveFocus()
  })

  it('says again that it could not read them when Retry fails too, then moves focus to the heading once they come', async () => {
    const retried = laterAnswer()
    const sent = service({ [WORDS]: [down, down, () => retried.reply] }).sent
    const user = await opened()
    const retry = within(wordsPart()).getByRole('button', { name: 'Retry words' })

    await user.click(retry)
    await settle()
    expect(sent(WORDS)).toHaveLength(2)
    expect(within(wordsPart()).getByRole('alert')).toHaveTextContent(NO_WORDS_LOADED)
    expect(retry).toHaveAttribute('aria-disabled', 'false')

    await user.click(retry)
    await user.click(retry)
    expect(sent(WORDS)).toHaveLength(3)
    expect(retry).toHaveFocus()
    expect(retry).toHaveAttribute('aria-disabled', 'true')
    expect(within(wordsPart()).getByText('Loading your words…')).toBeVisible()
    expect(within(wordsPart()).getByRole('alert')).toHaveTextContent(/^$/)
    retried.send(list('sales'))
    await settle()
    expect(wordsShown()).toEqual(['sales'])
    expect(screen.queryByRole('button', { name: 'Retry words' })).toBeNull()
    expect(
      screen.getByRole('heading', { level: 3, name: 'Words that rule a title out' }),
    ).toHaveFocus()
  })

  it('never shows a list read before its own save landed', async () => {
    const saving = laterAnswer()
    const late = laterAnswer()
    service({
      [WORDS]: [() => list('sales'), () => list('sales', 'recruiter'), () => late.reply],
      [SAVE]: [() => saving.reply],
    })
    const user = await opened()
    await add(user, 'manager')
    await user.click(save())
    // One read answers while the save is out, and one is still out after it.
    showPage('visible')
    await settle()
    showPage('visible')
    await settle()
    expect(wordsShown()).toEqual(['sales', 'manager'])

    saving.send(list('sales', 'manager'))
    await settle()
    late.send(list('sales', 'recruiter'))
    await settle()

    expect(wordsShown()).toEqual(['sales', 'manager'])
    expect(within(wordsPart()).getByText(SAVED)).toBeVisible()
    expect(screen.queryByText(KEPT_YOURS)).not.toBeInTheDocument()
  })

  it('says both that it cannot tell of a save and that the list was saved elsewhere meanwhile', async () => {
    const saving = laterAnswer()
    const elsewhere = () => list('sales', 'recruiter')
    service({
      [WORDS]: [() => list('sales'), elsewhere, elsewhere],
      [SAVE]: [() => saving.reply],
    })
    const user = await opened()
    await add(user, 'manager')
    await user.click(save())
    showPage('visible')
    await settle()

    saving.send(down())
    await settle()

    expect(within(wordsPart()).getByText(SAVE_UNSURE)).toBeVisible()
    expect(within(wordsPart()).getByText(KEPT_YOURS)).toBeVisible()
  })

  it('takes a list that arrives during a check once the check has answered, and its answer off with it', async () => {
    const checking = laterAnswer()
    service({
      [WORDS]: [() => list('sales'), () => list('sales', 'recruiter')],
      [CHECK]: [() => checking.reply],
    })
    const user = await opened()
    await user.click(check())
    showPage('visible')
    await settle()
    expect(wordsShown()).toEqual(['sales'])

    checking.send(preview({ postings: [SALES], total: 1 }, NOTHING))
    await settle()

    expect(wordsShown()).toEqual(['sales', 'recruiter'])
    expect(screen.queryByRole('heading', { name: 'Would be dropped' })).not.toBeInTheDocument()
    expect(screen.queryByText(/^This list would drop/)).not.toBeInTheDocument()
  })

  it('refuses a fifty-first word at once, keeping the list', async () => {
    const full = Array.from({ length: 50 }, (_, number) => `word${number}`)
    service({ [WORDS]: [() => list(...full)] })
    const user = await opened()

    await add(user, 'sales')

    expect(within(wordsPart()).getByText('You can list at most 50 words')).toBeVisible()
    expect(wordsShown()).toEqual(full)
  })
})

describe('the postings filtered out', () => {
  it('says it is loading, then lists each with a link, its company and why', async () => {
    service({ [DROPPED]: [() => postings(SALES, RUBY, JUNIOR)] })

    render(<FilteredOutPanel />)

    expect(within(droppedPart()).getByRole('status')).toHaveTextContent(LOADING_DROPPED)
    await settle()
    expect(within(droppedPart()).getByRole('status')).toBeEmptyDOMElement()
    expect(itemsIn('Postings, the most recently filtered out first')).toEqual([
      'Sales EngineerExample CoThe word sales in your list',
      'Ruby Engineerexample-boardAsks for Ruby, which is not in your skills',
      'Junior EngineerExample WorksSays junior, a level below the ones you want',
    ])
    const link = screen.getByRole('link', { name: 'Sales Engineer' })
    expect(link).toHaveAttribute('href', 'https://boards.example.com/jobs/7')
    expect(link).toHaveAttribute('target', '_blank')
    expect(link).toHaveAttribute('rel', 'noopener noreferrer')
  })

  it('speaks of words when the entry is a phrase', async () => {
    service({ [DROPPED]: [() => postings({ ...SALES, word: 'account executive' })] })

    await opened()

    expect(itemsIn('Postings, the most recently filtered out first')).toEqual([
      'Sales EngineerExample CoThe words account executive in your list',
    ])
  })

  it('says how many there are in all when there are more than shown', async () => {
    service({ [DROPPED]: [() => answer(200, { postings: [SALES, RUBY], total: 140 })] })

    await opened()

    expect(within(droppedPart()).getByText('Showing 2 of 140, those filtered out most recently.')).toBeVisible()
  })

  it('says what lets each kind back, that it is rated in its turn, and how many are shown', async () => {
    service({ [DROPPED]: [() => postings(SALES)] })

    await opened()

    expect(itemsIn('What lets a posting back')).toEqual([
      'For a word in your list: take the word off it, or add the job to your target or nearby titles.',
      'For a level below yours: add a target or nearby title that names the level. For junior, entry-level and new graduate jobs, ticking “A lower level than my target titles is fine” under Nearby titles does it too.',
      'For a programming language: add a skill the title names, if you have it.',
    ])
    expect(within(droppedPart()).getByText(/lets back every posting like it/)).toHaveTextContent(
      'Each of these lets back every posting like it, not one alone, and each is then rated in its turn, newest first.',
    )
    expect(
      within(droppedPart()).getByText(/the 100 filtered out most recently are shown when there are more/),
    ).toBeVisible()
  })

  it('says when a change shows', async () => {
    service({ [DROPPED]: [() => postings()] })

    await opened()

    expect(within(droppedPart()).getByText(/^As the last scoring run found them/)).toHaveTextContent(
      'A change to your words shows here after the next run. So does one to your titles or skills, but that run may wait until your profile has gone half an hour without a change.',
    )
  })

  it('says when none is filtered out', async () => {
    service({ [DROPPED]: [() => postings()] })

    await opened()

    expect(within(droppedPart()).getByText(NONE_DROPPED)).toBeVisible()
    expect(within(droppedPart()).queryByRole('list')).toBeNull()
  })

  it('credits Jobicy, with a link to the job there, and names no other source', async () => {
    service({ [DROPPED]: [() => postings({ ...SALES, source: 'jobicy' }, RUBY)] })

    await opened()

    const list = within(droppedPart()).getByRole('list', {
      name: 'Postings, the most recently filtered out first',
    })
    const [fromJobicy, fromABoard] = within(list).getAllByRole('listitem')
    expect(fromJobicy).toHaveTextContent('From Jobicy')
    expect(
      within(fromJobicy as HTMLElement).getByRole('link', { name: 'Jobicy' }),
    ).toHaveAttribute('href', SALES.url)
    expect(fromABoard).not.toHaveTextContent('From')
  })

  it('shows markup from a posting as text, and a title as plain text for a script address', async () => {
    const markup = '<img src=x onerror=alert(1)>'
    service({
      [DROPPED]: [
        () => postings({ ...SALES, title: `Title ${markup}`, url: 'javascript:alert(1)' }),
      ],
    })

    await opened()

    const part = within(droppedPart())
    const shown = part.getByRole('list', { name: 'Postings, the most recently filtered out first' })
    expect(shown.querySelector('img')).toBeNull()
    expect(part.getByText(`Title ${markup}`)).toBeVisible()
    expect(part.queryByRole('link')).toBeNull()
  })

  it('says it could not load them, holds Retry while it asks again, then moves focus to the heading', async () => {
    const retried = laterAnswer()
    const sent = service({ [DROPPED]: [down, () => retried.reply] }).sent
    const user = await opened()
    expect(within(droppedPart()).getByRole('alert')).toHaveTextContent(DROPPED_NOT_LOADED)

    const retry = within(droppedPart()).getByRole('button', { name: 'Retry filtered-out postings' })
    await user.click(retry)
    await user.click(retry)

    expect(sent(DROPPED)).toHaveLength(2)
    expect(retry).toHaveFocus()
    expect(retry).toHaveAttribute('aria-disabled', 'true')
    expect(within(droppedPart()).getByRole('status')).toHaveTextContent(LOADING_DROPPED)
    retried.send(postings(SALES))
    await settle()
    expect(screen.queryByRole('button', { name: 'Retry filtered-out postings' })).toBeNull()
    expect(screen.getByRole('heading', { level: 3, name: 'Postings filtered out' })).toHaveFocus()
  })

  it('asks again as the page comes back into view, and keeps the list shown when that fails', async () => {
    const sent = service({ [DROPPED]: [() => postings(SALES), () => postings(RUBY), down] }).sent
    await opened()

    showPage('hidden')
    showPage('visible')
    await settle()
    expect(sent(DROPPED)).toHaveLength(2)
    expect(screen.getByRole('link', { name: 'Ruby Engineer' })).toBeVisible()
    showPage('visible')
    await settle()

    expect(within(droppedPart()).getByRole('alert')).toHaveTextContent(DROPPED_NOT_REFRESHED)
    expect(screen.getByRole('link', { name: 'Ruby Engineer' })).toBeVisible()
  })

  it('never shows an older answer over a newer one', async () => {
    const older = laterAnswer()
    service({ [DROPPED]: [() => older.reply, () => postings(RUBY)] })
    await opened()
    showPage('visible')
    await settle()

    older.send(postings(SALES))
    await settle()

    expect(screen.getByRole('link', { name: 'Ruby Engineer' })).toBeVisible()
    expect(screen.queryByRole('link', { name: 'Sales Engineer' })).toBeNull()
  })
})

it('asks nothing of the service without a session token, and says in each part to sign in', async () => {
  clerk.getToken.mockResolvedValue(null)
  const sent = service({}).sent

  await opened()

  expect(sent(WORDS)).toEqual([])
  expect(sent(DROPPED)).toEqual([])
  for (const part of [wordsPart(), droppedPart()]) {
    expect(within(part).getByRole('alert')).toHaveTextContent(
      'The service did not accept your sign-in. Sign in again.',
    )
  }
})
