import { useAuth } from '@clerk/react'
import { useEffect, useRef, useState } from 'react'
import {
  fetchSection,
  holdsSent,
  saveSection,
  type SectionBody,
  type SectionRoute,
  type StoredSection,
} from '../../api/profile.ts'
import { failed, whyNot } from '../../api/request.ts'
import { refusalSentence, type Named } from '../controls/refusalSentence.ts'
import { isLost, lookedUp } from '../controls/unsureSave.ts'
import { useAskBeforeLeaving } from '../controls/useAskBeforeLeaving.ts'
import { type StatusWords, useStatusLine } from '../controls/useStatusLine.ts'
import { noticeAnd } from '../wording/noticeText.ts'

/**
 * The notice line's words when a section being edited was saved or deleted
 * elsewhere. The page cannot tell who did it: the interviewer may run on
 * another page.
 */
export const KEPT_YOURS =
  'This section was changed elsewhere while you were editing it, by you or the interviewer. Save keeps your version; reloading the page shows the other one, and loses anything not yet saved on the page.'

/**
 * The profile panel's reads after its first: `version` numbers the read the
 * stored sections came from, counted when it was sent, and `newestSent` the
 * newest read sent so far.
 */
export type ProfileReads = { version: number; newestSent: () => number }

/** What the line under Save says; nothing until a save has been tried. */
type SaveShown =
  | { kind: 'idle' }
  | { kind: 'saving' }
  | { kind: 'said'; message: string }

/** One part's save, its two lines, and whether it has been answered. */
export type ProfilePart<Route extends SectionRoute> = {
  /** A save is out: every control in the part changes nothing. */
  held: boolean
  /** Whether the section is stored: false until it is first saved, by any visit, and once it is deleted. */
  answered: boolean
  /** The editors' notice line, which also says a section was changed elsewhere. */
  notice: StatusWords
  /** The save's line. */
  saveLine: string
  /** Puts a notice on the editors' line, as an editor adds an item or refuses to. */
  say: (notice: string) => void
  /** Clears both lines, for a Save that sends nothing and says why itself. */
  clearLines: () => void
  /**
   * Applies an edit, unless held; an edit makes both lines out of date, so
   * it clears them, but not that the section was changed elsewhere: Save would
   * still replace that change.
   */
  edit: (apply: () => void) => void
  /**
   * Sends `body` whole, unless held. `named` says what a refusal pointing
   * into the body names; the section the backend answers goes to `take`.
   */
  send: (body: SectionBody<Route>, named: Named<SectionBody<Route>>) => void
}

/**
 * The save of one section, kept apart from every other part's: its own
 * request, aborted when the part goes, and its own lines. `stored` is the
 * section as the profile panel last read it, and `reads` numbers the panel's
 * reads after its first, made when the interviewer saves and as the page
 * comes back into view.
 * `take` shows a stored section in the part's editors: the one a save
 * answers, or one a later read brings, which it takes while rendering, so a
 * part declares the state `take` sets before it calls this hook. A later read
 * may bring null, for a section deleted since, and the part is then empty.
 * `shows` says whether the editors show a section as it is stored, or are as
 * empty as `take` leaves them for null. By it the part knows an unsaved edit,
 * so one that is undone by hand counts no more.
 *
 * Invariant: what the part shows after "Saved" is what the database holds
 * for its section, unless an earlier save that had no answer lands after it:
 * the service takes the last save to arrive, and the part shows that one at
 * the next reading. At most one of its saves is in flight, so the part
 * is held while a save is out: nothing can change what the answer will
 * replace, and Save cannot send a second body. No later read shows a section
 * older than the part's own last save: a read sent before that save answered
 * may have been served before it committed, so the part takes only reads
 * sent after. A read that answers while a save is out waits for the save's
 * answer, which settles whether it is older. Nor does a read replace what the
 * person has typed: a part with unsaved edits keeps them and says the section
 * was changed elsewhere, until its own save is stored or they are undone to the
 * section as it was last read. Those edits are nowhere but on the page, so the
 * browser asks before it is left with any.
 *
 * A save that had no answer may have been made, so the part reads its section
 * before it says anything of it. When that read does not find it, a later one
 * may, and the save is then said to have been made, not to be somebody else's.
 * The backend may keep a body in other words than were sent, which the part
 * cannot tell from somebody else's: that alone is still said to have been
 * changed elsewhere.
 */
