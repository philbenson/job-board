import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { LeadWeightsBody, Weights, WeightsRefusalBody } from '../api/leadWeights.ts'
import { announces } from '../test/announcing.ts'
import { asksBeforeLeaving } from '../test/leaving.ts'
import { LeadWeightsPanel } from './LeadWeightsPanel.tsx'

// Clerk replaced by a stand-in that hands out a session token, so no test
// reaches Clerk's servers.
const clerk = vi.hoisted(() => ({
  getToken: vi.fn<() => Promise<string | null>>(),
}))

vi.mock('@clerk/react', () => ({
  useAuth: () => ({ isLoaded: true, isSignedIn: true, getToken: clerk.getToken }),
}))

const LOADING = 'Loading your weights…'
const NOT_LOADED = 'Could not load your weights.'
const SAVE_UNSURE =
  'Could not tell whether that was saved. Your changes are still here: save them again.'
const NOT_SAVED = 'Could not save your weights; your changes are still here'
const BY_LIST =
  'Nearness is judged from a list of cities and their areas, not by distance: a suburb on the ' +
  'list counts as much as the city, a smaller town that is not on it counts as elsewhere, and a ' +
  'city of the same name in another state may count as near unless you type the state after the ' +
  'city, as in "Portland, OR".'

const DEFAULTS: Weights = { fit: 35, newness: 25, pay: 15, place: 15 }
const OWN: Weights = { fit: 50, newness: 0, pay: 30, place: 20 }

type Reply = (init?: RequestInit) => Promise<Response>

// A body the contract allows, typed so it changes when the backend's does.
function answer(
  status: number,
  body: LeadWeightsBody | WeightsRefusalBody | { detail: string },
): Promise<Response> {
  return Promise.resolve(
    new Response(JSON.stringify(body), {
      status,
      headers: { 'Content-Type': 'application/json' },
    }),
  )
}

function stored(weights: Weights): Reply {
  return () => answer(200, { weights, defaults: DEFAULTS })
}

const down: Reply = () => answer(500, { detail: 'down' })

