import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { ModelProvider } from '../../api/modelProviders.ts'
import type { NotDeletedBody } from '../../api/myData.ts'
import { GOOGLE } from '../../test/providerAnswers.ts'
import { never } from '../../test/requests.ts'
import { DeleteMyDataPanel } from './DeleteMyDataPanel.tsx'

const clerk = vi.hoisted(() => ({
  getToken: vi.fn<() => Promise<string | null>>(),
}))

vi.mock('@clerk/react', () => ({ useAuth: () => ({ getToken: clerk.getToken }) }))

const NOT_YET =
  'Your data is not deleted yet: something of yours was still being saved. Try again, and that finishes it.'
const MAY_BE_DELETED = /may have been deleted or not, and the deletion may still be under way\./

/** The service, answering each deletion as the next of `replies` says, the last one again. */
function stubService(...replies: (() => Promise<Response>)[]) {
  const fetchMock = vi.fn((_url: string, _init?: RequestInit) => {
    const reply = replies.length > 1 ? replies.shift() : replies[0]
    return (reply ?? never)()
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

const deleted = () => Promise.resolve(new Response(null, { status: 204 }))
const storeDown = () =>
  Promise.resolve(
    new Response(JSON.stringify({ detail: NOT_YET } satisfies NotDeletedBody), { status: 503 }),
  )

function show(provider: ModelProvider | null = null) {
  const heard = { onBegin: vi.fn(), onKeep: vi.fn(), onDeleted: vi.fn() }
  render(<DeleteMyDataPanel provider={provider} {...heard} />)
  return heard
}

const ask = () => screen.getByRole('button', { name: 'Delete my data' })
const yes = () => screen.getByRole('button', { name: 'Delete everything: your data' })
const keep = () => screen.getByRole('button', { name: 'Keep it: your data' })

describe('DeleteMyDataPanel', () => {
  beforeEach(() => {
    clerk.getToken.mockReset()
    clerk.getToken.mockResolvedValue('header.payload.signature')
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('says what goes and what stays before anything is asked', () => {
    stubService()
    show()

    const lists = screen.getAllByRole('list')
    expect(lists).toHaveLength(2)
    for (const goes of [/profile/, /the text of your resume/, /your model key/, /used for/, /interview/, /stars/, /every note and document you keep beside a job/, /last question/, /briefs.*resumes tailored/, /links/, /any job you added yourself/, /weights/]) {
      expect(lists[0]).toHaveTextContent(goes)
    }
    for (const stays of [
      /sign-in account.*Delete your data here first: without the account you cannot sign in to do it\. Any key you saved here would go on being used, and you would go on paying, until whoever runs this service deletes your data\./,
      /goes on working until you turn it off there.*the model’s provider cannot be called back/,
      /job postings.*job boards.*each with the day it was last linked/,
      /backup copies/i,
    ]) {
      expect(lists[1]).toHaveTextContent(stays)
    }
    expect(screen.queryByRole('link')).not.toBeInTheDocument()
  })

  it('names the provider of the saved key, and links the page that turns the key off', () => {
    stubService()
    show(GOOGLE)

    const [goes, stays] = screen.getAllByRole('list')
    expect(goes).toHaveTextContent('the service’s copy of your Google key')
    expect(stays).toHaveTextContent(
      'The key itself, at Google. It goes on working until you turn it off on Google’s credentials page. What was already sent to Google, or to the provider of a key you used before this one, cannot be called back.',
    )
    expect(screen.getByRole('link', { name: 'credentials page' })).toHaveAttribute(
      'href',
      GOOGLE.turn_off_page.address,
    )
  })

  it('asks first, says that what is typed goes too, and sends nothing when it is kept', async () => {
    const user = userEvent.setup()
    const fetchMock = stubService(deleted)
    const heard = show()

    await user.click(ask())
    expect(keep()).toHaveFocus()
    expect(keep()).toHaveAccessibleDescription(/cannot be undone.*typed and not saved/)
    await user.click(keep())

    expect(ask()).toHaveFocus()
    expect(heard.onKeep).toHaveBeenCalledTimes(1)
    expect(heard.onBegin).not.toHaveBeenCalled()
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('says it has begun before it sends anything, and then that it is deleted', async () => {
    const user = userEvent.setup()
    const fetchMock = stubService(deleted)
    const heard = show()
    heard.onBegin.mockImplementation(() => {
      expect(clerk.getToken).not.toHaveBeenCalled()
      expect(fetchMock).not.toHaveBeenCalled()
    })

    await user.click(ask())
    await user.click(yes())

    await waitFor(() => {
      expect(heard.onDeleted).toHaveBeenCalledTimes(1)
    })
    expect(heard.onBegin).toHaveBeenCalledTimes(1)
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('gives the sentence of a service that has not deleted it yet, and finishes at the next press', async () => {
    const user = userEvent.setup()
    const fetchMock = stubService(storeDown, deleted)
    const heard = show()

    await user.click(ask())
    await user.click(yes())
    expect(await screen.findByRole('alert')).toHaveTextContent(NOT_YET)
    expect(heard.onDeleted).not.toHaveBeenCalled()

    await user.click(yes())
    await waitFor(() => {
      expect(heard.onDeleted).toHaveBeenCalledTimes(1)
    })
    expect(fetchMock).toHaveBeenCalledTimes(2)
  })

  it.each([
    ['there is no session token', null, 0],
    ['the service does not accept it', 'header.payload.signature', 1],
  ])('says that nothing was deleted when the sign-in has ended: %s', async (_how, token, requests) => {
    const user = userEvent.setup()
    clerk.getToken.mockResolvedValue(token)
    const fetchMock = stubService(() => Promise.resolve(new Response('<html>', { status: 401 })))
    const heard = show()

    await user.click(ask())
    await user.click(yes())

    expect(await screen.findByRole('alert')).toHaveTextContent(
      /^Nothing was deleted: you are signed out\. Sign in again, then delete your data\.$/,
    )
    expect(fetchMock).toHaveBeenCalledTimes(requests)
    expect(heard.onDeleted).not.toHaveBeenCalled()
  })

  it('says that nothing was deleted when the service was not asked, and nothing was sent before', async () => {
    const user = userEvent.setup()
    clerk.getToken.mockRejectedValue(new Error('offline'))
    const fetchMock = stubService(deleted)
    const heard = show()

    await user.click(ask())
    await user.click(yes())

    expect(await screen.findByRole('alert')).toHaveTextContent(
      /^Nothing was deleted: the service could not be asked\. Try again\.$/,
    )
    expect(fetchMock).not.toHaveBeenCalled()
    expect(heard.onDeleted).not.toHaveBeenCalled()
  })

  describe('after a deletion whose answer was lost', () => {
    const lost = () => Promise.reject(new TypeError('failed to fetch'))
    const refused = () => Promise.resolve(new Response('<html>', { status: 401 }))
    const FINISHES = /Pressing “Delete everything” again is safe, and finishes it\.$/
    const SIGN_IN_FIRST =
      /You are signed out\. Sign in again, then delete your data again: that is safe, and finishes it\.$/

    it.each([
      ['the service is not asked', () => clerk.getToken.mockRejectedValue(new Error('offline')), FINISHES],
      ['there is no session token', () => clerk.getToken.mockResolvedValue(null), SIGN_IN_FIRST],
      ['the service does not accept the sign-in', () => {}, SIGN_IN_FIRST],
    ])('never says that nothing was deleted at a later try: %s', async (_how, goWrong, ending) => {
      const user = userEvent.setup()
      stubService(lost, refused)
      show()
      await user.click(ask())
      await user.click(yes())
      expect(await screen.findByRole('alert')).toHaveTextContent(MAY_BE_DELETED)

      goWrong()
      for (const again of ['at once', 'after the question was closed and asked again']) {
        if (again !== 'at once') {
          await user.click(keep())
          await user.click(ask())
        }
        await user.click(yes())
        const alert = await screen.findByText(MAY_BE_DELETED)
        expect(alert, again).toHaveTextContent(ending)
        expect(alert, again).not.toHaveTextContent('Nothing was deleted')
      }
    })

    it('still gives the sentence of a service that has not deleted it yet', async () => {
      const user = userEvent.setup()
      stubService(lost, storeDown)
      show()
      await user.click(ask())
      await user.click(yes())
      await screen.findByText(MAY_BE_DELETED)

      await user.click(yes())
      expect(await screen.findByText(NOT_YET)).toBeInTheDocument()
    })
  })

  it('waits as long as a deletion may take, then says that it does not know', async () => {
    vi.useFakeTimers()
    const fetchMock = stubService()
    show()

    fireEvent.click(ask())
    fireEvent.click(yes())
    await act(() => vi.advanceTimersByTimeAsync(14_999))
    expect(screen.getByRole('status')).toHaveTextContent('Deleting your data…')
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    fireEvent.click(yes())
    expect(fetchMock).toHaveBeenCalledTimes(1)

    await act(() => vi.advanceTimersByTimeAsync(1))
    expect(screen.getByRole('status')).toHaveTextContent('')
    expect(screen.getByRole('alert')).toHaveTextContent(MAY_BE_DELETED)
    expect(screen.getByRole('alert')).toHaveTextContent(/safe/)
  })
})
