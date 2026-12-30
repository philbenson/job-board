import { useAuth } from '@clerk/react'
import { type FormEvent, useCallback, useEffect, useId, useRef, useState } from 'react'
import {
  readModelKey,
  removeModelKey,
  type SavedModelKeyBody,
  saveModelKey,
} from '../../api/modelKey.ts'
import {
  type ModelProvider,
  type ModelProvidersBody,
  type ProviderCode,
  providerOf,
  readModelProviders,
} from '../../api/modelProviders.ts'
import {
  failed,
  type GetToken,
  isFinal,
  type NoAnswer,
  type Refused,
  whyNot,
} from '../../api/request.ts'
import { focusHere } from '../controls/focusHere.ts'
import { ignoreHeldEnter } from '../controls/ignoreHeldEnter.ts'
import { OutsideLink } from '../controls/OutsideLink.tsx'
import { inAMinute } from '../panel/askInView.ts'
import { PartHeading } from '../panel/PartHeading.tsx'
import { PAGE_PARTS } from '../panel/partsOfThePage.ts'
import { whenVisible } from '../panel/whenVisible.ts'
import { KeySetup } from './KeySetup.tsx'
import { ProviderChoice } from './ProviderChoice.tsx'
import { ScoringStopped } from './ScoringStopped.tsx'

const READ_FAILED = 'Could not load your model key.'
const SAVE_FAILED = 'Could not save the key. Try again.'
// The service goes on checking a key after the connection has dropped, for up to 25
// seconds (CHECK_CEILING_SECONDS in the backend's model_key/check.py), and saves one that works.
const NOT_SAVED_YET =
  'The key is not saved yet, and may still be being checked. Wait half a minute before you try again.'
const NOTHING_PASTED = 'Paste a key first.'
const REMOVE_FAILED = 'Could not remove the key. Try again.'
const SAVE_UNSURE =
  'Could not tell whether the key was saved. Try again: it is safe to save it twice.'
const REMOVE_UNSURE =
  'Could not tell whether the key was removed. Try again: it is safe to press twice.'

// Said while it was not known how the key stood, so any other key found settles it.
const UNSURE = [NOT_SAVED_YET, SAVE_UNSURE, REMOVE_UNSURE]

const LOADING = 'Loading your model key…'
const REMOVING = 'Removing the key…'
const REMOVED = 'Key removed'
const KEY_SAVED = 'Key saved'

// Whose key the steps and the form are for until a saved one says.
const FIRST_CHOSEN: ProviderCode = 'anthropic'

type Saved = SavedModelKeyBody | 'none' | 'loading' | 'unreadable'

// Where focus goes once the next render has put it on the page, unless the
// person has moved it out of the panel, or into the steps to a key, by then.
type FocusTarget = 'input' | 'replace'

const CHECKED_DATE = new Intl.DateTimeFormat('en-US', { dateStyle: 'medium' })

// What both reads found, the key and the providers it can be of.
type PanelRead = {
  key: { saved: SavedModelKeyBody } | 'none' | NoAnswer
  providers: { offered: ModelProvidersBody } | NoAnswer
}