// Each route answers its requests with its next reply in turn, or never.
function service({ reads = [stored(OWN)], saves = [] }: { reads?: Reply[]; saves?: Reply[] }) {
  const fetchMock = vi.fn((url: string, init?: RequestInit) => {
    if (url !== '/api/lead-weights') {
      return Promise.reject(new TypeError(`unexpected request to ${url}`))
    }
    const reply = (init?.method === 'PUT' ? saves : reads).shift()
    return reply === undefined ? new Promise<Response>(() => {}) : reply(init)
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function sentBodies(fetchMock: ReturnType<typeof service>): unknown[] {
  return fetchMock.mock.calls
    .filter(([, init]) => init?.method === 'PUT')
    .map(([, init]) => JSON.parse(String(init?.body)))
}

function shown(): Record<string, string> {
  return Object.fromEntries(
    ['Fit', 'Newness', 'Pay', 'Place'].map((name) => [name, input(name).value]),
  )
}

function input(name: string): HTMLInputElement {
  return screen.getByRole('textbox', { name })
}

async function type(user: ReturnType<typeof userEvent.setup>, name: string, text: string) {
  await user.clear(input(name))
  if (text !== '') {
    await user.type(input(name), text)
  }
}

const save = () => screen.getByRole('button', { name: 'Save weights' })
const useDefaults = () => screen.getByRole('button', { name: 'Use the defaults' })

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

// A reply sent when the test says.
function held(): { reply: Reply; send: (reply: Reply) => Promise<void> } {
  let resolve: (response: Response) => void = () => {}
  const later = new Promise<Response>((settled) => {
    resolve = settled
  })
  return {
    reply: () => later,
    send: async (reply) => {
      resolve(await reply())
      await settle()
    },
  }
}

describe('LeadWeightsPanel', () => {
  beforeEach(() => {
    clerk.getToken.mockReset()
    clerk.getToken.mockResolvedValue('header.payload.signature')
  })

  afterEach(() => {
    vi.restoreAllMocks()
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('says it is loading, with no inputs, until the weights come', () => {
    service({ reads: [] })

    render(<LeadWeightsPanel />)

    expect(screen.getByRole('heading', { level: 2, name: 'How your leads are ranked' })).toBeVisible()
    expect(screen.getByRole('status')).toHaveTextContent(LOADING)
    expect(screen.queryByRole('textbox')).toBeNull()
    expect(screen.queryByRole('button')).toBeNull()
  })

  it('shows each stored weight in its own labelled input', async () => {
    service({})

    render(<LeadWeightsPanel />)

    await screen.findByRole('textbox', { name: 'Fit' })
    expect(shown()).toEqual({ Fit: '50', Newness: '0', Pay: '30', Place: '20' })
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
    expect(screen.getByRole('alert')).toBeEmptyDOMElement()
  })

  it('says beside each input what it counts and its share of the total', async () => {
    service({ reads: [stored(DEFAULTS)] })

    render(<LeadWeightsPanel />)

    await screen.findByRole('textbox', { name: 'Fit' })
    expect(input('Fit')).toHaveAccessibleDescription(
      'About 39% of the total. How well the posting fits your profile.',
    )
    expect(input('Newness')).toHaveAccessibleDescription(
      'About 28% of the total. How recently the posting was first published.',
    )
    expect(input('Pay')).toHaveAccessibleDescription(
      'About 17% of the total. The posted pay against the lowest you would take and what you would ask for.',
    )
    expect(input('Place')).toHaveAccessibleDescription(
      /^About 17% of the total\. Remote work, or an office in or around a city you named and few days in it\./,
    )
  })

  it('says beside the place weight that nearness is judged from a list, and what that misses', async () => {
    service({})

    render(<LeadWeightsPanel />)

    await screen.findByRole('textbox', { name: 'Place' })
    const note = screen.getByText(BY_LIST, { exact: false })
    expect(note).toBeVisible()
    expect(input('Place')).toHaveAttribute('aria-describedby', note.id)
  })

  it('works the shares out again as a weight is typed', async () => {
    const user = userEvent.setup()
    service({})
    render(<LeadWeightsPanel />)
    await screen.findByRole('textbox', { name: 'Newness' })

    await type(user, 'Newness', '100')

    expect(input('Newness')).toHaveAccessibleDescription(/About 50% of the total\./)
    expect(input('Fit')).toHaveAccessibleDescription(/About 25% of the total\./)
  })

  it.each([
    ['a weight is blank', ['Fit', '']],
    ['a weight is not a whole number', ['Fit', '1.5']],
    ['a weight is past the most one can be', ['Fit', '101']],
  ])('gives no shares while %s', async (_case, [name, text]) => {
    const user = userEvent.setup()
    service({})
    render(<LeadWeightsPanel />)
    await screen.findByRole('textbox', { name: 'Fit' })

    await type(user, name, text)

    expect(screen.queryByText(/% of the total/)).toBeNull()
  })

  it('gives no shares while every weight is 0', async () => {
    const user = userEvent.setup()
    service({ reads: [stored({ fit: 5, newness: 0, pay: 0, place: 0 })] })
    render(<LeadWeightsPanel />)
    await screen.findByRole('textbox', { name: 'Fit' })
    expect(input('Fit')).toHaveAccessibleDescription(/About 100% of the total\./)

    await type(user, 'Fit', '0')

    expect(screen.queryByText(/% of the total/)).toBeNull()
  })

  it('saves all four, shows them as stored, and tells the page', async () => {
    const user = userEvent.setup()
    const onSaved = vi.fn()
    const changed = { ...OWN, pay: 45 }
    const fetchMock = service({ saves: [stored(changed)] })
    render(<LeadWeightsPanel onSaved={onSaved} />)
    await screen.findByRole('textbox', { name: 'Pay' })
    await type(user, 'Pay', ' 45 ')

    await user.click(save())

    expect(await screen.findByText('Weights saved')).toBe(screen.getByRole('status'))
    expect(sentBodies(fetchMock)).toEqual([changed])
    expect(shown()).toEqual({ Fit: '50', Newness: '0', Pay: '45', Place: '20' })
    expect(onSaved).toHaveBeenCalledTimes(1)
  })

  it('saves from the keyboard', async () => {
    const user = userEvent.setup()
    const fetchMock = service({})
    render(<LeadWeightsPanel />)
    await screen.findByRole('textbox', { name: 'Pay' })

    await user.type(input('Pay'), '{Enter}')

    expect(sentBodies(fetchMock)).toEqual([OWN])
  })

  it('clears what it said about a save at the next edit', async () => {
    const user = userEvent.setup()
    service({ saves: [stored(OWN)] })
    render(<LeadWeightsPanel />)
    await screen.findByRole('textbox', { name: 'Pay' })
    await user.click(save())
    await screen.findByText('Weights saved')

    await type(user, 'Pay', '45')

    expect(screen.getByRole('status')).toBeEmptyDOMElement()
  })

  it.each([
    '',
    '1.5',
    '-3',
    '101',
    '99999999999999999999',
  ])('does not send a weight of "%s", and says what one can be', async (text) => {
    const user = userEvent.setup()
    const onSaved = vi.fn()
    const fetchMock = service({})
    render(<LeadWeightsPanel onSaved={onSaved} />)
    await screen.findByRole('textbox', { name: 'Pay' })
    await type(user, 'Pay', text)

    await user.click(save())

    expect(screen.getByRole('alert')).toHaveTextContent(
      /^The weight for Pay must be a whole number from 0 to 100$/,
    )
    expect(sentBodies(fetchMock)).toEqual([])
    expect(onSaved).not.toHaveBeenCalled()
  })

  it('names the part a refused save is about, and keeps what was typed', async () => {
    const user = userEvent.setup()
    const onSaved = vi.fn()
    // A service newer than the page, whose range is another.
    service({
      saves: [
        () =>
          answer(422, {
            detail: [
              {
                type: 'less_than_equal',
                loc: ['body', 'pay'],
                msg: 'Input should be less than or equal to 90',
              },
            ],
          }),
      ],
    })
    render(<LeadWeightsPanel onSaved={onSaved} />)
    await screen.findByRole('textbox', { name: 'Pay' })
    await type(user, 'Pay', '95')

    await user.click(save())

    expect(await screen.findByText('Input should be less than or equal to 90: Pay')).toBe(
      screen.getByRole('alert'),
    )
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
    expect(input('Pay')).toHaveValue('95')
    expect(onSaved).not.toHaveBeenCalled()
  })

  it('says a refusal about all four alone', async () => {
    const user = userEvent.setup()
    service({
      saves: [
        () =>
          answer(422, {
            detail: [
              {
                type: 'weights_all_zero',
                loc: ['body'],
                msg: 'Give at least one part a weight above 0',
              },
            ],
          }),
      ],
    })
    render(<LeadWeightsPanel />)
    await screen.findByRole('textbox', { name: 'Pay' })

    await user.click(save())

    expect(await screen.findByText('Give at least one part a weight above 0')).toBe(
      screen.getByRole('alert'),
    )
  })

  it('keeps what was typed when a save fails, has the leads read again as it may still be made, and can save it again', async () => {
    const user = userEvent.setup()
    const onSaved = vi.fn()
    const changed = { ...OWN, pay: 45 }
    const fetchMock = service({
      reads: [stored(OWN), stored(OWN)],
      saves: [down, stored(changed)],
    })
    render(<LeadWeightsPanel onSaved={onSaved} />)
    await screen.findByRole('textbox', { name: 'Pay' })
    await type(user, 'Pay', '45')

    await user.click(save())

    expect(await screen.findByText(NOT_SAVED)).toBe(screen.getByRole('alert'))
    expect(input('Pay')).toHaveValue('45')
    expect(onSaved).toHaveBeenCalledTimes(1)

    await user.click(save())

    await screen.findByText('Weights saved')
    expect(screen.getByRole('alert')).toBeEmptyDOMElement()
    expect(sentBodies(fetchMock)).toEqual([changed, changed])
  })

  it('goes on with a save that had no answer once the weights read are those sent', async () => {
    const user = userEvent.setup()
    const onSaved = vi.fn()
    service({ reads: [stored(OWN), stored({ ...OWN, pay: 45 })], saves: [down] })
    render(<LeadWeightsPanel onSaved={onSaved} />)
    await screen.findByRole('textbox', { name: 'Pay' })
    await type(user, 'Pay', '45')

    await user.click(save())

    expect(await screen.findByText('Weights saved')).toBe(screen.getByRole('status'))
    expect(screen.getByRole('alert')).toBeEmptyDOMElement()
    expect(onSaved).toHaveBeenCalledTimes(1)
  })

  it.each([
    ['the read fails too', down],
    ['the weights read are neither those sent nor those before', stored({ ...OWN, pay: 50 })],
  ])('cannot tell whether a save with no answer was made when %s, and has the leads read again', async (_name, found) => {
    const user = userEvent.setup()
    const onSaved = vi.fn()
    service({ reads: [stored(OWN), found], saves: [down] })
    render(<LeadWeightsPanel onSaved={onSaved} />)
    await screen.findByRole('textbox', { name: 'Pay' })
    await type(user, 'Pay', '45')

    await user.click(save())

    expect(await screen.findByText(SAVE_UNSURE)).toBe(screen.getByRole('alert'))
    expect(input('Pay')).toHaveValue('45')
    expect(onSaved).toHaveBeenCalledTimes(1)
  })

  it('holds every control while a save is out, keeping focus', async () => {
    const user = userEvent.setup()
    const fetchMock = service({})
    render(<LeadWeightsPanel />)
    await screen.findByRole('textbox', { name: 'Pay' })

    await user.click(save())

    expect(screen.getByRole('status')).toHaveTextContent('Saving…')
    expect(save()).toHaveFocus()
    expect(save()).toHaveAttribute('aria-disabled', 'true')
    expect(useDefaults()).toHaveAttribute('aria-disabled', 'true')
    expect(input('Pay')).toHaveAttribute('aria-disabled', 'true')

    await user.click(save())
    await user.click(useDefaults())
    await user.type(input('Pay'), '9')

    expect(sentBodies(fetchMock)).toHaveLength(1)
    expect(shown()).toEqual({ Fit: '50', Newness: '0', Pay: '30', Place: '20' })
  })

  it('puts the defaults in the inputs, unsaved until Save', async () => {
    const user = userEvent.setup()
    const onSaved = vi.fn()
    const fetchMock = service({ saves: [stored(DEFAULTS)] })
    render(<LeadWeightsPanel onSaved={onSaved} />)
    await screen.findByRole('textbox', { name: 'Pay' })

    await user.click(useDefaults())

    expect(shown()).toEqual({ Fit: '35', Newness: '25', Pay: '15', Place: '15' })
    expect(screen.getByRole('status')).toHaveTextContent('The defaults are filled in. Save to use them.')
    expect(sentBodies(fetchMock)).toEqual([])
    expect(onSaved).not.toHaveBeenCalled()

    await user.click(save())

    await screen.findByText('Weights saved')
    expect(sentBodies(fetchMock)).toEqual([DEFAULTS])
  })

  it('says that the defaults are in use already when they are, over what was typed', async () => {
    const user = userEvent.setup()
    service({ reads: [stored(DEFAULTS)] })
    render(<LeadWeightsPanel />)
    await screen.findByRole('textbox', { name: 'Pay' })
    await type(user, 'Pay', '45')

    await user.click(useDefaults())

    expect(shown()).toEqual({ Fit: '35', Newness: '25', Pay: '15', Place: '15' })
    expect(screen.getByRole('status')).toHaveTextContent(
      /^These are the defaults, and your leads are ranked by them already\.$/,
    )
  })

  it('does not say that the defaults are in use while other weights may have been saved', async () => {
    const user = userEvent.setup()
    service({ reads: [stored(DEFAULTS), down, stored(DEFAULTS)], saves: [down] })
    render(<LeadWeightsPanel />)
    await screen.findByRole('textbox', { name: 'Pay' })
    await type(user, 'Pay', '45')
    await user.click(save())
    await screen.findByText(SAVE_UNSURE)

    await user.click(useDefaults())
    expect(screen.getByRole('status')).toHaveTextContent(
      /^The defaults are filled in\. Save to use them\.$/,
    )

    showPage('hidden')
    showPage('visible')
    await settle()
    await user.click(useDefaults())
    expect(screen.getByRole('status')).toHaveTextContent('your leads are ranked by them already')
  })

  it('says when the weights cannot be loaded, and loads them on Retry', async () => {
    const user = userEvent.setup()
    let send: (response: Response) => void = () => {}
    const later = new Promise<Response>((resolve) => {
      send = resolve
    })
    const fetchMock = service({ reads: [down, () => later] })
    render(<LeadWeightsPanel />)
    expect(await screen.findByText(NOT_LOADED)).toBe(screen.getByRole('alert'))
    expect(screen.queryByRole('textbox')).toBeNull()
    const retry = screen.getByRole('button', { name: 'Retry weights' })

    await user.click(retry)

    expect(screen.getByRole('status')).toHaveTextContent(LOADING)
    expect(screen.getByRole('alert')).toBeEmptyDOMElement()
    expect(retry).toHaveAttribute('aria-disabled', 'true')
    expect(retry).toHaveFocus()
    await user.click(retry)
    expect(fetchMock).toHaveBeenCalledTimes(2)

    await act(async () => {
      send(await stored(OWN)())
    })

    expect(shown()).toEqual({ Fit: '50', Newness: '0', Pay: '30', Place: '20' })
    expect(screen.queryByRole('button', { name: 'Retry weights' })).toBeNull()
    expect(screen.getByRole('heading', { name: 'How your leads are ranked' })).toHaveFocus()
  })

  it('gives up on a session token that never comes', async () => {
    vi.useFakeTimers()
    clerk.getToken.mockReturnValue(new Promise<string | null>(() => {}))
    service({})
    render(<LeadWeightsPanel />)

    await act(() => vi.advanceTimersByTimeAsync(5_000))

    expect(screen.getByRole('alert')).toHaveTextContent(NOT_LOADED)
  })

  it('says that a job rated 1 comes last whatever the weights, unless it is starred', async () => {
    service({})

    render(<LeadWeightsPanel />)

    expect(
      await screen.findByText(/A job rated 1 out of 5 comes last, whatever the weights, unless you star it\./),
    ).toBeVisible()
  })

  it('reads the weights again as the page comes back into view, and shows those saved elsewhere', async () => {
    const user = userEvent.setup()
    const fetchMock = service({ reads: [stored(OWN), stored(DEFAULTS)], saves: [stored(OWN)] })
    render(<LeadWeightsPanel />)
    await screen.findByRole('textbox', { name: 'Pay' })
    await user.click(save())
    await screen.findByText('Weights saved')

    showPage('hidden')
    await settle()
    expect(fetchMock).toHaveBeenCalledTimes(2)
    showPage('visible')
    expect(screen.queryByText(LOADING)).toBeNull()
    await settle()

    expect(fetchMock).toHaveBeenCalledTimes(3)
    expect(shown()).toEqual({ Fit: '35', Newness: '25', Pay: '15', Place: '15' })
    // It spoke of the weights that were here before.
    expect(screen.queryByText('Weights saved')).toBeNull()
  })

  it('keeps unsaved weights as the page comes back into view, and reads again once they are saved', async () => {
    const user = userEvent.setup()
    const fetchMock = service({
      reads: [stored(OWN), stored(DEFAULTS)],
      saves: [stored({ ...OWN, pay: 40 })],
    })
    render(<LeadWeightsPanel />)
    await screen.findByRole('textbox', { name: 'Pay' })
    await type(user, 'Pay', '40')

    showPage('visible')
    await settle()

    expect(shown()).toEqual({ Fit: '50', Newness: '0', Pay: '40', Place: '20' })

    await user.click(save())
    await screen.findByText('Weights saved')
    showPage('visible')
    await settle()

    expect(sentBodies(fetchMock)).toEqual([{ ...OWN, pay: 40 }])
    expect(shown()).toEqual({ Fit: '35', Newness: '25', Pay: '15', Place: '15' })
  })

  it('announces the same refusal again at the next press of Save', async () => {
    const user = userEvent.setup()
    service({ reads: [stored(OWN)] })
    render(<LeadWeightsPanel />)
    await screen.findByRole('textbox', { name: 'Pay' })
    await type(user, 'Pay', '101')
    await user.click(save())
    const line = screen.getByRole('alert')
    expect(line).toHaveTextContent('The weight for Pay must be a whole number from 0 to 100')

    await announces(line, () => user.click(save()))

    expect(line).toHaveTextContent('The weight for Pay must be a whole number from 0 to 100')
  })

  it('has the browser ask before the page is left with a weight not saved', async () => {
    const user = userEvent.setup()
    service({ reads: [stored(OWN)], saves: [stored({ ...OWN, pay: 40 })] })
    render(<LeadWeightsPanel />)
    await screen.findByRole('textbox', { name: 'Pay' })
    expect(asksBeforeLeaving()).toBe(false)

    await type(user, 'Pay', '40')
    expect(asksBeforeLeaving()).toBe(true)
    await user.click(save())
    await screen.findByText('Weights saved')

    expect(asksBeforeLeaving()).toBe(false)
  })

  it('keeps the defaults filled in but not saved as the page comes back into view', async () => {
    const user = userEvent.setup()
    service({ reads: [stored(OWN), stored(OWN)] })
    render(<LeadWeightsPanel />)
    await screen.findByRole('textbox', { name: 'Pay' })
    await user.click(useDefaults())

    showPage('visible')
    await settle()

    expect(shown()).toEqual({ Fit: '35', Newness: '25', Pay: '15', Place: '15' })
  })

  it('keeps a weight typed while the weights are read again', async () => {
    const user = userEvent.setup()
    const again = held()
    const fetchMock = service({ reads: [stored(OWN), again.reply] })
    render(<LeadWeightsPanel />)
    await screen.findByRole('textbox', { name: 'Pay' })
    showPage('visible')
    await settle()
    expect(fetchMock).toHaveBeenCalledTimes(2)

    await type(user, 'Pay', '40')
    await again.send(stored(DEFAULTS))

    expect(shown()).toEqual({ Fit: '50', Newness: '0', Pay: '40', Place: '20' })
  })

  it('shows what was saved, not weights read before the save', async () => {
    const user = userEvent.setup()
    const again = held()
    const saving = held()
    const fetchMock = service({ reads: [stored(DEFAULTS), again.reply], saves: [saving.reply] })
    render(<LeadWeightsPanel />)
    await screen.findByRole('textbox', { name: 'Pay' })
    showPage('visible')
    await settle()
    await user.click(save())
    expect(fetchMock).toHaveBeenCalledTimes(3)

    await again.send(stored(OWN))
    expect(screen.getByRole('status')).toHaveTextContent('Saving…')
    expect(shown()).toEqual({ Fit: '35', Newness: '25', Pay: '15', Place: '15' })

    // Nor are they read while the save is out.
    showPage('visible')
    await settle()
    expect(fetchMock).toHaveBeenCalledTimes(3)
    await saving.send(stored(DEFAULTS))

    expect(screen.getByRole('status')).toHaveTextContent('Weights saved')
    expect(shown()).toEqual({ Fit: '35', Newness: '25', Pay: '15', Place: '15' })
  })

  it('says nothing when the weights cannot be read again, and keeps those shown', async () => {
    service({ reads: [stored(OWN), down] })
    render(<LeadWeightsPanel />)
    await screen.findByRole('textbox', { name: 'Pay' })

    showPage('visible')
    await settle()

    expect(shown()).toEqual({ Fit: '50', Newness: '0', Pay: '30', Place: '20' })
    expect(screen.getByRole('alert')).toBeEmptyDOMElement()
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
  })

  it('loads weights that could not be loaded before as the page comes back into view, taking focus from Retry', async () => {
    service({ reads: [down, down, stored(OWN)] })
    render(<LeadWeightsPanel />)
    await screen.findByText(NOT_LOADED)
    act(() => {
      screen.getByRole('button', { name: 'Retry weights' }).focus()
    })

    showPage('visible')
    await settle()
    expect(screen.getByRole('alert')).toHaveTextContent(NOT_LOADED)
    showPage('visible')
    await settle()

    expect(shown()).toEqual({ Fit: '50', Newness: '0', Pay: '30', Place: '20' })
    expect(screen.getByRole('alert')).toBeEmptyDOMElement()
    expect(screen.getByRole('heading', { name: 'How your leads are ranked' })).toHaveFocus()
  })

  it('aborts the read when the panel goes', async () => {
    const fetchMock = service({ reads: [] })
    const { unmount } = render(<LeadWeightsPanel />)
    await vi.waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(1)
    })

    unmount()

    expect(fetchMock.mock.calls[0][1]?.signal?.aborted).toBe(true)
  })

  it('aborts a save when the panel goes, and tells the page nothing', async () => {
    const user = userEvent.setup()
    const onSaved = vi.fn()
    const fetchMock = service({})
    const { unmount } = render(<LeadWeightsPanel onSaved={onSaved} />)
    await screen.findByRole('textbox', { name: 'Pay' })
    await user.click(save())

    unmount()

    expect(fetchMock.mock.calls[1][1]?.signal?.aborted).toBe(true)
    // Lets the save end, so a panel that went on after it would be caught.
    await new Promise((resolve) => setTimeout(resolve, 0))
    expect(onSaved).not.toHaveBeenCalled()
  })
})
