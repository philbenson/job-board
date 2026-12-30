import { useAuth } from '@clerk/react'
import { type FormEvent, useCallback, useEffect, useRef, useState } from 'react'
import {
  fetchLeadWeights,
  type LeadWeightsBody,
  type Part,
  saveLeadWeights,
  type Weights,
  type WeightsRefused,
} from '../../api/leadWeights.ts'
import { failed, whyNot } from '../../api/request.ts'
import { MAX_WEIGHT } from '../../api/serviceLimits.ts'
import { WholeNumberField } from '../controls/ProfileFields.tsx'
import { StatusLine } from '../controls/StatusLine.tsx'
import { isLost, lookedUp } from '../controls/unsureSave.ts'
import { useAskBeforeLeaving } from '../controls/useAskBeforeLeaving.ts'
import { useStatusLine } from '../controls/useStatusLine.ts'
import { PartHeading } from '../panel/PartHeading.tsx'
import { PAGE_PARTS } from '../panel/partsOfThePage.ts'
import { whenVisible } from '../panel/whenVisible.ts'
import { wholeNumberFrom } from '../wording/profileText.ts'

const LOADING = 'Loading your weights…'
const NOT_LOADED = 'Could not load your weights.'
const SAVING = 'Saving…'
const SAVED = 'Weights saved'
const NOT_SAVED = 'Could not save your weights; your changes are still here'
const DEFAULTS_FILLED_IN = 'The defaults are filled in. Save to use them.'
const DEFAULTS_IN_USE = 'These are the defaults, and your leads are ranked by them already.'

const PARTS: readonly { part: Part; label: string; counts: string }[] = [
  { part: 'fit', label: 'Fit', counts: 'How well the posting fits your profile.' },
  { part: 'newness', label: 'Newness', counts: 'How recently the posting was first published.' },
  {
    part: 'pay',
    label: 'Pay',
    counts: 'The posted pay against the lowest you would take and what you would ask for.',
  },
  {
    part: 'place',
    label: 'Place',
    // The backend has a list of cities and their areas, not a map, so the page
    // says what that gets wrong where the weight is chosen.
    counts:
      'Remote work, or an office in or around a city you named and few days in it. ' +
      'Nearness is judged from a list of cities and their areas, not by distance: a suburb on ' +
      'the list counts as much as the city, a smaller town that is not on it counts as ' +
      'elsewhere, and a city of the same name in another state may count as near unless you ' +
      'type the state after the city, as in "Portland, OR".',
  },
]

/** The weights as typed, which need not be numbers yet. */
type Typed = Record<Part, string>

// What the panel is waiting on; a retry is a read the person asked for.
type Busy = 'loading' | 'retrying' | 'saving' | null

/**
 * How much each part counts when the signed-in person's leads are put in
 * order: four weights, each with its share of their total, so they need not
 * add to 100.
 *
 * The weights are read again each time the page comes back into view, as the
 * leads are, because another tab may have saved others. That happens quietly,
 * and never while a weight on the page is unsaved or a save is out: an edit or
 * a save abandons such a read, so no answer replaces an edit or undoes a save.
 *
 * A failed or refused save keeps what was typed, and one that had no answer is
 * looked up before anything is said of it. "Use the defaults" only fills
 * the inputs in: the leads keep their order until Save. `onSaved` is called
 * after each save, and after one that may have been made or may still be, for the
 * page to have the leads read again.
 *
 * The status and alert lines stay on the page, and the controls are held with
 * aria-disabled and stay focused, as in the leads panel. Retry leaves the page
 * once the weights load, and focus goes to the heading.
 */