/**
 * The signed-in person's own model key: whose it is and whether one is saved, by
 * its last four characters only, with a form to save, replace or remove it. The
 * form asks whose key it is, since the key is sent to that company to be
 * checked and nothing in it says for certain. The key is read from the input
 * only when it is sent, and this page keeps it nowhere: not in state and not in
 * storage. A browser may offer to save it all the same, as with anything typed in
 * a password box; `new-password` only asks it not to fill the box with a password
 * saved for this site. After a save the form leaves the page, taking the key with
 * it; removing the saved key empties a form that stays.
 * A save or a removal that had no answer may have been made, so the panel reads
 * the key before it says anything of either.
 * The steps to a key open when everything waits for the person to save one: none
 * is saved, or the saved one cannot be used or stopped working. They fold once
 * a key is saved, unless focus is in them: whoever is reading them keeps both.
 *
 * `failures` counts the runs on the page that ended because of the key, in a
 * failure the service can keep on it or with the key refused, replaced or
 * removed elsewhere meanwhile, and those refused before they began, as they are
 * without a working key. The key is read again at each new count, each time the
 * page comes back into view, since it may have been saved, replaced or removed in
 * another window, and after the service refuses to remove it, as it does when
 * another has been saved since. Nothing is said while it is read, or if that has
 * no answer, and then it is read again a minute later while the page is in view,
 * unless only signing in or loading the page again can bring one.
 * What it finds changes only what is said of the key: a form in use, a key being
 * typed in it, the steps and focus stay as they are, but for two cases. The form
 * closes when what was typed in it is the key found. And when none is found, focus
 * on anything that goes with the key moves to the form that asks for one.
 *
 * `onChange` hears of each key saved or removed, and of each reading that finds
 * one where none worked, or none where one did, which can change what the
 * interview is missing. `onProvider` hears whose key is saved, for the page to
 * name it, and null while none is or it is not known.
 *
 * The status and alert lines stay on the page, empty when there is nothing to
 * say, so a screen reader hears each change of their words. While a request
 * runs the buttons are held with aria-disabled rather than disabled, which
 * would drop keyboard focus to the page, and their handlers do nothing.
 */
