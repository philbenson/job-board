import { useAuth } from '@clerk/react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { fetchProfile, type ProfileBody } from '../../api/profile.ts'
import { failed, type NoAnswer, whyNot } from '../../api/request.ts'
import { PartHeading } from '../panel/PartHeading.tsx'
import { PAGE_PARTS } from '../panel/partsOfThePage.ts'
import { whenVisible } from '../panel/whenVisible.ts'
import { RATING_STARTS } from '../wording/ratingStarts.ts'
import { CompaniesPart } from './CompaniesPart.tsx'
import { DealBreakersPart } from './DealBreakersPart.tsx'
import { GapsPart } from './GapsPart.tsx'
import { NearbyTitlesPart } from './NearbyTitlesPart.tsx'
import { OwnRulesPart } from './OwnRulesPart.tsx'
import { PayPart } from './PayPart.tsx'
import { PlacesPart } from './PlacesPart.tsx'
import { SkillsPart } from './SkillsPart.tsx'
import { TargetTitlesPart } from './TargetTitlesPart.tsx'
import type { ProfileReads } from './useProfilePart.ts'

type Loading =
  | { kind: 'loading' }
  | { kind: 'failed'; why: NoAnswer }
  | { kind: 'loaded'; profile: ProfileBody }

const NOT_REFRESHED =
  'Could not load the interviewer’s latest saves. Reload the page to see them; that loses anything not yet saved on the page.'

/**
 * The signed-in person's profile: loads it once on mount, then shows each
 * section as its own part, with its own editors and its own Save. Parts save
 * apart, so one part's save never holds or changes another.
 *
 * `saves` counts the interviewer's saves the page has heard of. Each new
 * count reads the profile again, and so does each return of the page into
 * view, a newer read aborting an older. A read hands every part its section
 * as now stored with the read's number, counted when it was sent, for the
 * part to take or, when it holds unsaved edits or the read was sent before its
 * last save answered, to leave. A part with a save out settles which once that
 * save has answered.
 *
 * A save replaces its whole section, so without the read on return a page
 * left open would save an old list over one saved elsewhere since. Two pages
 * in view at once, or a save pressed before this read has answered, can still
 * replace a newer list, since the service takes the last save without asking
 * what it replaces.
 */
export function ProfilePanel({ saves = 0 }: { saves?: number }) {
  const { getToken } = useAuth()
  const [loading, setLoading] = useState<Loading>({ kind: 'loading' })
  // Numbers each read after the first as it is sent, the first load being 0.
  const sent = useRef(0)
  // The number of the newest read that answered; a newer read aborts an
  // older, so it only grows.
  const [version, setVersion] = useState(0)
  const newestSent = useCallback(() => sent.current, [])
  const reads: ProfileReads = useMemo(() => ({ version, newestSent }), [version, newestSent])
  // Whether the newest read failed with a save of the interviewer's unshown.
  const [missed, setMissed] = useState(false)
  // The read in flight, first or later; a newer one aborts it.
  const reading = useRef<AbortController | null>(null)
  const seenSaves = useRef(saves)
  // Whether the interviewer has saved since the last read that answered. A
  // read on return may replace the one made for that save and then fail.
  const owed = useRef(false)

  useEffect(() => {
    const controller = new AbortController()
    reading.current = controller
    void fetchProfile(getToken, controller.signal).then((read) => {
      // An aborted load belongs to an effect that has been cleaned up; see
      // ServiceStatus for why its answer must not be shown.
      if (read === 'aborted') {
        return
      }
      setLoading(
        failed(read) ? { kind: 'failed', why: read } : { kind: 'loaded', profile: read.profile },
      )
    })
    return () => {
      reading.current?.abort()
    }
  }, [getToken])

  const readAgain = useCallback((): void => {
    sent.current += 1
    const number = sent.current
    reading.current?.abort()
    const controller = new AbortController()
    reading.current = controller
    void fetchProfile(getToken, controller.signal).then((read) => {
      if (read === 'aborted') {
        return
      }
      if (failed(read)) {
        // A first load this read replaced has failed with it.
        setLoading((was) => (was.kind === 'loading' ? { kind: 'failed', why: read } : was))
        // Nobody asked for a read on return, so its failure alone is not
        // worth saying.
        setMissed(owed.current)
        return
      }
      owed.current = false
      setMissed(false)
      setLoading({ kind: 'loaded', profile: read.profile })
      setVersion(number)
    })
  }, [getToken])

  useEffect(() => {
    if (saves === seenSaves.current) {
      return
    }
    seenSaves.current = saves
    owed.current = true
    readAgain()
  }, [saves, readAgain])

  useEffect(() => whenVisible(readAgain), [readAgain])

  return (
    <section aria-labelledby={PAGE_PARTS.profile.id}>
      <PartHeading part={PAGE_PARTS.profile} />
      {/* Stays on the page, changing its words, which a screen reader announces. */}
      <p role="status">
        {loading.kind === 'loading'
          ? 'Loading your profile…'
          : loading.kind === 'loaded' && missed
            ? NOT_REFRESHED
            : ''}
      </p>
      {loading.kind === 'failed' && (
        <p role="alert">
          {whyNot(loading.why, 'Could not load your profile. Reload the page to try again.')}
        </p>
      )}
      {loading.kind === 'loaded' && (
        <>
          <p>Scoring reads every section. {RATING_STARTS}</p>
          <TargetTitlesPart stored={loading.profile.target_titles} reads={reads} />
          <NearbyTitlesPart stored={loading.profile.title_range} reads={reads} />
          <PlacesPart stored={loading.profile.places} reads={reads} />
          <PayPart stored={loading.profile.pay} reads={reads} />
          <SkillsPart stored={loading.profile.skills} reads={reads} />
          <GapsPart stored={loading.profile.gaps} reads={reads} />
          <DealBreakersPart stored={loading.profile.deal_breakers} reads={reads} />
          <CompaniesPart stored={loading.profile.companies} reads={reads} />
          <OwnRulesPart stored={loading.profile.own_rules} reads={reads} />
        </>
      )}
    </section>
  )
}
