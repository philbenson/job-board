import { useAuth } from '@clerk/react'
import { useEffect, useId, useRef, useState } from 'react'
import {
  fetchFilterWords,
  previewFilterWords,
  saveFilterWords,
  type FilterPreview,
} from '../../api/filters.ts'
import type { RefusedAt } from '../../api/profile.ts'
import { MAX_TITLE_LENGTH } from '../../api/profileLimits.ts'
import { failed, type NoAnswer, whyNot } from '../../api/request.ts'
import { MAX_FILTER_WORDS } from '../../api/serviceLimits.ts'
import { refusalSentence } from '../controls/refusalSentence.ts'
import { StatusLine } from '../controls/StatusLine.tsx'
import { TextListEditor } from '../controls/TextListEditor.tsx'
import { UnaddedContext, useUnaddedRefusal } from '../controls/unaddedText.ts'
import { isLost, lookedUp } from '../controls/unsureSave.ts'
import { useAskBeforeLeaving } from '../controls/useAskBeforeLeaving.ts'
import { useStatusLine } from '../controls/useStatusLine.ts'
import { whenVisible } from '../panel/whenVisible.ts'
import { noticeAnd } from '../wording/noticeText.ts'
import { FilteredList } from './FilteredList.tsx'

const NOT_LOADED = 'Could not load your words.'
const NOT_CHECKED = 'Could not check your words; your changes are still here'
const CHECKS_BUSY =
  'A check is already running. Try again in a moment; your changes are still here.'
const NOT_SAVED = 'Could not save your words; your changes are still here'
const SAVED =
  'Saved. Your list applies from the next scoring run. A posting you let back is rated in its turn, newest first.'
const KEPT_YOURS =
  'Your words were changed elsewhere while you were editing them. Save keeps your version; reloading the page shows the other one, and loses anything not yet saved on the page.'
const NO_CHANGE = 'This list would change nothing among the open postings not yet rated.'

/**
 * The words the signed-in person rules out of a title: reads them on mount,
 * and checks or saves the list as it stands on the page. Text typed and not
 * added stops both, with a line that names the box.
 *
 * Invariant: what the page says of the list is about the list shown. At most
 * one check or save is out, the part is held while it is, and any edit takes
 * the last answer off the page. After a save the list shown is the one stored,
 * unless an earlier save that had no answer lands after it, and the next reading
 * then shows that one. A save that had no answer may have been made, so the
 * words are read before anything is said of it. A later reading that brings the
 * list it sent is known for that save, not taken for a change made elsewhere.
 *
 * A save replaces the whole list, so the words are read again each time the
 * page comes back into view: one left open while another page saved would
 * otherwise save its old list over the new. An unsaved edit is kept, and the
 * page says so until the edit is saved or undone to the stored list. Two pages
 * in view at once, or a save pressed before this read has answered, can still
 * replace a newer list, since the service takes the last save without asking
 * what it replaces.
 *
 * A list that could not be read offers Retry and nothing to change: a save made
 * from an empty page would drop the words unseen. The controls are held with
 * aria-disabled and guarded handlers, so focus stays; Retry leaves the page
 * once the words load, and focus it holds goes to the heading.
 */