export function ModelKeyPanel({
  failures = 0,
  onChange,
  onProvider,
}: {
  failures?: number
  onChange?: () => void
  onProvider?: (provider: ModelProvider | null) => void
}) {
  const { getToken } = useAuth()
  const replacesId = useId()
  const [saved, setSaved] = useState<Saved>('loading')
  // Null until it is read, and then never again: the form needs it.
  const [offered, setOffered] = useState<ModelProvidersBody | null>(null)
  const [chosen, setChosen] = useState<ProviderCode>(FIRST_CHOSEN)
  const [replacing, setReplacing] = useState(false)
  const [busy, setBusy] = useState<'reading' | 'checking' | 'removing' | null>(null)
  const [status, setStatus] = useState('')
  const [problem, setProblem] = useState('')
  const [guideOpen, setGuideOpen] = useState(false)
  const section = useRef<HTMLElement>(null)
  const keyInput = useRef<HTMLInputElement>(null)
  const replaceButton = useRef<HTMLButtonElement>(null)
  const removeButton = useRef<HTMLButtonElement>(null)
  const replacesNote = useRef<HTMLParagraphElement>(null)
  const guide = useRef<HTMLDetailsElement>(null)
  const focusNext = useRef<FocusTarget | null>(null)
  // Aborted when the panel goes, so no answer lands on a panel that has gone.
  const lifetime = useRef<AbortController | null>(null)
  const [wanted, setWanted] = useState(0)
  // How many reasons to read the key again there had been when what is shown was read.
  const reasons = failures + wanted
  const reasonsRead = useRef(reasons)
  // Why the last removal was not made, and whether the service refused it and the
  // key has not been read since.
  const removal = useRef({ problem: '', unread: false })

  useEffect(() => {
    const target = focusNext.current
    if (target === null) {
      return
    }
    focusNext.current = null
    if (!focusHere(section.current) || focusIn(guide.current)) {
      return
    }
    const element = target === 'input' ? keyInput.current : replaceButton.current
    element?.focus()
  })

  const owner =
    offered !== null && typeof saved === 'object' ? providerOf(offered, saved.provider) : null
  useEffect(() => {
    onProvider?.(owner)
  }, [owner, onProvider])

  const showRead = useCallback(({ key, providers }: PanelRead): void => {
    const notRead = (why: NoAnswer): void => {
      setSaved('unreadable')
      setProblem(whyNot(why, READ_FAILED))
    }
    if (failed(providers)) {
      notRead(providers)
      return
    }
    setOffered(providers.offered)
    if (failed(key)) {
      notRead(key)
      return
    }
    setSaved(key === 'none' ? 'none' : key.saved)
    if (key !== 'none') {
      setChosen(key.saved.provider)
    }
    // A working key leaves the steps as they are, open if they are being read.
    if (key === 'none' || !key.saved.usable || key.saved.failure !== null) {
      setGuideOpen(true)
    }
  }, [])

  // The token function of the first read, so the panel's lifetime below depends on
  // nothing: were it to end and begin again while a request was out, the request
  // would be aborted, and the panel stay held.
  const firstToken = useRef(getToken)

  useEffect(() => {
    const controller = new AbortController()
    lifetime.current = controller
    void readBoth(firstToken.current, controller.signal).then((read) => {
      if (read !== 'aborted') {
        showRead(read)
      }
    })
    return () => {
      controller.abort()
    }
  }, [showRead])

  // A key the service can no longer open is as good as none: ask for it again.
  const usable = typeof saved === 'object' && saved.usable

  useEffect(
    () =>
      whenVisible(() => {
        setWanted((count) => count + 1)
      }),
    [],
  )

  // It waits for a save or a removal that is out, and one begun meanwhile gives
  // it up, so that it never shows a key as it stood before either. Finding no
  // key would take Cancel, and focus if it is there, out of a form the person is
  // typing in, so that is left while the form is open and read again after it.
  // Finding a key would take away a form that is open because there was none, so
  // one in use becomes the form to replace the key found.
  useEffect(() => {
    if (saved === 'loading' || saved === 'unreadable' || busy !== null) {
      return
    }
    if (reasons === reasonsRead.current) {
      return
    }
    const controller = new AbortController()
    let stopWaiting: (() => void) | undefined
    void readModelKey(getToken, controller.signal).then((read) => {
      if (read === 'aborted' || (read === 'none' && replacing)) {
        return
      }
      if (failed(read)) {
        if (!isFinal(read)) {
          stopWaiting = inAMinute(() => {
            setWanted((count) => count + 1)
          })
        }
        return
      }
      reasonsRead.current = reasons
      const { problem: ofRemoval, unread: refusedJustNow } = removal.current
      removal.current = { problem: ofRemoval, unread: false }
      const now = read === 'none' ? read : read.saved
      const goesWithTheKey = [replaceButton, removeButton, replacesNote]
      if (now === 'none' && goesWithTheKey.some(({ current }) => focusIn(current))) {
        focusNext.current = 'input'
      }
      setSaved(now)
      if (works(now) !== works(saved)) {
        onChange?.()
      }
      if (isSameKey(now, saved)) {
        return
      }
      // What was said of the key before is no longer so.
      setStatus('')
      setProblem((said) => (UNSURE.includes(said) ? '' : said))
      if (now === 'none') {
        setProblem((said) => (said === ofRemoval ? '' : said))
        return
      }
      const input = keyInput.current
      const typed = input?.value ?? ''
      const sent = typed !== '' && isSentKey(now, chosen, typed, saved)
      if (!sent && (replacing || typed !== '' || focusIn(input?.form ?? null))) {
        setReplacing(true)
        return
      }
      // Neither a form nor the key shown before stays, and the last problem was of one of
      // them, unless it is why the key had to be read: that says to look at the one found.
      setReplacing(false)
      setProblem((said) => (refusedJustNow && said === ofRemoval ? said : ''))
      setChosen(now.provider)
      if (sent) {
        setStatus(KEY_SAVED)
        focusNext.current = 'replace'
      }
    })
    return () => {
      controller.abort()
      stopWaiting?.()
    }
  }, [saved, busy, reasons, replacing, chosen, getToken, onChange])

  // Try again stays on the page, held, while the read runs, so focus stays on
  // it; once the read succeeds it goes, and focus goes to what replaced it.
  const readAgain = async (): Promise<void> => {
    const signal = lifetime.current?.signal
    if (signal === undefined || busy !== null) {
      return
    }
    setBusy('reading')
    setStatus(LOADING)
    setProblem('')
    const read = await readBoth(getToken, signal)
    if (read === 'aborted') {
      return
    }
    setBusy(null)
    setStatus('')
    const { key, providers } = read
    if (!failed(key) && !failed(providers)) {
      focusNext.current = key !== 'none' && key.saved.usable ? 'replace' : 'input'
    }
    showRead(read)
  }

  const save = async (event: FormEvent<HTMLFormElement>, to: ModelProvider): Promise<void> => {
    event.preventDefault()
    const signal = lifetime.current?.signal
    const key = keyInput.current?.value ?? ''
    if (signal === undefined || busy !== null) {
      return
    }
    if (key.trim() === '') {
      setStatus('')
      setProblem(NOTHING_PASTED)
      keyInput.current?.focus()
      return
    }
    setBusy('checking')
    setStatus(`Checking the key with ${to.name}…`)
    setProblem('')
    const sent = await saveModelKey(getToken, to.code, key, signal)
    const outcome =
      sent === 'unknown'
        ? await savedAfterAll(getToken, signal, (now) => isSentKey(now, to.code, key, saved))
        : sent
    if (outcome === 'aborted') {
      return
    }
    setBusy(null)
    if (failed(outcome)) {
      setStatus('')
      setProblem(whyNot(outcome, SAVE_FAILED))
      focusNext.current = 'input'
      return
    }
    // The form leaves the page now, and the key in its input goes with it;
    // focus goes from its Save button to Replace.
    setStatus(KEY_SAVED)
    setSaved(outcome.saved)
    setReplacing(false)
    if (!focusIn(guide.current)) {
      setGuideOpen(false)
    }
    focusNext.current = 'replace'
    onChange?.()
  }

  const remove = async (): Promise<void> => {
    const signal = lifetime.current?.signal
    if (signal === undefined || busy !== null || typeof saved !== 'object') {
      return
    }
    setBusy('removing')
    setStatus(REMOVING)
    setProblem('')
    const sent = await removeModelKey(getToken, saved, signal)
    const outcome = sent === 'unknown' ? await removedAfterAll(getToken, signal) : sent
    if (outcome === 'aborted') {
      return
    }
    setBusy(null)
    if (failed(outcome)) {
      setStatus('')
      const why = whyNot(outcome, REMOVE_FAILED)
      setProblem(why)
      // A refusal says that the key on show may not be the one saved, or not for long.
      const refused = typeof sent === 'object'
      removal.current = { problem: why, unread: refused }
      if (refused) {
        setWanted((count) => count + 1)
      }
      return
    }
    // A replace form open with a key typed in stays on the page: empty it.
    if (keyInput.current !== null) {
      keyInput.current.value = ''
    }
    setStatus(REMOVED)
    setSaved('none')
    setGuideOpen(true)
    setReplacing(false)
    focusNext.current = 'input'
    onChange?.()
  }

  const openReplace = (): void => {
    if (busy !== null) {
      return
    }
    setReplacing(true)
    setStatus('')
    focusNext.current = 'input'
  }

  const cancelReplace = (): void => {
    if (busy !== null) {
      return
    }
    setReplacing(false)
    setProblem('')
    if (typeof saved === 'object') {
      setChosen(saved.provider)
    }
    focusNext.current = 'replace'
  }

  // While it is not known whether a key was saved, the page does not say that none is.
  const unsettled = problem === NOT_SAVED_YET || problem === SAVE_UNSURE
  const formOpen = saved === 'none' || (typeof saved === 'object' && (replacing || !usable))
  const held = busy !== null
  const choice = offered === null ? null : providerOf(offered, chosen)

  return (
    <section ref={section} aria-labelledby={PAGE_PARTS.key.id}>
      <PartHeading part={PAGE_PARTS.key} />
      {saved === 'loading' && <p>{LOADING}</p>}
      {saved === 'none' && !unsettled && <p>No key saved</p>}
      {typeof saved === 'object' && owner !== null && (
        <>
          {saved.failure !== null && <p>{stoppedSentence(saved.failure, owner)}</p>}
          <p>{savedLine(saved, owner)}</p>
          <ScoringStopped saved={saved} owner={owner} withItsSteps={chosen === owner.code} />
          {owner.code === 'google' && (
            <p>
              This app cannot see whether the project of this key has billing set up. Without
              billing Google refuses what this app asks
              {chosen === 'google' ? ': see step 2 of How to get a key, below.' : '.'}
            </p>
          )}
          {!formOpen && (
            <button
              ref={replaceButton}
              type="button"
              aria-disabled={held}
              onClick={openReplace}
              onKeyDown={ignoreHeldEnter}
            >
              Replace <span className="visually-hidden">key</span>
            </button>
          )}{' '}
          <button
            ref={removeButton}
            type="button"
            aria-disabled={held}
            onClick={() => {
              void remove()
            }}
            onKeyDown={ignoreHeldEnter}
          >
            Remove <span className="visually-hidden">key</span>
          </button>
        </>
      )}
      {(saved === 'none' || typeof saved === 'object') && offered !== null && choice !== null && (
        <p>{dailyLimit(offered.ratings_a_day, owner ?? choice)}</p>
      )}
      {formOpen && offered !== null && choice !== null && (
        <form
          onSubmit={(event) => {
            void save(event, choice)
          }}
          onKeyDown={ignoreHeldEnter}
        >
          <ProviderChoice offered={offered} chosen={chosen} held={held} onChoose={setChosen} />
          {owner !== null && (
            <p ref={replacesNote} id={replacesId}>
              The key you save here replaces the one saved now. If you stop using that one, turn it
              off on {owner.name}’s{' '}
              <OutsideLink to={owner.turn_off_page.address}>{owner.turn_off_page.name}</OutsideLink>: it
              goes on working until you do.
            </p>
          )}
          <label>
            {choice.name} API key{' '}
            <input
              ref={keyInput}
              type="password"
              name="key"
              autoComplete="new-password"
              readOnly={busy === 'checking'}
              aria-describedby={owner === null ? undefined : replacesId}
            />
          </label>{' '}
          <button type="submit" aria-disabled={held}>
            Save <span className="visually-hidden">key</span>
          </button>
          {usable && (
            <>
              {' '}
              <button type="button" aria-disabled={held} onClick={cancelReplace}>
                Cancel
              </button>
            </>
          )}
        </form>
      )}
      <p role="status">{status}</p>
      <p role="alert">{problem}</p>
      {saved === 'unreadable' && (
        <button
          type="button"
          aria-disabled={held}
          onClick={() => {
            void readAgain()
          }}
        >
          Try again <span className="visually-hidden">to load your model key</span>
        </button>
      )}
      {offered !== null && (
        <KeySetup
          ref={guide}
          open={guideOpen}
          onToggle={setGuideOpen}
          offered={offered}
          chosen={chosen}
        />
      )}
    </section>
  )
}