export function useProfilePart<Route extends SectionRoute>(
  route: Route,
  stored: StoredSection<Route> | null,
  notSaved: string,
  reads: ProfileReads,
  take: (section: StoredSection<Route> | null) => void,
  shows: (section: StoredSection<Route> | null) => boolean,
): ProfilePart<Route> {
  const { getToken } = useAuth()
  const [answered, setAnswered] = useState(stored !== null)
  const [notice, say] = useStatusLine()
  const [save, setSave] = useState<SaveShown>({ kind: 'idle' })
  // Whether the section was changed elsewhere under unsaved edits, so that a
  // save of them would replace what the person has not seen.
  const [overtaken, setOvertaken] = useState(false)
  const controller = useRef<AbortController | null>(null)
  // The section as the part last heard it stored, by any read or save, so a
  // read that brings it unchanged changes nothing.
  const [known, setKnown] = useState(stored)
  const [seenVersion, setSeenVersion] = useState(reads.version)
  // The newest read sent when the part's own save last answered; 0, the
  // first load, before any save.
  const [savedAfter, setSavedAfter] = useState(0)
  // What the last save sent, while it is not known whether it was made.
  const [lost, setLost] = useState<SectionBody<Route> | null>(null)
  const held = save.kind === 'saving'
  const unsaved = !shows(known)
  useAskBeforeLeaving(unsaved)

  // A newer read of the profile, taken in render as a prop change is, so the
  // part never shows the old section beside the new version. One that comes
  // while a save is out is judged once the save has answered. After a save that
  // was stored the read is older and dropped, so a section changed elsewhere
  // just after that save landed is not shown until the next read. After one
  // that failed or was refused it counts as any other.
  if (!held && reads.version !== seenVersion) {
    setSeenVersion(reads.version)
    if (reads.version > savedAfter && !sameSection(stored, known)) {
      setKnown(stored)
      setAnswered(stored !== null)
      if (lost !== null && holdsSent(stored, lost)) {
        setLost(null)
        setOvertaken(false)
        // Edits made since are unsaved, and nobody else's save is under them.
        if (shows(stored)) {
          take(stored)
          say('')
          setSave({ kind: 'said', message: 'Saved' })
        }
      } else if (unsaved && !shows(stored)) {
        // The save's line still holds: that the last save failed, say.
        say('')
        setOvertaken(true)
      } else {
        take(stored)
        setOvertaken(false)
        // Both lines spoke of what the part showed before.
        clearLines()
      }
    }
  }

  // Undone to what is stored, the edits stand over nobody else's change.
  if (overtaken && !unsaved) {
    setOvertaken(false)
  }

  // A save still in flight when the part goes has nobody to tell.
  useEffect(
    () => () => {
      controller.current?.abort()
    },
    [],
  )

  function edit(apply: () => void): void {
    if (held) {
      return
    }
    apply()
    clearLines()
  }

  function clearLines(): void {
    say('')
    setSave({ kind: 'idle' })
  }

  function send(body: SectionBody<Route>, named: Named<SectionBody<Route>>): void {
    if (held) {
      return
    }
    const ask = new AbortController()
    controller.current = ask
    // The notice was about the last edit; Save is a new act.
    say('')
    setSave({ kind: 'saving' })
    setLost(null)
    void sentOrFound(body, ask.signal).then((saved) => {
      if (saved === 'aborted') {
        return
      }
      if (isLost(saved)) {
        setLost(body)
        setSave({ kind: 'said', message: saved.lost })
      } else if (failed(saved)) {
        const message =
          typeof saved === 'object'
            ? refusalSentence(saved.refused, saved.at, named)
            : whyNot(saved, notSaved)
        setSave({ kind: 'said', message })
      } else {
        // Never null: the answer to a save, or a section found as it was sent.
        const section = saved.section as StoredSection<Route>
        setKnown(section)
        setSavedAfter(reads.newestSent())
        take(section)
        setOvertaken(false)
        setAnswered(true)
        setSave({ kind: 'said', message: 'Saved' })
      }
    })
  }

  // The save's answer or, when it had none, what the section is found to be.
  async function sentOrFound(body: SectionBody<Route>, signal: AbortSignal) {
    const saved = await saveSection(getToken, route, body, signal)
    if (saved !== 'unknown') {
      return saved
    }
    return lookedUp(
      fetchSection(getToken, route, signal),
      ({ section }) => holdsSent(section, body),
      ({ section }) => sameSection(section, known),
      notSaved,
    )
  }

  return {
    held,
    answered,
    notice: overtaken ? { ...notice, words: noticeAnd(KEPT_YOURS, notice.words) } : notice,
    saveLine: held ? 'Saving…' : save.kind === 'said' ? save.message : '',
    say,
    clearLines,
    edit,
    send,
  }
}

// Two reads of one section, each as the backend wrote it, so the same
// section is the same text.
function sameSection(one: unknown, other: unknown): boolean {
  return JSON.stringify(one) === JSON.stringify(other)
}