export function FilterWords() {
  const { getToken } = useAuth()
  // Why the words could not be read, when they could not.
  const [loading, setLoading] = useState<'loading' | 'retrying' | 'loaded' | NoAnswer>('loading')
  // Bumped by Retry, to run the loading effect again.
  const [attempt, setAttempt] = useState(0)
  const [words, setWords] = useState<string[]>([])
  // The editor's line, and the line under Check and Save.
  const [notice, setNotice] = useStatusLine()
  const [said, setSaid] = useState('')
  const [out, setOut] = useState<'check' | 'save' | null>(null)
  const [preview, setPreview] = useState<FilterPreview | null>(null)
  const asking = useRef<AbortController | null>(null)
  // The list as last read or saved, to tell an unsaved edit by; null before
  // the first read.
  const [stored, setStored] = useState<readonly string[] | null>(null)
  // Whether that list was changed elsewhere under an unsaved edit, so that a
  // save would replace words the person has not seen.
  const [overtaken, setOvertaken] = useState(false)
  // The list of the last save, while it is not known whether it was made.
  const [lost, setLost] = useState<readonly string[] | null>(null)
  // A list read and not yet taken.
  const [found, setFound] = useState<string[] | null>(null)
  const reading = useRef<AbortController | null>(null)
  const { unadded, refusal, refuses } = useUnaddedRefusal()
  const headingId = useId()
  const heading = useRef<HTMLHeadingElement>(null)
  const retryButton = useRef<HTMLButtonElement>(null)
  const held = out !== null
  useAskBeforeLeaving(stored !== null && !sameWords(words, stored))

  // A list read from the service is taken while rendering, once no check or
  // save is out, so it is judged against the list as it then stands. One that
  // is already known to be stored changes nothing.
  if (found !== null && !held) {
    setFound(null)
    if (lost !== null && sameWords(found, lost)) {
      // Edits made since are unsaved, and nobody else's list is under them.
      setLost(null)
      setStored(found)
      setOvertaken(false)
      if (sameWords(words, found)) {
        setNotice('')
        setSaid(SAVED)
      } else if (preview !== null) {
        // The check compared with the list stored before.
        setSaid('')
      }
      setPreview(null)
    } else if (stored === null || !sameWords(found, stored)) {
      const unsaved = stored !== null && !sameWords(words, stored) && !sameWords(words, found)
      setStored(found)
      setNotice('')
      setOvertaken(unsaved)
      // A check compares with the stored list, so its answer is out of date
      // either way. Any other line under an unsaved edit, that its save
      // failed say, still holds.
      if (!unsaved || preview !== null) {
        setSaid('')
      }
      setPreview(null)
      if (!unsaved) {
        setWords(found)
      }
    }
  }

  useEffect(() => {
    function read(): void {
      reading.current?.abort()
      const controller = new AbortController()
      reading.current = controller
      void fetchFilterWords(getToken, controller.signal).then((answer) => {
        // An aborted read was replaced by a newer one or a save, or belongs to
        // an effect that has been cleaned up.
        if (answer === 'aborted') {
          return
        }
        if (failed(answer)) {
          // Nobody asked for a read after the list loaded, so one that fails
          // says nothing.
          setLoading((was) => (was === 'loaded' ? was : answer))
        } else {
          setLoading('loaded')
          setFound(answer.words)
          // The heading stays, so it can take focus now, before Retry goes.
          if (retryButton.current !== null && document.activeElement === retryButton.current) {
            heading.current?.focus()
          }
        }
      })
    }

    read()
    const stop = whenVisible(read)
    return () => {
      stop()
      reading.current?.abort()
    }
  }, [getToken, attempt])

  function retry(): void {
    if (!failed(loading)) {
      return
    }
    setLoading('retrying')
    setAttempt((count) => count + 1)
  }

  // A check or save still out when the part goes has nobody to tell.
  useEffect(
    () => () => {
      asking.current?.abort()
    },
    [],
  )

  /**
   * Whether text typed and not added stops a check or a save; if so, says why
   * in place of the last answer.
   */
  function refused(act: 'check' | 'save'): boolean {
    if (!refuses(act)) {
      return false
    }
    setNotice('')
    setSaid('')
    setPreview(null)
    return true
  }

  function sentence(failure: NoAnswer | RefusedAt, otherwise: string): string {
    return typeof failure === 'object'
      ? refusalSentence(failure.refused, failure.at, { words })
      : whyNot(failure, otherwise)
  }

  function start(what: 'check' | 'save'): AbortSignal {
    const controller = new AbortController()
    asking.current = controller
    setOut(what)
    setNotice('')
    setSaid('')
    setPreview(null)
    return controller.signal
  }

  async function check(): Promise<void> {
    if (held || refused('check')) {
      return
    }
    const checked = await previewFilterWords(getToken, words, start('check'))
    if (checked === 'aborted') {
      return
    }
    setOut(null)
    if (checked === 'busy') {
      setSaid(CHECKS_BUSY)
    } else if (failed(checked)) {
      setSaid(sentence(checked, NOT_CHECKED))
    } else {
      setPreview(checked)
      setSaid(foundLine(checked))
    }
  }

  async function save(): Promise<void> {
    if (held || refused('save')) {
      return
    }
    setLost(null)
    const signal = start('save')
    const sent = await saveFilterWords(getToken, words, signal)
    const saved =
      sent === 'unknown'
        ? await lookedUp(
            fetchFilterWords(getToken, signal),
            (now) => sameWords(now.words, words),
            (now) => stored !== null && sameWords(now.words, stored),
            NOT_SAVED,
          )
        : sent
    if (saved === 'aborted') {
      return
    }
    setOut(null)
    if (isLost(saved)) {
      setLost(words)
      setSaid(saved.lost)
    } else if (failed(saved)) {
      setSaid(sentence(saved, NOT_SAVED))
    } else {
      // A list read while the save was out may be the one it replaced.
      reading.current?.abort()
      setFound(null)
      setStored(saved.words)
      setWords(saved.words)
      setOvertaken(false)
      setSaid(SAVED)
    }
  }

  return (
    <section aria-labelledby={headingId}>
      <h3 id={headingId} ref={heading} tabIndex={-1}>
        Words that rule a title out
      </h3>
      {/* Each line stays on the page and changes its words, which is what a
          screen reader announces. */}
      <p role="status">
        {loading === 'loading' || loading === 'retrying' ? 'Loading your words…' : ''}
      </p>
      <p role="alert">{failed(loading) ? whyNot(loading, NOT_LOADED) : ''}</p>
      {(failed(loading) || loading === 'retrying') && (
        <button
          ref={retryButton}
          type="button"
          aria-disabled={loading === 'retrying'}
          onClick={retry}
        >
          Retry <span className="visually-hidden">words</span>
        </button>
      )}
      {loading === 'loaded' && (
        <>
          <p>
            Each is matched as whole words against the part of a title that names the role, and
            against a level or a kind of contract that stands alone before it, as in “Senior -
            Nurse” but not in “6 Month Contract - Nurse”. A team or a place named after the role
            drops nothing, nor does one named before it, unless the search does not know the role:
            “Sales - Barista” is read as “Sales”. A plural and a common short form count as the word
            itself, so “senior” drops “Sr.” too. A posting for one of your target or nearby titles
            is never dropped by these words.
          </p>
          <UnaddedContext value={unadded}>
            <TextListEditor
              items={words}
              onChange={(next) => {
                setWords(next)
                if (stored !== null && sameWords(next, stored)) {
                  setOvertaken(false)
                }
                setNotice('')
                setSaid('')
                setPreview(null)
              }}
              onNotice={setNotice}
              held={held}
              inputLabel="Add a word or phrase"
              itemNoun="word"
              listLabel="Your words"
              oneNoun="A word"
              pluralNoun="words"
              cap={MAX_FILTER_WORDS}
              maxLength={MAX_TITLE_LENGTH}
              emptyText="No words yet, so no title is ruled out by one."
            />
          </UnaddedContext>
          <StatusLine
            words={overtaken ? noticeAnd(KEPT_YOURS, notice.words) : notice.words}
            times={notice.times}
          />
          {/* Named for the list, after the word each shows, as a profile part's Save is. */}
          <button type="button" aria-disabled={held} onClick={() => void check()}>
            Check <span className="visually-hidden">words</span>
          </button>{' '}
          <button type="button" aria-disabled={held} onClick={() => void save()}>
            Save <span className="visually-hidden">words</span>
          </button>
          <StatusLine
            words={
              out === 'check' ? 'Checking…' : out === 'save' ? 'Saving…' : refusal.words || said
            }
            times={refusal.times}
          />
          {preview !== null && <PreviewLists preview={preview} />}
        </>
      )}
    </section>
  )
}

