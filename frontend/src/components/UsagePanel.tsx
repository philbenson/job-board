import { useAuth } from '@clerk/react'
import { Fragment, useEffect, useId, useRef, useState } from 'react'
import {
  fetchUsage,
  USAGE_TIMEOUT_MS,
  type PricedBy,
  type Purpose,
  type UsageBody,
  type UsageLine,
  type UsageRead,
} from '../api/usage.ts'
import { withToken } from '../api/withToken.ts'
import { dayText, todayHere } from './day.ts'
import { Outside } from './Outside.tsx'

const ALL = new Intl.ListFormat('en', { type: 'conjunction' })

// Keyed by the backend's own purposes, so one it adds fails the type check here
// until the page can say what it is.
const USED_FOR: Record<Purpose, string> = {
  scoring: 'Rating postings',
  interview: 'Your interview',
  questions: 'Questions about your leads',
  briefs: 'Briefs about your leads',
  resumes: 'Resumes tailored for your jobs',
}

const LOADING = 'Loading what your key was used for…'
const NOT_LOADED = 'Could not load what your key was used for.'
const NOT_REFRESHED = 'Could not refresh what your key was used for.'

/**
 * What the signed-in person's key was used for lately, and about what it cost.
 * It reads, refreshes, fails and offers Retry as LeadsPanel does, for the
 * reasons given there: only the newest answer is shown, what is shown stays
 * until a new answer replaces it, a refresh keeps quiet, and Retry holds until
 * its answer comes. It is read again each time `changes` does, too: that is the
 * page saying that something asked on the key has just ended.
 */
export function UsagePanel({ changes = 0 }: { changes?: number }) {
  const { getToken } = useAuth()
  const [usage, setUsage] = useState<UsageBody | null>(null)
  // Whether the newest answer was a failure.
  const [failed, setFailed] = useState(false)
  // What the person is waiting on; a refresh is not it.
  const [reading, setReading] = useState<'first' | 'retry' | null>('first')
  // Bumped by Retry, to run the loading effect again.
  const [attempt, setAttempt] = useState(0)
  const headingId = useId()
  const heading = useRef<HTMLHeadingElement>(null)
  const retryButton = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    let controller: AbortController | undefined

    function load() {
      controller?.abort()
      controller = new AbortController()
      void withToken(
        getToken,
        USAGE_TIMEOUT_MS,
        controller.signal,
        fetchUsage,
        'unavailable',
      ).then((read: UsageRead) => {
        if (read === 'aborted') {
          return
        }
        setReading(null)
        setFailed(read === 'unavailable')
        if (read !== 'unavailable') {
          setUsage(read.usage)
          // The heading stays, so it can take focus now, before Retry goes.
          if (retryButton.current !== null && document.activeElement === retryButton.current) {
            heading.current?.focus()
          }
        }
      })
    }

    function loadWhenVisible() {
      if (document.visibilityState === 'visible') {
        load()
      }
    }

    load()
    document.addEventListener('visibilitychange', loadWhenVisible)
    return () => {
      document.removeEventListener('visibilitychange', loadWhenVisible)
      controller?.abort()
    }
  }, [getToken, attempt, changes])

  function retry(): void {
    if (reading !== null) {
      return
    }
    setReading('retry')
    setFailed(false)
    setAttempt((count) => count + 1)
  }

  return (
    <section aria-labelledby={headingId}>
      <h2 id={headingId} ref={heading} tabIndex={-1}>
        What your key was used for
      </h2>
      <p role="status">{reading === null ? '' : LOADING}</p>
      <p role="alert">{failed ? (usage === null ? NOT_LOADED : NOT_REFRESHED) : ''}</p>
      {(failed || reading === 'retry') && (
        <button
          ref={retryButton}
          type="button"
          aria-disabled={reading !== null}
          onClick={retry}
        >
          Retry <span className="visually-hidden">key usage</span>
        </button>
      )}
      {usage !== null && <Usage usage={usage} />}
    </section>
  )
}

