import { act, fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { SAVED_SECTIONS } from '../../api/interview.ts'
import type { ProfileBody, SaveRefusalBody, TargetTitlesBody } from '../../api/profile.ts'
import { announces } from '../../test/announcing.ts'
import { asksBeforeLeaving } from '../../test/leaving.ts'
import {
  answer,
  fullProfile,
  heldReply,
  profileWith,
  sentTo,
  stubProfileService,
} from '../../test/profileAnswers.ts'
import type { Reply } from '../../test/requests.ts'
import { SECTION_HEADINGS } from '../wording/sectionHeadings.ts'
import { ProfilePanel } from './ProfilePanel.tsx'

// Clerk replaced by a stand-in that hands out a session token, so no test
// reaches Clerk's servers.
const clerk = vi.hoisted(() => ({
  getToken: vi.fn<() => Promise<string | null>>(),
}))

vi.mock('@clerk/react', () => ({
  useAuth: () => ({ isLoaded: true, isSignedIn: true, getToken: clerk.getToken }),
}))

const SESSION_TOKEN = 'header.payload.signature'

const LOADING = 'Loading your profile…'
const NOT_LOADED = 'Could not load your profile. Reload the page to try again.'
const NONE_YET = 'No target titles yet'
const AT_MOST_TWENTY = 'You can list at most 20 target titles'
const SAVED = 'Saved'
const SAVING = 'Saving…'
const SAVE_UNSURE =
  'Could not tell whether that was saved. Your changes are still here: save them again.'
const NOT_SAVED = 'Could not save your target titles; your changes are still here'

// The profile route answers with `stored` titles and no other section; the
// target titles' route as the test says.
function service(stored: string[], save?: Reply) {
  return stubProfileService(
    profileWith(stored),
    save === undefined ? {} : { '/profile/target-titles': save },
  )
}

function sentTitles(fetchMock: ReturnType<typeof service>): string[] {
  const [body] = sentTo(fetchMock, '/profile/target-titles') as TargetTitlesBody[]
  return body?.titles ?? []
}

// The target titles' part, where every query below looks.
function titlesPart() {
  return within(screen.getByRole('region', { name: 'Target titles' }))
}

function shownTitles(): string[] {
  const list = screen.queryByRole('list', { name: 'Your target titles' })
  if (list === null) {
    return []
  }
  return within(list)
    .getAllByRole('listitem')
    .map((item) => item.firstChild?.textContent ?? '')
}

async function loaded(): Promise<void> {
  expect(
    await screen.findByRole('textbox', { name: 'Add a target title' }),
  ).toBeInTheDocument()
}

describe('ProfilePanel', () => {
  beforeEach(() => {
    clerk.getToken.mockReset()
    clerk.getToken.mockResolvedValue(SESSION_TOKEN)
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('says it is loading, then that none are saved yet', async () => {
    const fetchMock = service([])

    render(<ProfilePanel />)

    expect(screen.getByText(LOADING)).toBeInTheDocument()
    await loaded()
    expect(screen.getByText(NONE_YET)).toBeInTheDocument()
    expect(shownTitles()).toEqual([])
    const init = fetchMock.mock.calls[0]?.[1]
    expect(new Headers(init?.headers).get('Authorization')).toBe(
      `Bearer ${SESSION_TOKEN}`,
    )
  })

  it('lists the saved titles, each with a Remove button named for it', async () => {
    service(['Designer', 'Writer'])

    render(<ProfilePanel />)
    await loaded()

    expect(shownTitles()).toEqual(['Designer', 'Writer'])
    expect(screen.getByRole('button', { name: 'Remove Designer' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Remove Writer' })).toBeInTheDocument()
    expect(screen.queryByText(NONE_YET)).not.toBeInTheDocument()
  })

  it('says the profile could not load, and offers nothing to save over it', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() => Promise.resolve(new Response('down', { status: 503 }))),
    )

    render(<ProfilePanel />)

    expect(await screen.findByRole('alert')).toHaveTextContent(NOT_LOADED)
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })

  it('says to sign in when Clerk has no token, asking the service nothing', async () => {
    clerk.getToken.mockResolvedValue(null)
    const fetchMock = service(['Designer'])

    render(<ProfilePanel />)

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The service did not accept your sign-in. Sign in again.',
    )
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('says to sign in when Clerk has no token for a save, sending nothing and keeping the list', async () => {
    const fetchMock = service(['Designer'])
    render(<ProfilePanel />)
    await loaded()
    clerk.getToken.mockResolvedValue(null)

    await userEvent.click(screen.getByRole('button', { name: 'Remove Designer' }))
    await userEvent.click(titlesPart().getByRole('button', { name: 'Save target titles' }))

    expect(await screen.findByText('The service did not accept your sign-in. Sign in again.')).toBeInTheDocument()
    expect(screen.getByText(NONE_YET)).toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('keeps its two status lines on the page, empty, so each message is announced', async () => {
    service(['Designer'], () => answer(200, profileWith(['Designer'])))
    const user = userEvent.setup()
    render(<ProfilePanel />)
    await loaded()

    // A live region is announced when its words change, not when it arrives
    // already holding them.
    const [addLine, saveLine] = titlesPart().getAllByRole('status')
    expect(titlesPart().getAllByRole('status')).toHaveLength(2)
    expect(addLine).toHaveTextContent('')
    expect(saveLine).toHaveTextContent('')

    await user.type(
      screen.getByRole('textbox', { name: 'Add a target title' }),
      'designer{Enter}',
    )
    expect(addLine).toHaveTextContent('Designer is already in your list')
    await user.clear(screen.getByRole('textbox', { name: 'Add a target title' }))
    await user.click(titlesPart().getByRole('button', { name: 'Save target titles' }))
    await screen.findByText(SAVED)
    expect(saveLine).toHaveTextContent(SAVED)
    expect(addLine).toHaveTextContent('')
  })

  it('moves focus after Remove to the next title, else the one before, else the input', async () => {
    service(['Designer', 'Writer', 'Editor'])
    const user = userEvent.setup()
    render(<ProfilePanel />)
    await loaded()

    screen.getByRole('button', { name: 'Remove Writer' }).focus()
    await user.keyboard('{Enter}')
    expect(screen.getByRole('button', { name: 'Remove Editor' })).toHaveFocus()

    await user.keyboard('{Enter}')
    expect(screen.getByRole('button', { name: 'Remove Designer' })).toHaveFocus()

    await user.keyboard('{Enter}')
    expect(screen.getByRole('textbox', { name: 'Add a target title' })).toHaveFocus()
    expect(shownTitles()).toEqual([])
  })

  it('adds a trimmed title with the Add button or Enter, ignoring an empty one', async () => {
    service(['Designer'])
    const user = userEvent.setup()
    render(<ProfilePanel />)
    await loaded()
    const input = screen.getByRole('textbox', { name: 'Add a target title' })

    await user.type(input, '  Data analyst  ')
    await user.click(titlesPart().getByRole('button', { name: 'Add target title' }))
    await user.type(input, 'Writer{Enter}')
    await user.type(input, '   {Enter}')

    expect(shownTitles()).toEqual(['Designer', 'Data analyst', 'Writer'])
    expect(input).toHaveValue('')
  })

  it('refuses a title already listed in another case, saying so', async () => {
    service(['Designer'])
    const user = userEvent.setup()
    render(<ProfilePanel />)
    await loaded()

    await user.type(
      screen.getByRole('textbox', { name: 'Add a target title' }),
      ' DESIGNER {Enter}',
    )

    expect(screen.getByText('Designer is already in your list')).toBeInTheDocument()
    expect(shownTitles()).toEqual(['Designer'])
  })

  it('takes a twentieth title and refuses a twenty-first, saying so', async () => {
    const nineteen = Array.from({ length: 19 }, (_, index) => `Title ${index + 1}`)
    service(nineteen)
    const user = userEvent.setup()
    render(<ProfilePanel />)
    await loaded()
    const input = screen.getByRole('textbox', { name: 'Add a target title' })

    await user.type(input, 'Title 20{Enter}')
    expect(shownTitles()).toHaveLength(20)
    expect(screen.queryByText(AT_MOST_TWENTY)).not.toBeInTheDocument()

    await user.type(input, 'Title 21{Enter}')
    expect(shownTitles()).toHaveLength(20)
    expect(shownTitles()).not.toContain('Title 21')
    expect(screen.getByText(AT_MOST_TWENTY)).toBeInTheDocument()
  })

  it('takes a title of 100 characters as the server counts them and refuses 101, naming it', async () => {
    service([])
    const user = userEvent.setup()
    render(<ProfilePanel />)
    await loaded()
    const input = screen.getByRole('textbox', { name: 'Add a target title' })
    // A hundred accented letters, each typed as a letter and a combining
    // accent, are a hundred characters once composed, as the server counts.
    const hundred = 'e\u0301'.repeat(100)
    const tooLong = 'y'.repeat(101)

    // No length limit on the input itself: it would cut a paste short unsaid.
    expect(input).not.toHaveAttribute('maxlength')
    fireEvent.change(input, { target: { value: hundred } })
    await user.type(input, '{Enter}')
    expect(shownTitles()).toEqual(['\u00e9'.repeat(100)])

    fireEvent.change(input, { target: { value: tooLong } })
    await user.type(input, '{Enter}')
    expect(shownTitles()).toEqual(['\u00e9'.repeat(100)])
    expect(
      screen.getByText(`A target title can be at most 100 characters: ${tooLong}`),
    ).toBeInTheDocument()
  })

  it('refuses a title already listed in another composed form, saying so', async () => {
    service(['Caf\u00e9 manager'])
    const user = userEvent.setup()
    render(<ProfilePanel />)
    await loaded()

    fireEvent.change(screen.getByRole('textbox', { name: 'Add a target title' }), {
      target: { value: 'CAFE\u0301 MANAGER' },
    })
    await user.type(screen.getByRole('textbox', { name: 'Add a target title' }), '{Enter}')

    expect(screen.getByText('Caf\u00e9 manager is already in your list')).toBeInTheDocument()
    expect(shownTitles()).toEqual(['Caf\u00e9 manager'])
  })

  it('removes a title', async () => {
    service(['Designer', 'Writer'])
    const user = userEvent.setup()
    render(<ProfilePanel />)
    await loaded()

    await user.click(screen.getByRole('button', { name: 'Remove Designer' }))

    expect(shownTitles()).toEqual(['Writer'])
  })

  it('saves the whole list, held while saving, then shows Saved and the list as stored', async () => {
    let finish: (response: Response) => void = () => {}
    const fetchMock = service(
      ['Designer'],
      () => new Promise<Response>((resolve) => (finish = resolve)),
    )
    const user = userEvent.setup()
    render(<ProfilePanel />)
    await loaded()

    await user.type(
      screen.getByRole('textbox', { name: 'Add a target title' }),
      'Writer{Enter}',
    )
    await user.click(titlesPart().getByRole('button', { name: 'Save target titles' }))

    expect(titlesPart().getByRole('button', { name: 'Save target titles' })).toHaveAttribute('aria-disabled', 'true')
    expect(screen.getByText(SAVING)).toBeInTheDocument()
    expect(sentTitles(fetchMock)).toEqual(['Designer', 'Writer'])
    const stored = profileWith(['Designer', 'Writer (stored)'])
    await act(async () => {
      finish(await answer(200, stored))
    })

    expect(await screen.findByText(SAVED)).toBeInTheDocument()
    expect(shownTitles()).toEqual(['Designer', 'Writer (stored)'])
    expect(titlesPart().getByRole('button', { name: 'Save target titles' })).toHaveAttribute('aria-disabled', 'false')
    expect(screen.queryByText(SAVING)).not.toBeInTheDocument()
  })

  it('holds every edit and a second Save while a save is in flight', async () => {
    let finish: (response: Response) => void = () => {}
    const fetchMock = service(
      ['Designer'],
      () => new Promise<Response>((resolve) => (finish = resolve)),
    )
    const user = userEvent.setup()
    render(<ProfilePanel />)
    await loaded()
    const input = screen.getByRole('textbox', { name: 'Add a target title' })
    const save = titlesPart().getByRole('button', { name: 'Save target titles' })

    await user.click(save)
    for (const control of [
      input,
      titlesPart().getByRole('button', { name: 'Add target title' }),
      screen.getByRole('button', { name: 'Remove Designer' }),
      save,
    ]) {
      expect(control).toHaveAttribute('aria-disabled', 'true')
    }
    expect(input).toHaveAttribute('readonly')
    await user.type(input, 'Writer{Enter}')
    await user.click(screen.getByRole('button', { name: 'Remove Designer' }))
    await user.click(save)

    expect(shownTitles()).toEqual(['Designer'])
    expect(save).toHaveAttribute('aria-disabled', 'true')
    expect(screen.getByText(SAVING)).toBeInTheDocument()
    const saves = fetchMock.mock.calls.filter(([url]) => url === '/api/profile/target-titles')
    expect(saves).toHaveLength(1)

    await act(async () => {
      finish(await answer(200, profileWith(['Designer'])))
    })
    expect(await screen.findByText(SAVED)).toBeInTheDocument()
    expect(shownTitles()).toEqual(['Designer'])
    expect(input).not.toHaveAttribute('readonly')
  })

  it('keeps keyboard focus on Save through a save', async () => {
    let finish: (response: Response) => void = () => {}
    service(['Designer'], () => new Promise<Response>((resolve) => (finish = resolve)))
    const user = userEvent.setup()
    render(<ProfilePanel />)
    await loaded()
    const save = titlesPart().getByRole('button', { name: 'Save target titles' })

    save.focus()
    await user.keyboard('{Enter}')

    // A disabled button gives up focus in a browser, so the hold must not
    // disable it.
    expect(save).not.toBeDisabled()
    expect(save).toHaveFocus()
    await act(async () => {
      finish(await answer(200, profileWith(['Designer'])))
    })
    expect(await screen.findByText(SAVED)).toBeInTheDocument()
    expect(save).toHaveFocus()
  })

  it("shows the backend's rule when it refuses the list, keeping the list", async () => {
    const refusal = {
      detail: [
        {
          loc: ['body', 'titles', 1],
          msg: 'A target title cannot contain control characters',
          type: 'target_title_control_character',
          input: 'Data\u0007analyst',
        },
      ],
    } satisfies SaveRefusalBody
    service(['Designer'], () => answer(422, refusal))
    const user = userEvent.setup()
    render(<ProfilePanel />)
    await loaded()

    await user.type(
      screen.getByRole('textbox', { name: 'Add a target title' }),
      'Writer{Enter}',
    )
    await user.click(titlesPart().getByRole('button', { name: 'Save target titles' }))

    // The rule names the title by its place in the list that was sent.
    expect(
      await screen.findByText('A target title cannot contain control characters: Writer'),
    ).toBeInTheDocument()
    expect(shownTitles()).toEqual(['Designer', 'Writer'])
    expect(screen.queryByText(SAVED)).not.toBeInTheDocument()
  })

  it('gives up on a save after five seconds without an answer, keeping the unsaved list', async () => {
    vi.useFakeTimers()
    service(['Designer'])
    render(<ProfilePanel />)
    await act(() => vi.advanceTimersByTimeAsync(0))

    fireEvent.click(screen.getByRole('button', { name: 'Remove Designer' }))
    fireEvent.click(titlesPart().getByRole('button', { name: 'Save target titles' }))
    await act(() => vi.advanceTimersByTimeAsync(4_999))
    expect(titlesPart().getByRole('button', { name: 'Save target titles' })).toHaveAttribute('aria-disabled', 'true')
    await act(() => vi.advanceTimersByTimeAsync(1))

    expect(screen.getByText(NOT_SAVED)).toBeInTheDocument()
    expect(screen.getByText(NONE_YET)).toBeInTheDocument()
    expect(titlesPart().getByRole('button', { name: 'Save target titles' })).toHaveAttribute('aria-disabled', 'false')
    expect(screen.queryByText(SAVED)).not.toBeInTheDocument()
  })

  it('reaches each Remove, the input, Add and Save by Tab, in that order', async () => {
    service(['Designer', 'Writer'])
    const user = userEvent.setup()
    render(<ProfilePanel />)
    await loaded()

    const order = [
      screen.getByRole('button', { name: 'Remove Designer' }),
      screen.getByRole('button', { name: 'Remove Writer' }),
      screen.getByRole('textbox', { name: 'Add a target title' }),
      titlesPart().getByRole('button', { name: 'Add target title' }),
      titlesPart().getByRole('button', { name: 'Save target titles' }),
    ]
    for (const control of order) {
      await user.tab()
      expect(control).toHaveFocus()
    }
  })
})

// A part of the panel, found by its heading.
function part(heading: string) {
  return within(screen.getByRole('region', { name: heading }))
}

const NEARBY_TITLES = '/profile/title-range'

describe('ProfilePanel, as parts', () => {
  beforeEach(() => {
    clerk.getToken.mockReset()
    clerk.getToken.mockResolvedValue(SESSION_TOKEN)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('heads the profile and each part, in order, and says what scoring reads', async () => {
    service([])
    render(<ProfilePanel />)
    await loaded()

    expect(screen.getByRole('heading', { level: 2 })).toHaveTextContent('Your profile')
    expect(
      screen.getAllByRole('heading', { level: 3 }).map((heading) => heading.textContent),
    ).toEqual([
      'Target titles',
      'Nearby titles',
      'Places',
      'Pay',
      'Skills',
      'Gaps and trade-offs',
      'Deal-breakers',
      'Companies',
      'Your own rules',
    ])
    expect(
      screen.getByText('Scoring reads every section. Each job is rated once. Rating starts half an hour after your last change to your profile.'),
    ).toBeInTheDocument()
  })

  it('takes each part heading from the one list the interview names its saves by', async () => {
    service([])
    render(<ProfilePanel />)
    await loaded()

    expect(
      screen.getAllByRole('heading', { level: 3 }).map((heading) => heading.textContent),
    ).toEqual(SAVED_SECTIONS.map((section) => SECTION_HEADINGS[section]))
  })

  it('says a part never saved is not answered yet, starting it empty, until a save lands', async () => {
    const fetchMock = service([])
    const user = userEvent.setup()
    render(<ProfilePanel />)
    await loaded()
    const nearby = part('Nearby titles')

    expect(nearby.getByText('Not answered yet.')).toBeInTheDocument()
    expect(part('Target titles').queryByText('Not answered yet.')).not.toBeInTheDocument()
    expect(nearby.queryByRole('list')).not.toBeInTheDocument()
    expect(nearby.getByRole('checkbox', { name: 'A lower level than my target titles is fine' })).not.toBeChecked()
    expect(part('Pay').getByRole('textbox', { name: 'Lowest base pay you would take, in US dollars a year' })).toHaveValue('')

    fetchMock.mockImplementation(() =>
      answer(200, { ...profileWith([]), title_range: { nearby_titles: [], lower_level_ok: false } }),
    )
    await user.click(nearby.getByRole('button', { name: 'Save nearby titles' }))

    expect(await nearby.findByText(SAVED)).toBeInTheDocument()
    expect(nearby.queryByText('Not answered yet.')).not.toBeInTheDocument()
    expect(part('Places').getByText('Not answered yet.')).toBeInTheDocument()
  })

  it("leaves another part's unsaved edits alone, and lets two parts save at once", async () => {
    const nearbySave = heldReply()
    const paySave = heldReply()
    const fetchMock = stubProfileService(profileWith([]), {
      [NEARBY_TITLES]: nearbySave.reply,
      '/profile/pay': paySave.reply,
    })
    const user = userEvent.setup()
    render(<ProfilePanel />)
    await loaded()
    const nearby = part('Nearby titles')
    const pay = part('Pay')

    await user.type(nearby.getByRole('textbox', { name: 'Add a nearby title' }), 'Data Scientist{Enter}')
    await user.type(pay.getByRole('textbox', { name: 'Lowest base pay you would take, in US dollars a year' }), '90,000')
    await user.type(pay.getByRole('textbox', { name: 'Base pay you would ask for, in US dollars a year' }), '120,000')
    await user.click(part('Places').getByRole('checkbox', { name: 'A fully remote role is fine' }))
    await user.click(nearby.getByRole('button', { name: 'Save nearby titles' }))
    await user.click(pay.getByRole('button', { name: 'Save pay' }))

    expect(sentTo(fetchMock, NEARBY_TITLES)).toHaveLength(1)
    expect(sentTo(fetchMock, '/profile/pay')).toEqual([{ floor_usd: 90_000, ask_usd: 120_000 }])
    const titleRange = { nearby_titles: ['Data Scientist'], lower_level_ok: false }
    const payStored = { floor_usd: 90_000, ask_usd: 120_000 }
    await act(async () => {
      paySave.finish(await answer(200, { ...profileWith([]), pay: payStored }))
    })
    await act(async () => {
      nearbySave.finish(
        await answer(200, { ...profileWith([]), title_range: titleRange, pay: payStored }),
      )
    })

    expect(nearby.getByText(SAVED)).toBeInTheDocument()
    expect(pay.getByText(SAVED)).toBeInTheDocument()
    expect(pay.getByRole('textbox', { name: 'Lowest base pay you would take, in US dollars a year' })).toHaveValue('90,000')
    expect(within(nearby.getByRole('list', { name: 'Your nearby titles' })).getByText('Data Scientist')).toBeInTheDocument()
    // Places was never sent: its tick is still on the page, unsaved.
    expect(part('Places').getByRole('checkbox', { name: 'A fully remote role is fine' })).toBeChecked()
    expect(part('Places').getByText('Not answered yet.')).toBeInTheDocument()
  })

  it('holds every control in a saving part, keeping focus on its Save, while the other parts stay live', async () => {
    const placesSave = heldReply()
    stubProfileService(profileWith(['Designer']), { '/profile/places': placesSave.reply })
    const user = userEvent.setup()
    render(<ProfilePanel />)
    await loaded()
    const places = screen.getByRole('region', { name: 'Places' })
    await user.type(within(places).getByRole('textbox', { name: 'City' }), 'Boston{Enter}')
    await user.type(within(places).getByRole('textbox', { name: 'Add a company you would move for' }), 'Example Corp{Enter}')
    const save = within(places).getByRole('button', { name: 'Save places' })

    save.focus()
    await user.keyboard('{Enter}')

    expect(save).toHaveFocus()
    expect(save).not.toBeDisabled()
    const controls = [
      ...within(places).getAllByRole('textbox'),
      ...within(places).getAllByRole('button'),
      ...within(places).getAllByRole('checkbox'),
      ...within(places).getAllByRole('combobox'),
    ]
    expect(controls.length).toBeGreaterThan(55)
    for (const control of controls) {
      expect(control).toHaveAttribute('aria-disabled', 'true')
    }
    for (const heading of [
      'Target titles',
      'Nearby titles',
      'Pay',
      'Skills',
      'Gaps and trade-offs',
      'Deal-breakers',
      'Companies',
      'Your own rules',
    ]) {
      const region = screen.getByRole('region', { name: heading })
      for (const control of [
        ...within(region).getAllByRole('textbox'),
        ...within(region).getAllByRole('button'),
      ]) {
        expect(control).toHaveAttribute('aria-disabled', 'false')
      }
    }
    await user.click(within(places).getByRole('checkbox', { name: 'Ohio' }))
    expect(within(places).getByRole('checkbox', { name: 'Ohio' })).not.toBeChecked()
  })

  it('aborts a save still in flight when the panel goes', async () => {
    const fetchMock = service([])
    const user = userEvent.setup()
    const { unmount } = render(<ProfilePanel />)
    await loaded()

    await user.click(part('Places').getByRole('button', { name: 'Save places' }))
    const init = fetchMock.mock.calls.find(([url]) => url === '/api/profile/places')?.[1]
    expect(init?.signal?.aborted).toBe(false)
    unmount()

    expect(init?.signal?.aborted).toBe(true)
  })
})

describe('ProfilePanel, on its lines', () => {
  beforeEach(() => {
    clerk.getToken.mockReset()
    clerk.getToken.mockResolvedValue(SESSION_TOKEN)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  async function openedAt(...titles: string[]) {
    stubProfileService(() => answer(200, profileWith(titles)), {
      '/profile/target-titles': () => answer(200, profileWith(titles)),
    })
    const user = userEvent.setup()
    render(<ProfilePanel />)
    await loaded()
    const titlesPart = part('Target titles')
    const [notice, saveLine] = titlesPart.getAllByRole('status') as [HTMLElement, HTMLElement]
    return {
      user,
      notice,
      saveLine,
      box: titlesPart.getByRole('textbox', { name: 'Add a target title' }),
      save: titlesPart.getByRole('button', { name: 'Save target titles' }),
    }
  }

  const HELD_BACK =
    'Nothing was saved: “Add a target title” holds text that is not in your list. Press Add or clear it, then save again.'

  it('announces the same refusal again when the person tries again', async () => {
    const { user, notice, saveLine, box, save } = await openedAt('Designer')

    await user.type(box, 'designer{Enter}')
    expect(notice).toHaveTextContent('Designer is already in your list')
    await announces(notice, () => user.type(box, '{Enter}'))
    expect(notice).toHaveTextContent('Designer is already in your list')

    await user.click(save)
    expect(saveLine).toHaveTextContent(HELD_BACK)
    await announces(saveLine, () => user.click(save))
    expect(saveLine).toHaveTextContent(HELD_BACK)
  })

  it('takes a refusal for text not added off the line once the box is cleared, and brings no older line back', async () => {
    const { user, saveLine, box, save } = await openedAt('Designer')
    await user.click(save)
    await vi.waitFor(() => {
      expect(saveLine).toHaveTextContent(SAVED)
    })
    await user.type(box, 'Wri')
    await user.click(save)
    expect(saveLine).toHaveTextContent(HELD_BACK)
    await user.type(box, 'ter')
    expect(saveLine).toHaveTextContent(HELD_BACK)

    await user.clear(box)

    expect(saveLine).toHaveTextContent(/^$/)
  })
})

describe('ProfilePanel, as the page is left', () => {
  beforeEach(() => {
    clerk.getToken.mockReset()
    clerk.getToken.mockResolvedValue(SESSION_TOKEN)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('has the browser ask while a section is edited and not saved, and no longer once it is', async () => {
    let status = 500
    stubProfileService(() => answer(200, profileWith(['Designer'])), {
      '/profile/target-titles': () =>
        status === 200
          ? answer(200, profileWith([]))
          : Promise.resolve(new Response('down', { status })),
    })
    const user = userEvent.setup()
    render(<ProfilePanel />)
    await loaded()
    expect(asksBeforeLeaving()).toBe(false)
    const titles = part('Target titles')

    await user.click(titles.getByRole('button', { name: 'Remove Designer' }))
    expect(asksBeforeLeaving()).toBe(true)
    await user.click(titles.getByRole('button', { name: 'Save target titles' }))
    expect(await titles.findByText(NOT_SAVED)).toBeInTheDocument()
    expect(asksBeforeLeaving()).toBe(true)
    status = 200
    await user.click(titles.getByRole('button', { name: 'Save target titles' }))
    expect(await titles.findByText(SAVED)).toBeInTheDocument()

    expect(asksBeforeLeaving()).toBe(false)
  })

  it.each([
    ['a stored profile', fullProfile],
    ['one nobody has answered', () => profileWith([])],
  ])('does not ask once a box ticked, or unticked, is put back by hand, in %s', async (_name, body) => {
    stubProfileService(() => answer(200, body()))
    const user = userEvent.setup()
    render(<ProfilePanel />)
    await loaded()

    for (const box of screen.getAllByRole('checkbox')) {
      await user.click(box)
      expect(asksBeforeLeaving()).toBe(true)
      await user.click(box)
      expect(asksBeforeLeaving()).toBe(false)
    }
  })

  it.each([
    ['a stored profile', fullProfile],
    ['one nobody has answered', () => profileWith([])],
  ])('does not ask once a digit typed in the pay is taken out again, in %s', async (_name, body) => {
    stubProfileService(() => answer(200, body()))
    const user = userEvent.setup()
    render(<ProfilePanel />)
    await loaded()

    for (const box of part('Pay').getAllByRole('textbox')) {
      await user.type(box, '7')
      expect(asksBeforeLeaving()).toBe(true)
      await user.type(box, '{Backspace}')
      expect(asksBeforeLeaving()).toBe(false)
    }
  })

  it('does not ask once an amount is typed again without its comma', async () => {
    const body = { ...profileWith([]), pay: { floor_usd: 120_000, ask_usd: 150_000 } }
    stubProfileService(() => answer(200, body))
    const user = userEvent.setup()
    render(<ProfilePanel />)
    await loaded()
    const [floor] = part('Pay').getAllByRole('textbox')
    expect(floor).toHaveValue('120,000')

    await user.clear(floor as HTMLElement)
    expect(asksBeforeLeaving()).toBe(true)
    await user.type(floor as HTMLElement, '120000')

    expect(floor).toHaveValue('120000')
    expect(asksBeforeLeaving()).toBe(false)
  })

  it('does not ask once an item added to a list is removed', async () => {
    stubProfileService(() => answer(200, fullProfile()))
    const user = userEvent.setup()
    render(<ProfilePanel />)
    await loaded()
    const rules = part('Your own rules')
    await user.type(rules.getByRole('textbox', { name: 'Add a rule' }), 'No travel{Enter}')
    expect(asksBeforeLeaving()).toBe(true)

    await user.click(rules.getByRole('button', { name: 'Remove No travel' }))

    expect(asksBeforeLeaving()).toBe(false)
  })

  it.each([
    ['Target titles', 'Add a target title'],
    ['Skills', 'Skill'],
    ['Skills', 'Years'],
    ['Pay', 'Base pay you would ask for, in US dollars a year'],
  ])('has the browser ask while there is text in a box of %s: %s', async (heading, name) => {
    stubProfileService(() => answer(200, profileWith([])))
    const user = userEvent.setup()
    render(<ProfilePanel />)
    await loaded()

    await user.type(part(heading).getByRole('textbox', { name }), '7')

    expect(asksBeforeLeaving()).toBe(true)
  })

  it('does not ask once text typed and not added is cleared', async () => {
    stubProfileService(() => answer(200, profileWith([])))
    const user = userEvent.setup()
    render(<ProfilePanel />)
    await loaded()
    const box = part('Target titles').getByRole('textbox', { name: 'Add a target title' })
    await user.type(box, 'half a ti')
    expect(asksBeforeLeaving()).toBe(true)

    await user.clear(box)

    expect(asksBeforeLeaving()).toBe(false)
  })
})

describe('ProfilePanel, after a save made elsewhere', () => {
  const KEPT_YOURS =
    'This section was changed elsewhere while you were editing it, by you or the interviewer. Save keeps your version; reloading the page shows the other one, and loses anything not yet saved on the page.'
  const NOT_REFRESHED =
    'Could not load the interviewer’s latest saves. Reload the page to see them; that loses anything not yet saved on the page.'
  const DEAL_BREAKERS = { industries: ['Gambling'], company_sizes: [], no_agencies: true }

  beforeEach(() => {
    clerk.getToken.mockReset()
    clerk.getToken.mockResolvedValue(SESSION_TOKEN)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  // The profile's reads answer each body in turn, the last for every read
  // after.
  function reads(...bodies: ProfileBody[]) {
    let count = 0
    const fetchMock = stubProfileService(() => {
      count += 1
      return answer(200, bodies[Math.min(count, bodies.length) - 1] as ProfileBody)
    })
    return { fetchMock, count: () => count }
  }

  function addTitle(user: ReturnType<typeof userEvent.setup>, title: string) {
    return user.type(screen.getByRole('textbox', { name: 'Add a target title' }), `${title}{Enter}`)
  }

  function saveLine(heading: string): HTMLElement {
    const [, line] = part(heading).getAllByRole('status')
    return line as HTMLElement
  }

  // What the part says: on its editors' notice line, then on its save's line.
  function lines(heading: string): string[] {
    return part(heading)
      .getAllByRole('status')
      .map((line) => line.textContent ?? '')
  }

  it('reads the profile once for each new count, and not on its first load', async () => {
    const read = reads(profileWith(['Designer']), profileWith(['Designer', 'Writer']))
    const { rerender } = render(<ProfilePanel saves={0} />)
    await loaded()
    rerender(<ProfilePanel saves={0} />)
    expect(read.count()).toBe(1)
    // Not even begun: a second read would first ask Clerk for a token.
    expect(clerk.getToken).toHaveBeenCalledTimes(1)

    rerender(<ProfilePanel saves={1} />)

    expect(await part('Target titles').findByText('Writer')).toBeInTheDocument()
    expect(shownTitles()).toEqual(['Designer', 'Writer'])
    expect(read.count()).toBe(2)
  })

  it('shows a section the interviewer saved in a part never answered', async () => {
    reads(profileWith(['Designer']), { ...profileWith(['Designer']), deal_breakers: DEAL_BREAKERS })
    const { rerender } = render(<ProfilePanel saves={0} />)
    await loaded()
    const dealBreakers = part('Deal-breakers')
    expect(dealBreakers.getByText('Not answered yet.')).toBeInTheDocument()

    rerender(<ProfilePanel saves={1} />)

    expect(await dealBreakers.findByText('Gambling')).toBeInTheDocument()
    expect(dealBreakers.queryByText('Not answered yet.')).not.toBeInTheDocument()
    expect(lines('Deal-breakers')).toEqual(['', ''])
  })

  function listed(heading: string, list: string): string[] {
    return within(part(heading).getByRole('list', { name: list }))
      .getAllByRole('listitem')
      .map((item) => item.firstChild?.textContent ?? '')
  }

  // Each part, the section it shows, and what it shows of fullProfile's.
  const EACH_PART: { heading: string; section: keyof ProfileBody; shows: () => void }[] = [
    { heading: 'Target titles', section: 'target_titles', shows: () => expect(shownTitles()).toEqual(['Data Analyst']) },
    { heading: 'Nearby titles', section: 'title_range', shows: () => expect(listed('Nearby titles', 'Your nearby titles')).toEqual(['Data Scientist']) },
    { heading: 'Places', section: 'places', shows: () => expect(listed('Places', 'Your offices')).toEqual(['Boston, 3 days a week']) },
    { heading: 'Pay', section: 'pay', shows: () => expect(part('Pay').getByRole('textbox', { name: 'Lowest base pay you would take, in US dollars a year' })).toHaveValue('90,000') },
    { heading: 'Skills', section: 'skills', shows: () => expect(listed('Skills', 'Your skills')).toEqual(['Python, 5 years']) },
    { heading: 'Gaps and trade-offs', section: 'gaps', shows: () => expect(listed('Gaps and trade-offs', 'Gaps you would apply with')).toEqual(['No degree']) },
    { heading: 'Deal-breakers', section: 'deal_breakers', shows: () => expect(listed('Deal-breakers', 'Industries you will not work in')).toEqual(['Gambling']) },
    { heading: 'Companies', section: 'companies', shows: () => expect(listed('Companies', 'Companies you watch')).toEqual(['Example Corp']) },
    { heading: 'Your own rules', section: 'own_rules', shows: () => expect(listed('Your own rules', 'Your rules')).toEqual(['No on-call rota']) },
  ]

  it('names every part once in the list of parts that take a later read', () => {
    expect(EACH_PART.map(({ heading }) => heading)).toEqual(SAVED_SECTIONS.map((section) => SECTION_HEADINGS[section]))
  })

  it.each(EACH_PART)('shows in $heading the section a later read brings', async ({ section, shows }) => {
    reads(profileWith([]), { ...profileWith([]), [section]: fullProfile()[section] })
    const { rerender } = render(<ProfilePanel saves={0} />)
    await loaded()

    rerender(<ProfilePanel saves={1} />)

    await vi.waitFor(shows)
  })

  it.each(EACH_PART.filter(({ section }) => section !== 'target_titles'))(
    'empties $heading when a later read finds its section deleted',
    async ({ heading, section }) => {
      reads({ ...profileWith([]), [section]: fullProfile()[section] }, profileWith([]))
      const { rerender } = render(<ProfilePanel saves={0} />)
      await loaded()
      const shown = screen.getByRole('region', { name: heading })
      expect(within(shown).queryByText('Not answered yet.')).not.toBeInTheDocument()

      rerender(<ProfilePanel saves={1} />)

      expect(await within(shown).findByText('Not answered yet.')).toBeInTheDocument()
      for (const box of within(shown).getAllByRole('textbox')) {
        expect(box).toHaveValue('')
      }
      expect(within(shown).queryByRole('checkbox', { checked: true })).not.toBeInTheDocument()
      expect(within(shown).queryByRole('list')).not.toBeInTheDocument()
      expect(lines(heading)).toEqual(['', ''])
    },
  )

  it('keeps unsaved edits over a section deleted elsewhere, says so, and no longer calls it answered', async () => {
    reads({ ...profileWith([]), own_rules: fullProfile().own_rules }, profileWith([]))
    const user = userEvent.setup()
    const { rerender } = render(<ProfilePanel saves={0} />)
    await loaded()
    const rules = part('Your own rules')
    await user.type(rules.getByRole('textbox', { name: 'Add a rule' }), 'No travel{Enter}')

    rerender(<ProfilePanel saves={1} />)

    expect(await rules.findByText('Not answered yet.')).toBeInTheDocument()
    expect(lines('Your own rules')).toEqual([KEPT_YOURS, ''])
    expect(listed('Your own rules', 'Your rules')).toEqual(['No on-call rota', 'No travel'])
  })

  it("keeps a part's unsaved edits over the interviewer's save, says so, and saves the person's version", async () => {
    const read = reads(profileWith(['Designer']), profileWith(['Designer', 'Analyst']))
    const fetchMock = read.fetchMock
    const user = userEvent.setup()
    const { rerender } = render(<ProfilePanel saves={0} />)
    await loaded()
    await addTitle(user, 'Writer')

    rerender(<ProfilePanel saves={1} />)

    expect(await part('Target titles').findByText(KEPT_YOURS)).toBeInTheDocument()
    expect(lines('Target titles')).toEqual([KEPT_YOURS, ''])
    expect(shownTitles()).toEqual(['Designer', 'Writer'])
    fetchMock.mockImplementation((url: string) =>
      answer(200, profileWith(url === '/api/profile' ? ['Designer', 'Analyst'] : ['Designer', 'Writer'])),
    )
    await user.click(part('Target titles').getByRole('button', { name: 'Save target titles' }))
    expect(await part('Target titles').findByText(SAVED)).toBe(saveLine('Target titles'))
    expect(sentTitles(fetchMock)).toEqual(['Designer', 'Writer'])
  })

  it('says so no more once the edits are undone by hand to the section now stored', async () => {
    reads(profileWith(['Designer']), profileWith(['Designer', 'Analyst']))
    const user = userEvent.setup()
    const { rerender } = render(<ProfilePanel saves={0} />)
    await loaded()
    await addTitle(user, 'Writer')
    rerender(<ProfilePanel saves={1} />)
    expect(await part('Target titles').findByText(KEPT_YOURS)).toBeInTheDocument()

    await user.click(part('Target titles').getByRole('button', { name: 'Remove Writer' }))
    expect(lines('Target titles')).toEqual([KEPT_YOURS, ''])
    await addTitle(user, 'Analyst')
    expect(lines('Target titles')).toEqual(['Analyst added', ''])
    expect(asksBeforeLeaving()).toBe(false)

    await addTitle(user, 'Editor')
    expect(lines('Target titles')).toEqual(['Editor added', ''])
  })

  it('goes on saying so under every later edit and read, until the save is stored', async () => {
    const read = reads(profileWith(['Designer']), profileWith(['Designer', 'Analyst']))
    const user = userEvent.setup()
    const { rerender } = render(<ProfilePanel saves={0} />)
    await loaded()
    await addTitle(user, 'Writer')
    rerender(<ProfilePanel saves={1} />)
    expect(await part('Target titles').findByText(KEPT_YOURS)).toBeInTheDocument()

    await addTitle(user, 'Editor')
    expect(lines('Target titles')).toEqual([`Editor added. ${KEPT_YOURS}`, ''])
    rerender(<ProfilePanel saves={2} />)
    await vi.waitFor(() => {
      expect(read.count()).toBe(3)
    })
    await addTitle(user, 'Writer')
    expect(lines('Target titles')).toEqual([`Writer is already in your list. ${KEPT_YOURS}`, ''])
    await user.clear(screen.getByRole('textbox', { name: 'Add a target title' }))

    read.fetchMock.mockImplementation((url: string) =>
      url === '/api/profile'
        ? answer(200, profileWith(['Designer', 'Analyst']))
        : Promise.resolve(new Response('down', { status: 500 })),
    )
    const save = part('Target titles').getByRole('button', { name: 'Save target titles' })
    await user.click(save)
    expect(await part('Target titles').findByText(NOT_SAVED)).toBeInTheDocument()
    expect(lines('Target titles')).toEqual([KEPT_YOURS, NOT_SAVED])

    read.fetchMock.mockImplementation(() => answer(200, profileWith(['Designer', 'Writer', 'Editor'])))
    await user.click(save)
    expect(await part('Target titles').findByText(SAVED)).toBeInTheDocument()
    expect(lines('Target titles')).toEqual(['', SAVED])
    await user.click(part('Target titles').getByRole('button', { name: 'Remove Editor' }))
    expect(lines('Target titles')).toEqual(['', ''])
  })

  it('says nothing to a part with unsaved edits whose section the interviewer left alone', async () => {
    reads(profileWith(['Designer']), { ...profileWith(['Designer']), deal_breakers: DEAL_BREAKERS })
    const user = userEvent.setup()
    const { rerender } = render(<ProfilePanel saves={0} />)
    await loaded()
    await addTitle(user, 'Writer')

    rerender(<ProfilePanel saves={1} />)

    expect(await part('Deal-breakers').findByText('Gambling')).toBeInTheDocument()
    expect(lines('Target titles')).toEqual(['Writer added', ''])
    expect(shownTitles()).toEqual(['Designer', 'Writer'])
  })

  it('takes the next interviewer save once the edits are saved', async () => {
    const read = reads(profileWith(['Designer']), profileWith(['Designer', 'Analyst']))
    const user = userEvent.setup()
    const { rerender } = render(<ProfilePanel saves={0} />)
    await loaded()
    await addTitle(user, 'Writer')
    read.fetchMock.mockImplementation((url: string) =>
      answer(200, profileWith(url === '/api/profile' ? ['Analyst'] : ['Designer', 'Writer'])),
    )
    await user.click(part('Target titles').getByRole('button', { name: 'Save target titles' }))
    expect(await part('Target titles').findByText(SAVED)).toBeInTheDocument()

    rerender(<ProfilePanel saves={1} />)

    expect(await part('Target titles').findByText('Analyst')).toBeInTheDocument()
    expect(shownTitles()).toEqual(['Analyst'])
    expect(lines('Target titles')).toEqual(['', ''])
  })

  it('says nothing when a read brings back what the part last saved, while it holds newer edits', async () => {
    const read = reads(profileWith(['Designer']))
    const user = userEvent.setup()
    const { rerender } = render(<ProfilePanel saves={0} />)
    await loaded()
    await addTitle(user, 'Writer')
    read.fetchMock.mockImplementation((url: string) =>
      answer(200, url === '/api/profile' ? { ...profileWith(['Designer', 'Writer']), deal_breakers: DEAL_BREAKERS } : profileWith(['Designer', 'Writer'])),
    )
    await user.click(part('Target titles').getByRole('button', { name: 'Save target titles' }))
    expect(await part('Target titles').findByText(SAVED)).toBeInTheDocument()
    await addTitle(user, 'Editor')

    rerender(<ProfilePanel saves={1} />)

    expect(await part('Deal-breakers').findByText('Gambling')).toBeInTheDocument()
    expect(lines('Target titles')).toEqual(['Editor added', ''])
    expect(shownTitles()).toEqual(['Designer', 'Writer', 'Editor'])
  })

  it('keeps what its own save stored when the interviewer saves while it is out', async () => {
    const save = heldReply()
    let profileReads = 0
    const fetchMock = stubProfileService(
      () => {
        profileReads += 1
        return answer(200, profileWith(profileReads === 1 ? ['Designer'] : ['Designer', 'Analyst']))
      },
      { '/profile/target-titles': save.reply },
    )
    const user = userEvent.setup()
    const { rerender } = render(<ProfilePanel saves={0} />)
    await loaded()
    await addTitle(user, 'Writer')
    await user.click(part('Target titles').getByRole('button', { name: 'Save target titles' }))

    rerender(<ProfilePanel saves={1} />)
    await vi.waitFor(() => {
      expect(profileReads).toBe(2)
    })
    // Every step of the read's answer has run.
    await act(() => new Promise((resolve) => setTimeout(resolve, 0)))
    expect(saveLine('Target titles')).toHaveTextContent(SAVING)
    expect(shownTitles()).toEqual(['Designer', 'Writer'])
    await act(async () => {
      save.finish(new Response(JSON.stringify(profileWith(['Designer', 'Writer'])), { status: 200 }))
      await Promise.resolve()
    })

    expect(await part('Target titles').findByText(SAVED)).toBe(saveLine('Target titles'))
    expect(shownTitles()).toEqual(['Designer', 'Writer'])
    expect(sentTo(fetchMock, '/profile/target-titles')).toHaveLength(1)
  })

  it('keeps its own save over a read sent while the save was out that answers after it, and takes the next read', async () => {
    const save = heldReply()
    const late = heldReply()
    let profileReads = 0
    stubProfileService(
      (init) => {
        profileReads += 1
        if (profileReads === 1) {
          return answer(200, profileWith(['Designer']))
        }
        return profileReads === 2 ? late.reply(init) : answer(200, profileWith(['Designer', 'Writer', 'Analyst']))
      },
      { '/profile/target-titles': save.reply },
    )
    const user = userEvent.setup()
    const { rerender } = render(<ProfilePanel saves={0} />)
    await loaded()
    await addTitle(user, 'Writer')
    await user.click(part('Target titles').getByRole('button', { name: 'Save target titles' }))
    rerender(<ProfilePanel saves={1} />)
    await vi.waitFor(() => {
      expect(profileReads).toBe(2)
    })
    await act(async () => {
      save.finish(new Response(JSON.stringify(profileWith(['Designer', 'Writer'])), { status: 200 }))
      await Promise.resolve()
    })
    expect(await part('Target titles').findByText(SAVED)).toBe(saveLine('Target titles'))

    // The read was served before the save committed.
    await act(async () => {
      late.finish(new Response(JSON.stringify(profileWith(['Designer'])), { status: 200 }))
      await new Promise((resolve) => setTimeout(resolve, 0))
    })

    expect(shownTitles()).toEqual(['Designer', 'Writer'])
    expect(saveLine('Target titles')).toHaveTextContent(SAVED)
    rerender(<ProfilePanel saves={2} />)
    await vi.waitFor(() => {
      expect(shownTitles()).toEqual(['Designer', 'Writer', 'Analyst'])
    })
  })

  it('takes the next read after its save when a read sent while the save was out was dropped for a newer one', async () => {
    const save = heldReply()
    const dropped = heldReply()
    const late = heldReply()
    let profileReads = 0
    stubProfileService(
      (init) => {
        profileReads += 1
        if (profileReads === 1) {
          return answer(200, profileWith(['Designer']))
        }
        if (profileReads === 2) {
          return dropped.reply(init)
        }
        return profileReads === 3 ? late.reply(init) : answer(200, profileWith(['Designer', 'Writer', 'Analyst']))
      },
      { '/profile/target-titles': save.reply },
    )
    const user = userEvent.setup()
    const { rerender } = render(<ProfilePanel saves={0} />)
    await loaded()
    await addTitle(user, 'Writer')
    await user.click(part('Target titles').getByRole('button', { name: 'Save target titles' }))
    rerender(<ProfilePanel saves={1} />)
    await vi.waitFor(() => {
      expect(profileReads).toBe(2)
    })
    rerender(<ProfilePanel saves={2} />)
    await vi.waitFor(() => {
      expect(profileReads).toBe(3)
    })
    await act(async () => {
      save.finish(new Response(JSON.stringify(profileWith(['Designer', 'Writer'])), { status: 200 }))
      await Promise.resolve()
    })
    expect(await part('Target titles').findByText(SAVED)).toBe(saveLine('Target titles'))
    await act(async () => {
      late.finish(new Response(JSON.stringify(profileWith(['Designer'])), { status: 200 }))
      await new Promise((resolve) => setTimeout(resolve, 0))
    })
    expect(shownTitles()).toEqual(['Designer', 'Writer'])

    rerender(<ProfilePanel saves={3} />)
    await vi.waitFor(() => {
      expect(shownTitles()).toEqual(['Designer', 'Writer', 'Analyst'])
    })
  })

  it('drops an older read for a newer one', async () => {
    const first = heldReply()
    const second = heldReply()
    let count = 0
    const fetchMock = stubProfileService((init) => {
      count += 1
      return count === 1 ? answer(200, profileWith(['Designer'])) : count === 2 ? first.reply(init) : second.reply(init)
    })
    const { rerender } = render(<ProfilePanel saves={0} />)
    await loaded()

    rerender(<ProfilePanel saves={1} />)
    await vi.waitFor(() => {
      expect(count).toBe(2)
    })
    rerender(<ProfilePanel saves={2} />)
    await vi.waitFor(() => {
      expect(count).toBe(3)
    })

    const profileCalls = fetchMock.mock.calls.filter(([url]) => url === '/api/profile')
    expect(profileCalls[1]?.[1]?.signal?.aborted).toBe(true)
    expect(profileCalls[2]?.[1]?.signal?.aborted).toBe(false)
    await act(async () => {
      second.finish(new Response(JSON.stringify(profileWith(['Analyst'])), { status: 200 }))
      await Promise.resolve()
    })
    expect(await part('Target titles').findByText('Analyst')).toBeInTheDocument()
  })

  it('says when it could not read the latest saves, changing nothing else, until a read succeeds', async () => {
    let count = 0
    stubProfileService(() => {
      count += 1
      return count === 2
        ? Promise.resolve(new Response('down', { status: 503 }))
        : answer(200, profileWith(count === 1 ? ['Designer'] : ['Designer', 'Analyst']))
    })
    const { rerender } = render(<ProfilePanel saves={0} />)
    await loaded()
    const [panelStatus] = screen.getAllByRole('status')
    expect(panelStatus).toHaveTextContent(/^$/)

    rerender(<ProfilePanel saves={1} />)

    expect(await screen.findByText(NOT_REFRESHED)).toBe(panelStatus)
    expect(shownTitles()).toEqual(['Designer'])
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    rerender(<ProfilePanel saves={2} />)
    expect(await part('Target titles').findByText('Analyst')).toBeInTheDocument()
    expect(panelStatus).toHaveTextContent(/^$/)
  })

  describe('as the page comes back into view', () => {
    // Shows or hides the page, then lets a read that starts reach it.
    async function showPage(state: DocumentVisibilityState): Promise<void> {
      vi.spyOn(document, 'visibilityState', 'get').mockReturnValue(state)
      act(() => {
        document.dispatchEvent(new Event('visibilitychange'))
      })
      await act(() => new Promise((resolve) => setTimeout(resolve, 0)))
    }

    const down = () => Promise.resolve(new Response('down', { status: 503 }))

    // The profile's reads answer in turn, the last for every read after.
    function readsAs(...replies: Array<() => Promise<Response>>) {
      let count = 0
      stubProfileService(() => {
        count += 1
        return (replies[Math.min(count, replies.length) - 1] as () => Promise<Response>)()
      })
      return { count: () => count }
    }

    it('shows a section saved elsewhere, leaving text typed in its box', async () => {
      const read = reads(profileWith(['Designer']), profileWith(['Designer', 'Writer']))
      const user = userEvent.setup()
      render(<ProfilePanel />)
      await loaded()
      await user.type(screen.getByRole('textbox', { name: 'Add a target title' }), 'half a ti')
      await showPage('hidden')
      expect(read.count()).toBe(1)

      await showPage('visible')

      expect(shownTitles()).toEqual(['Designer', 'Writer'])
      expect(screen.getByRole('textbox', { name: 'Add a target title' })).toHaveValue('half a ti')
      expect(read.count()).toBe(2)
    })

    it("keeps a part's unsaved edits over a section saved elsewhere, and says so", async () => {
      reads(profileWith(['Designer']), profileWith(['Designer', 'Writer']))
      const user = userEvent.setup()
      render(<ProfilePanel />)
      await loaded()
      await addTitle(user, 'Editor')

      await showPage('visible')

      expect(shownTitles()).toEqual(['Designer', 'Editor'])
      expect(lines('Target titles')).toEqual([KEPT_YOURS, ''])
    })

    it('says nothing when only a read on return fails', async () => {
      const read = readsAs(() => answer(200, profileWith(['Designer'])), down)
      render(<ProfilePanel />)
      await loaded()

      await showPage('visible')

      expect(read.count()).toBe(2)
      expect(shownTitles()).toEqual(['Designer'])
      expect(screen.queryByText(/Could not load/)).not.toBeInTheDocument()
    })

    it("says the interviewer's save is still not shown when the read on return that replaced its own fails", async () => {
      const replaced = heldReply()
      const read = readsAs(
        () => answer(200, profileWith(['Designer'])),
        replaced.reply,
        down,
        down,
        () => answer(200, profileWith(['Designer', 'Analyst'])),
        down,
      )
      const { rerender } = render(<ProfilePanel saves={0} />)
      await loaded()
      rerender(<ProfilePanel saves={1} />)
      await vi.waitFor(() => {
        expect(read.count()).toBe(2)
      })

      await showPage('visible')
      expect(screen.getByText(NOT_REFRESHED)).toBeVisible()
      await showPage('visible')
      expect(screen.getByText(NOT_REFRESHED)).toBeVisible()
      await showPage('visible')

      expect(shownTitles()).toEqual(['Designer', 'Analyst'])
      expect(screen.queryByText(NOT_REFRESHED)).not.toBeInTheDocument()
      // It is shown now, so a later failure has nothing of it to say.
      await showPage('visible')
      expect(screen.queryByText(NOT_REFRESHED)).not.toBeInTheDocument()
    })

    // Adds Writer to Designer and saves it, has a read bring `elsewhere` while
    // the save is out, then answers the save.
    async function saveAcrossARead(elsewhere: string[], answered: Response, edits = ['Writer']): Promise<void> {
      const save = heldReply()
      let count = 0
      stubProfileService(
        () => {
          count += 1
          return answer(200, profileWith(count === 1 ? ['Designer'] : elsewhere))
        },
        { '/profile/target-titles': save.reply },
      )
      const user = userEvent.setup()
      render(<ProfilePanel />)
      await loaded()
      for (const title of edits) {
        await addTitle(user, title)
      }
      await user.click(part('Target titles').getByRole('button', { name: 'Save target titles' }))
      await showPage('visible')
      expect(count).toBe(2)
      expect(lines('Target titles')).toEqual(['', SAVING])
      await act(async () => {
        save.finish(answered)
        await new Promise((resolve) => setTimeout(resolve, 0))
      })
    }

    const failed = () => new Response('down', { status: 503 })
    const refused = () =>
      new Response(
        JSON.stringify({
          detail: [
            {
              loc: ['body', 'titles', 1],
              msg: 'A target title cannot contain control characters',
              type: 'target_title_control_character',
              input: 'Writer',
            },
          ],
        } satisfies SaveRefusalBody),
        { status: 422 },
      )

    it.each([
      ['cannot be told of', failed, SAVE_UNSURE],
      ['was refused', refused, 'A target title cannot contain control characters: Writer'],
    ])('says both that a save %s and that the section was saved elsewhere while it was out', async (_, answered, said) => {
      await saveAcrossARead(['Analyst'], answered())

      expect(lines('Target titles')).toEqual([KEPT_YOURS, said])
      expect(shownTitles()).toEqual(['Designer', 'Writer'])
    })

    it('says only that a save failed when the read made while it was out brought nothing new', async () => {
      await saveAcrossARead(['Designer'], failed())

      expect(lines('Target titles')).toEqual(['', NOT_SAVED])
      expect(shownTitles()).toEqual(['Designer', 'Writer'])
    })

    it('shows a section saved elsewhere while a save of no edits was out, once that save fails', async () => {
      await saveAcrossARead(['Analyst'], failed(), [])

      expect(lines('Target titles')).toEqual(['', ''])
      expect(shownTitles()).toEqual(['Analyst'])
    })

    it("keeps what a part's own save stored over a read made while it was out", async () => {
      await saveAcrossARead(['Analyst'], new Response(JSON.stringify(profileWith(['Designer', 'Writer'])), { status: 200 }))

      expect(lines('Target titles')).toEqual(['', SAVED])
      expect(shownTitles()).toEqual(['Designer', 'Writer'])
    })

    describe('after a save that had no answer', () => {
      const LOST = () => Promise.reject(new TypeError('Failed to fetch'))

      // Adds Writer to Designer and saves it, no answer coming back, with the
      // profile's reads answering in turn: the first load, the look after the
      // save, and those on return.
      async function saveLost(...replies: Array<() => Promise<Response>>) {
        let count = 0
        let save: () => Promise<Response> = LOST
        stubProfileService(
          () => {
            count += 1
            return (replies[Math.min(count, replies.length) - 1] as () => Promise<Response>)()
          },
          { '/profile/target-titles': () => save() },
        )
        const user = userEvent.setup()
        render(<ProfilePanel />)
        await loaded()
        await addTitle(user, 'Writer')
        await user.click(part('Target titles').getByRole('button', { name: 'Save target titles' }))
        await vi.waitFor(() => {
          expect(lines('Target titles')[1]).not.toBe(SAVING)
        })
        return {
          user,
          count: () => count,
          answerSavesWith: (reply: () => Promise<Response>) => {
            save = reply
          },
        }
      }

      const holding = (...titles: string[]) => () => answer(200, profileWith(titles))

      it('says it was saved when the section read is what was sent', async () => {
        await saveLost(holding('Designer'), holding('Designer', 'Writer'))

        expect(lines('Target titles')).toEqual(['', SAVED])
        await showPage('visible')
        expect(lines('Target titles')).toEqual(['', SAVED])
        expect(shownTitles()).toEqual(['Designer', 'Writer'])
      })

      it('says it was not saved when the section is as it was', async () => {
        const read = await saveLost(holding('Designer'))

        expect(read.count()).toBe(2)
        expect(lines('Target titles')).toEqual(['', NOT_SAVED])
        expect(shownTitles()).toEqual(['Designer', 'Writer'])
      })

      it('says it cannot tell when the read fails too, and that it was saved once one on return brings it', async () => {
        await saveLost(holding('Designer'), down, holding('Designer', 'Writer'))
        expect(lines('Target titles')).toEqual(['', SAVE_UNSURE])

        await showPage('visible')

        expect(lines('Target titles')).toEqual(['', SAVED])
        expect(shownTitles()).toEqual(['Designer', 'Writer'])
      })

      it('does not call it somebody else’s under an edit made since', async () => {
        const { user } = await saveLost(
          holding('Designer'),
          down,
          holding('Designer', 'Writer'),
          holding('Analyst'),
        )
        await addTitle(user, 'Editor')

        await showPage('visible')

        expect(lines('Target titles')).toEqual(['Editor added', ''])
        expect(shownTitles()).toEqual(['Designer', 'Writer', 'Editor'])
        // The edit is still unsaved, so what somebody else saves next is said.
        await showPage('visible')
        expect(lines('Target titles')).toEqual([KEPT_YOURS, ''])
      })

      it('no longer says the section was changed elsewhere once a read brings the save', async () => {
        const { user } = await saveLost(
          holding('Designer'),
          down,
          holding('Analyst'),
          holding('Designer', 'Writer'),
        )
        await showPage('visible')
        await addTitle(user, 'Editor')
        expect(lines('Target titles')).toEqual([`Editor added. ${KEPT_YOURS}`, ''])

        await showPage('visible')

        expect(lines('Target titles')).toEqual(['Editor added', ''])
        expect(shownTitles()).toEqual(['Designer', 'Writer', 'Editor'])
        expect(asksBeforeLeaving()).toBe(true)
      })

      it('shows it when a read brings it after a later save was stored', async () => {
        const { user, answerSavesWith } = await saveLost(
          holding('Designer'),
          down,
          holding('Designer', 'Writer'),
        )
        await addTitle(user, 'Editor')
        answerSavesWith(holding('Designer', 'Writer', 'Editor'))
        await user.click(part('Target titles').getByRole('button', { name: 'Save target titles' }))
        expect(await part('Target titles').findByText(SAVED)).toBeInTheDocument()

        await showPage('visible')

        expect(shownTitles()).toEqual(['Designer', 'Writer'])
        expect(lines('Target titles')).toEqual(['', ''])
        expect(asksBeforeLeaving()).toBe(false)
      })

      it('keeps a list put back by hand when a read brings the save it took back', async () => {
        const { user } = await saveLost(holding('Designer'), down, holding('Designer', 'Writer'))
        await user.click(part('Target titles').getByRole('button', { name: 'Remove Writer' }))
        expect(asksBeforeLeaving()).toBe(false)

        await showPage('visible')

        expect(lines('Target titles')).toEqual(['', ''])
        expect(shownTitles()).toEqual(['Designer'])
        expect(asksBeforeLeaving()).toBe(true)
      })

      it('still says that a section holding other words was saved elsewhere', async () => {
        await saveLost(holding('Designer'), down, holding('Designer', 'writer'))

        await showPage('visible')

        expect(lines('Target titles')).toEqual([KEPT_YOURS, SAVE_UNSURE])
        expect(shownTitles()).toEqual(['Designer', 'Writer'])
      })
    })

    it('shows a first profile that could not be read once a read on return brings it', async () => {
      readsAs(down, () => answer(200, profileWith(['Designer'])))
      render(<ProfilePanel />)
      expect(await screen.findByRole('alert')).toHaveTextContent('Could not load your profile.')

      await showPage('visible')

      expect(shownTitles()).toEqual(['Designer'])
      expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    })
  })
})