function focusIn(area: Element | null): boolean {
  return area?.contains(document.activeElement) ?? false
}

// The key and what it can be of, together: neither is any use here alone.
async function readBoth(
  getToken: GetToken,
  signal: AbortSignal,
): Promise<PanelRead | 'aborted'> {
  const [key, providers] = await Promise.all([
    readModelKey(getToken, signal),
    readModelProviders(getToken, signal),
  ])
  return key === 'aborted' || providers === 'aborted' ? 'aborted' : { key, providers }
}

// What a save that had no answer came to, by the key there is now.
async function savedAfterAll(
  getToken: GetToken,
  signal: AbortSignal,
  isIt: (now: SavedModelKeyBody) => boolean,
): Promise<{ saved: SavedModelKeyBody } | Refused | 'aborted'> {
  const now = await readModelKey(getToken, signal)
  if (now === 'aborted') {
    return now
  }
  if (failed(now)) {
    return { refused: whyNot(now, SAVE_UNSURE) }
  }
  return now !== 'none' && isIt(now.saved) ? now : { refused: NOT_SAVED_YET }
}

// The service checks a key each time it saves one, so the same key saved again
// has another time.
function isSentKey(
  now: SavedModelKeyBody,
  to: ProviderCode,
  key: string,
  shown: Saved,
): boolean {
  return (
    now.provider === to &&
    now.last_four === key.trim().slice(-4) &&
    !(typeof shown === 'object' && shown.checked_at === now.checked_at)
  )
}