/** The total, each use, what the words mean, and how far the figures can be trusted. */
function Usage({ usage }: { usage: UsageBody }) {
  const { days, lines, priced_by, counted_since } = usage
  if (lines.length === 0) {
    return (
      <p>
        {counted_since === null
          ? 'Nothing has been counted yet.'
          : `Nothing was counted in the last ${days} days.`}
      </p>
    )
  }
  return (
    <>
      <p>{totalText(usage)}</p>
      <ul>
        {lines.map((line) => (
          <li key={`${line.purpose} ${line.model}`}>
            <strong>{USED_FOR[line.purpose]}</strong>, with {line.model}: {costText(line)}.{' '}
            {countsText(line)}.
          </li>
        ))}
      </ul>
      {/* The backend's providers say how many characters a token of theirs is, 2.7 to 4, of
          the six or so that an English word takes with its space. */}
      <p>
        Read is what was sent to the model, and written is what it answered, with its thinking. A
        token is a piece of a word, in English between half and three quarters of one.
      </p>
      <p>
        {priced_by.length === 0 ? 'This' : `This is an estimate, from ${pricesText(priced_by)}. It`}{' '}
        counts only what this app asked for
        {counted_since !== null && `, since ${beganText(counted_since)}`}. A request that got no
        answer is not in it, though it may be charged for. What you pay goes by the provider’s own
        count
        {priced_by.length > 0 && (
          <>
            , on <UsagePages of={priced_by} />
          </>
        )}
        .
      </p>
    </>
  )
}

function pricesText(providers: PricedBy[]): string {
  return ALL.format(
    providers.map(
      ({ name, prices_read_on }, place) =>
        `${name}’s ${place === 0 ? 'prices ' : ''}on ${dayText(prices_read_on)}`,
    ),
  )
}

/** Where each provider shows a person what it counted itself. */
function UsagePages({ of: providers }: { of: PricedBy[] }) {
  const pages = new Map(providers.map((provider) => [provider.name, provider.usage_page]))
  return ALL.formatToParts(pages.keys()).map(({ type, value }, place) => (
    <Fragment key={place}>
      {type === 'element' ? (
        <Outside to={pages.get(value) ?? ''}>{value}’s Usage page</Outside>
      ) : (
        value
      )}
    </Fragment>
  ))
}

function totalText(usage: UsageBody): string {
  const { days, estimated_cents, some_costs_missing, counted_since } = usage
  // While counting is younger than the days asked about, the total is of less than them.
  const began = counted_since !== null && counted_since > firstOfTheLast(days) ? counted_since : null
  if (estimated_cents === null) {
    const back = began === null ? `in the last ${days} days` : `since ${beganText(began)}`
    return `What it came to ${back} is not known here.`
  }
  const back = began === null ? `In the last ${days} days` : `Since ${beganText(began)}`
  const total = `${back} it came to ${moneyText(estimated_cents)}`
  return some_costs_missing ? `${total}, without what has no price known here.` : `${total}.`
}

/** The first of the days the service answers for: today and those before it, in UTC. */
function firstOfTheLast(days: number): string {
  const first = new Date()
  first.setUTCDate(first.getUTCDate() - (days - 1))
  return first.toISOString().slice(0, 10)
}

/**
 * The first day anything was counted. The service counts days in UTC, so it can
 * be a day off from the person's own; one that has not come where they are is
 * written as their today.
 */
function beganText(countedSince: string): string {
  const today = todayHere()
  return dayText(countedSince < today ? countedSince : today)
}

function costText({ estimated_cents }: UsageLine): string {
  return estimated_cents === null ? 'no price known here' : moneyText(estimated_cents)
}

// All that was read is one figure in words, however it was priced.
function countsText(line: UsageLine): string {
  const read = line.input_tokens + line.cache_read_tokens + line.cache_write_tokens
  const requests = `${line.calls.toLocaleString('en-US')} ${line.calls === 1 ? 'request' : 'requests'}`
  return `${requests}, about ${tokensText(read)} tokens read and about ${tokensText(line.output_tokens)} written`
}

// Whole dollars from ten up, where a cent would look exact.
function moneyText(cents: number): string {
  if (cents === 0) {
    return 'less than one cent'
  }
  const dollars = twoFigures(cents) / 100
  const places = dollars < 10 ? 2 : 0
  return `about $${dollars.toLocaleString('en-US', { minimumFractionDigits: places, maximumFractionDigits: places })}`
}

function tokensText(tokens: number): string {
  return twoFigures(tokens).toLocaleString('en-US')
}

/** Rounded to its first two figures, so that no estimate looks exact: 1,234 is 1,200. */
function twoFigures(amount: number): number {
  return Number(amount.toPrecision(2))
}