function PreviewLists({ preview: { drops, lets_back: letsBack } }: { preview: FilterPreview }) {
  return (
    <>
      {drops.total > 0 && (
        <>
          <h4>Would be dropped</h4>
          <FilteredList
            label="Would be dropped, newest first"
            which="the newest"
            list="this list"
            filtered={drops}
          />
        </>
      )}
      {letsBack.total > 0 && (
        <>
          <h4>Would come back</h4>
          <FilteredList
            label="Would come back, newest first"
            which="the newest"
            list="your saved list"
            filtered={letsBack}
          />
        </>
      )}
    </>
  )
}

/** What a check found, in one line. */
function foundLine({ drops, lets_back: letsBack }: FilterPreview): string {
  if (drops.total === 0 && letsBack.total === 0) {
    return NO_CHANGE
  }
  if (drops.total === 0) {
    return `This list would let ${counted(letsBack.total)} back.`
  }
  const more = `This list would drop ${drops.total} more ${drops.total === 1 ? 'posting' : 'postings'}`
  return letsBack.total === 0 ? `${more}.` : `${more} and let ${letsBack.total} back.`
}

function sameWords(one: readonly string[], other: readonly string[]): boolean {
  return JSON.stringify(one) === JSON.stringify(other)
}

function counted(postings: number): string {
  return postings === 1 ? '1 posting' : `${postings} postings`
}