// The same key checked again is another here: it was saved again since.
function isSameKey(now: SavedModelKeyBody | 'none', shown: Saved): boolean {
  if (now === 'none' || typeof shown !== 'object') {
    return now === shown
  }
  return (
    now.provider === shown.provider &&
    now.last_four === shown.last_four &&
    now.checked_at === shown.checked_at
  )
}

function works(key: Saved): boolean {
  return typeof key === 'object' && key.usable && key.failure === null
}

// What a removal that had no answer came to.
async function removedAfterAll(
  getToken: GetToken,
  signal: AbortSignal,
): Promise<'removed' | Refused | 'aborted'> {
  const now = await readModelKey(getToken, signal)
  if (now === 'aborted') {
    return now
  }
  if (failed(now)) {
    return { refused: whyNot(now, REMOVE_UNSURE) }
  }
  return now === 'none' ? 'removed' : { refused: REMOVE_FAILED }
}

type KeyFailure = NonNullable<SavedModelKeyBody['failure']>

// Why the service stopped using the saved key, shown until a key is saved again.
function stoppedSentence(
  failure: KeyFailure,
  { name, model, not_permitted_advice }: ModelProvider,
): string {
  const cannotUse = `This key can no longer use ${model}, the model this app runs.`
  const sentences: Record<KeyFailure, string> = {
    rejected: `${name} stopped accepting this key. ${UNTIL_A_NEW_ONE}`,
    // With the advice, the same key may be the one to save.
    'not-permitted':
      not_permitted_advice === ''
        ? `${cannotUse} ${UNTIL_A_NEW_ONE}`
        : `${cannotUse} ${not_permitted_advice} Nothing more is asked of a model until you save a key again.`,
    'no-credit':
      'This key’s account has run out of credit. Add credit, then save the key again: nothing more is asked of a model until you do.',
  }
  return sentences[failure]
}

const UNTIL_A_NEW_ONE = 'Nothing more is asked of a model until you save a new one.'

// What a key is used for and how much, said before one is given. The number
// bounds what scoring asks for and may be billed, answered or not, but for a request
// that the service was stopped in the middle of. It promises no amount of money.
function dailyLimit(ratings: number, { name }: ModelProvider): string {
  return `Scoring rates up to ${ratings} new postings for you in any 24 hours, newest first, and ${name} bills each one to this key, as it does your interview, the questions you ask about your leads, and the briefs and tailored resumes you ask for.`
}

function savedLine(saved: SavedModelKeyBody, { name }: ModelProvider): string {
  if (!saved.usable) {
    return `Your saved key ending in ${saved.last_four} can no longer be used. Enter it again.`
  }
  if (saved.failure !== null && saved.failed_at !== null) {
    const stopped = CHECKED_DATE.format(new Date(saved.failed_at))
    return `${name} key ending in ${saved.last_four}, stopped working ${stopped}`
  }
  const checked = CHECKED_DATE.format(new Date(saved.checked_at))
  return `${name} key ending in ${saved.last_four}, checked ${checked}`
}