export function LeadWeightsPanel({ onSaved }: { onSaved?: () => void }) {
  const { getToken } = useAuth()
  // Null until the weights have loaded.
  const [typed, setTyped] = useState<Typed | null>(null)
  // The weights as last read or saved, to tell an unsaved edit by.
  const [stored, setStored] = useState<Weights | null>(null)
  const [defaults, setDefaults] = useState<Weights | null>(null)
  // Whether a save that had no answer may have put others in use than those stored,
  // until the weights are read again.
  const [mayHaveSaved, setMayHaveSaved] = useState(false)
  const [busy, setBusy] = useState<Busy>('loading')
  const [status, setStatus] = useState(LOADING)
  const [problem, setProblem] = useStatusLine()
  // Bumped by Retry, to run the loading effect again.
  const [attempt, setAttempt] = useState(0)
  const heading = useRef<HTMLHeadingElement>(null)
  const retryButton = useRef<HTMLButtonElement>(null)
  // Aborted when the panel goes, so a save's answer reaches nothing that has gone.
  const lifetime = useRef<AbortController | null>(null)

  const held = busy !== null
  const unsaved =
    typed !== null &&
    stored !== null &&
    PARTS.some(({ part }) => typed[part] !== String(stored[part]))
  useAskBeforeLeaving(unsaved)

  // What the lines say is about the weights before these.
  const show = useCallback(({ weights, defaults }: LeadWeightsBody): void => {
    setTyped(typedFrom(weights))
    setStored(weights)
    setMayHaveSaved(false)
    setDefaults(defaults)
    setStatus('')
    setProblem('')
    // Retry leaves the page with this answer. The heading stays, so it can
    // take focus now, before Retry goes.
    if (retryButton.current !== null && document.activeElement === retryButton.current) {
      heading.current?.focus()
    }
  }, [setProblem])

  useEffect(() => {
    const controller = new AbortController()
    lifetime.current = controller
    void fetchLeadWeights(getToken, controller.signal).then((read) => {
      if (read === 'aborted') {
        return
      }
      setBusy(null)
      if (failed(read)) {
        setStatus('')
        setProblem(whyNot(read, NOT_LOADED))
        return
      }
      show(read)
    })
    return () => {
      controller.abort()
    }
  }, [getToken, attempt, show, setProblem])

  useEffect(() => {
    if (held || unsaved) {
      return
    }
    let controller: AbortController | null = null

    const stop = whenVisible(() => {
      controller?.abort()
      controller = new AbortController()
      void fetchLeadWeights(getToken, controller.signal).then((read) => {
        // Nobody asked for this read, so one that fails changes nothing.
        if (read !== 'aborted' && !failed(read)) {
          show(read)
        }
      })
    })

    return () => {
      stop()
      controller?.abort()
    }
  }, [getToken, held, unsaved, show])

  function retry(): void {
    if (held) {
      return
    }
    setBusy('retrying')
    setStatus(LOADING)
    setProblem('')
    setAttempt((count) => count + 1)
  }

  // What the lines say is about the weights before this edit.
  function edit(next: Typed, words = ''): void {
    setTyped(next)
    setStatus(words)
    setProblem('')
  }

  async function save(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault()
    const signal = lifetime.current?.signal
    if (held || typed === null || signal === undefined) {
      return
    }
    setStatus('')
    const weights = weightsFrom(typed)
    if (typeof weights === 'string') {
      setProblem(weights)
      return
    }
    setBusy('saving')
    setStatus(SAVING)
    setProblem('')
    const sent = await saveLeadWeights(getToken, weights, signal)
    const outcome =
      sent === 'unknown'
        ? await lookedUp(
            fetchLeadWeights(getToken, signal),
            (now) => sameWeights(now.weights, weights),
            (now) => stored !== null && sameWeights(now.weights, stored),
            NOT_SAVED,
          )
        : sent
    if (outcome === 'aborted') {
      return
    }
    setBusy(null)
    if (isLost(outcome)) {
      setStatus('')
      setProblem(outcome.lost)
      setMayHaveSaved(true)
      onSaved?.()
      return
    }
    if (failed(outcome)) {
      setStatus('')
      setProblem(typeof outcome === 'object' ? refusal(outcome) : whyNot(outcome, NOT_SAVED))
      return
    }
    show(outcome)
    setStatus(SAVED)
    onSaved?.()
  }

  const defaultsInUse =
    !mayHaveSaved && stored !== null && defaults !== null && sameWeights(stored, defaults)

  return (
    <section aria-labelledby={PAGE_PARTS.weights.id}>
      <PartHeading part={PAGE_PARTS.weights} ref={heading} />
      {typed !== null && defaults !== null && (
        <form
          onSubmit={(event) => {
            void save(event)
          }}
        >
          <p>
            Give each part a whole number from 0 to 100; 0 leaves it out. They need not add to
            100: each part counts for its share of the total. A job rated 1 out of 5
            comes last, whatever the weights, unless you star it.
          </p>
          {PARTS.map(({ part, label, counts }) => (
            <WholeNumberField
              key={part}
              label={label}
              value={typed[part]}
              held={held}
              note={[shareWords(typed, part), counts].filter((words) => words !== '').join(' ')}
              onChange={(next) => {
                edit({ ...typed, [part]: next })
              }}
            />
          ))}
          <button type="submit" aria-disabled={held}>
            Save <span className="visually-hidden">weights</span>
          </button>{' '}
          <button
            type="button"
            aria-disabled={held}
            onClick={() => {
              if (!held) {
                edit(typedFrom(defaults), defaultsInUse ? DEFAULTS_IN_USE : DEFAULTS_FILLED_IN)
              }
            }}
          >
            Use the defaults
          </button>
        </form>
      )}
      <p role="status">{status}</p>
      <StatusLine role="alert" {...problem} />
      {typed === null && busy !== 'loading' && (
        <button ref={retryButton} type="button" aria-disabled={held} onClick={retry}>
          Retry <span className="visually-hidden">weights</span>
        </button>
      )}
    </section>
  )
}

function typedFrom({ fit, newness, pay, place }: Weights): Typed {
  return { fit: String(fit), newness: String(newness), pay: String(pay), place: String(place) }
}

/** The weights typed, or what the first that cannot be one must be. */
function weightsFrom(typed: Typed): Weights | string {
  const weights: Weights = { fit: 0, newness: 0, pay: 0, place: 0 }
  for (const { part, label } of PARTS) {
    const weight = wholeNumberFrom(typed[part], 0, MAX_WEIGHT)
    if (weight === null) {
      return `The weight for ${label} must be a whole number from 0 to ${MAX_WEIGHT}`
    }
    weights[part] = weight
  }
  return weights
}

/** One part's share of the total, or nothing while the weights have none to share. */
function shareWords(typed: Typed, part: Part): string {
  const weights = weightsFrom(typed)
  if (typeof weights === 'string') {
    return ''
  }
  const total = weights.fit + weights.newness + weights.pay + weights.place
  return total === 0 ? '' : `About ${Math.round((100 * weights[part]) / total)}% of the total.`
}

function refusal({ refused, part }: WeightsRefused): string {
  const about = PARTS.find((known) => known.part === part)
  return about === undefined ? refused : `${refused}: ${about.label}`
}

function sameWeights(one: Weights, other: Weights): boolean {
  return PARTS.every(({ part }) => one[part] === other[part])
}
