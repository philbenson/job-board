import { useAuth } from '@clerk/react'
import { useEffect, useId, useRef, useState } from 'react'
import { failed, type GetToken, type Outcome, whyNot } from '../../api/request.ts'
import {
  fetchResumeText,
  saveResumeText,
  type ReadState,
  type ResumeText,
  type TextSave,
} from '../../api/resumeText.ts'
import { MAX_RESUME_PAGES, MAX_RESUME_TEXT_LENGTH } from '../../api/serviceLimits.ts'
import { resumeAsStored } from '../controls/storedText.ts'
import { useAskBeforeLeaving } from '../controls/useAskBeforeLeaving.ts'
import { whyNothingHappens } from '../controls/whyNothingHappens.ts'
import { lengthOf } from '../wording/textAndNumbers.ts'
import { timeText } from '../wording/timeText.ts'

const LOADING = 'Loading your resume’s text…'
const SAVING = 'Saving your resume’s text…'
const SAVED = 'Saved.'
const NOT_LOADED = 'Could not load your resume’s text.'
const NOT_SAVED = 'Could not save your resume’s text. Try again.'
const UNSURE =
  'Could not tell whether your resume’s text was saved. Save it again: it is safe to press twice.'
const NO_RESUME =
  'You have no resume any more. Press Retry to bring this part of the page up to date.'
const GONE =
  'You have no resume any more, so there is nothing to save this to. Copy what you want to keep, then load the page again.'
const REPLACED =
  'Your resume was replaced since this text was read. Copy what you want to keep, then reload the page to check the new text.'

/** What the status line says of a text until it is checked, by how reading the file went. */
const READ_LINES: Record<NonNullable<ReadState> | 'none', string> = {
  found:
    'Here is the text read from your resume. Check it, put anything out of order back in order, and save it.',
  cut: `Your resume is longer than ${MAX_RESUME_TEXT_LENGTH.toLocaleString('en-US')} characters or ${MAX_RESUME_PAGES} pages, so only its start is here. Check it and save.`,
  none_found:
    'No text could be read from your resume; it may be a scanned image. Type or paste its text here and save it.',
  failed: 'Your resume’s text could not be read. Type or paste its text here and save it.',
  none: 'This resume was uploaded before its text was read. Upload it again to read its text, or type or paste it here and save it.',
}

/**
 * The text read from the signed-in person's resume, for them to check,
 * correct or type in, and save. Reads it once on mount, and again with Retry
 * where it could not load, which hands focus to the heading; the resume panel
 * keys it on the upload time, so a new file mounts a new one. `onChange`
 * hears of each text saved, which can change what the interview is missing.
 * `onOwnWords` hears whether the text, saved or not, may hold words of the
 * person's own, which the panel asks about before the resume goes: false only
 * once the text is known to be as it was read. `onNoResume` hears of a Retry
 * after an answer that there is no resume, for the panel to read that again: the
 * text alone could be asked for without end. `held` is set while the panel
 * replaces or removes the resume, and with it this text.
 *
 * Invariant: the save names the upload by the exact time string the read
 * gave, so a check is never kept for a file it was not read from. One
 * `role="status"` line and one `role="alert"` line stay mounted from the
 * first render, and only their words change, which is what a screen reader
 * announces. What reading the file gave is said until the text is checked or
 * a save fails, since it tells the person what an empty box is for. Save is held with
 * aria-disabled and a guarded handler, as the resume panel's buttons are, so
 * focus stays on it; while a save is out the box is held too, so what it shows
 * after the answer is what was saved. A save that had no answer may have been
 * made, so the text is read before anything is said of it.
 */
export function ResumeTextCheck({
  held: resumeHeld = false,
  onOwnWords,
  onNoResume,
  onChange,
}: {
  held?: boolean
  onOwnWords?: (own: boolean) => void
  onNoResume?: () => void
  onChange?: () => void
}) {
  const { getToken } = useAuth()
  const [kept, setKept] = useState<ResumeText | null>(null)
  const [text, setText] = useState('')
  // The first read of the text, or the one that Retry asked for.
  const [reading, setReading] = useState<'first' | 'retry' | null>('first')
  // Bumped by Retry, to run the loading effect again.
  const [attempt, setAttempt] = useState(0)
  // Whether the last read of the text said that there is no resume.
  const [noResume, setNoResume] = useState(false)
  const [said, setSaid] = useState('')
  const [alerted, setAlerted] = useState('')
  // Why the last press on Save did nothing, until the text changes.
  const [notTaken, setNotTaken] = useState('')
  const [saving, setSaving] = useState(false)
  const saveController = useRef<AbortController | null>(null)
  const heading = useRef<HTMLHeadingElement>(null)
  const retryButton = useRef<HTMLButtonElement>(null)
  const headingId = useId()
  const boxId = useId()
  const countId = useId()
  // As the backend stores it, which is what it counts; it stays the guard.
  const length = lengthOf(resumeAsStored(text))
  const overCap = length > MAX_RESUME_TEXT_LENGTH
  const unsaved = kept !== null && text !== (kept.text ?? '')
  const ownWords = kept === null || kept.corrected || unsaved
  const held = saving || resumeHeld
  useAskBeforeLeaving(unsaved)

  useEffect(() => {
    onOwnWords?.(ownWords)
  }, [onOwnWords, ownWords])

  useEffect(() => {
    const controller = new AbortController()
    void fetchResumeText(getToken, controller.signal).then((read) => {
      // An aborted read belongs to an effect that has been cleaned up; see
      // ServiceStatus for why its answer must not be shown.
      if (read === 'aborted') {
        return
      }
      setReading(null)
      if (read === 'no resume' || failed(read)) {
        setNoResume(read === 'no resume')
        setAlerted(read === 'no resume' ? NO_RESUME : whyNot(read, NOT_LOADED))
        return
      }
      setKept(read.resumeText)
      setText(read.resumeText.text ?? '')
      // The heading stays, so it can take focus now, before Retry goes.
      if (retryButton.current !== null && document.activeElement === retryButton.current) {
        heading.current?.focus()
      }
    })
    return () => {
      controller.abort()
    }
  }, [getToken, attempt])

  // A save still out when the check goes has nobody to tell.
  useEffect(
    () => () => {
      saveController.current?.abort()
    },
    [],
  )

  async function save(): Promise<void> {
    if (kept === null || held) {
      return
    }
    const problem = whyNothingHappens('save', length, MAX_RESUME_TEXT_LENGTH)
    setNotTaken(problem)
    if (problem !== '') {
      return
    }
    const controller = new AbortController()
    saveController.current = controller
    setSaving(true)
    setSaid(SAVING)
    setAlerted('')
    const uploadedAt = kept.uploadedAt
    const sent = await saveResumeText(getToken, text, uploadedAt, controller.signal)
    const saved =
      sent === 'unknown'
        ? await savedAfterAll(getToken, controller.signal, text, uploadedAt)
        : sent
    if (saved === 'aborted') {
      return
    }
    setSaving(false)
    if (saved === 'replaced' || saved === 'no resume' || failed(saved)) {
      setSaid('')
      if (saved === 'replaced') {
        setAlerted(REPLACED)
      } else {
        setAlerted(saved === 'no resume' ? GONE : whyNot(saved, NOT_SAVED))
      }
      return
    }
    // What the backend kept, which it cleaned.
    setKept(saved.resumeText)
    setText(saved.resumeText.text ?? '')
    setSaid(SAVED)
    onChange?.()
  }

  function retry(): void {
    if (reading === null) {
      setReading('retry')
      setAlerted('')
      setAttempt((count) => count + 1)
      if (noResume) {
        onNoResume?.()
      }
    }
  }

  let statusLine = said
  if (reading !== null) {
    statusLine = LOADING
  } else if (said === '' && alerted === '' && kept?.checkedAt === null) {
    // A checked text is the person's own, so what reading the file gave says
    // nothing about it. While the alert says why a save failed, it speaks alone.
    statusLine = READ_LINES[kept.state ?? 'none']
  }

  return (
    <section aria-labelledby={headingId}>
      <h3 id={headingId} ref={heading} tabIndex={-1}>
        Resume text
      </h3>
      <p role="status">{statusLine}</p>
      {kept?.checkedAt != null && <p>{`You checked this text on ${timeText(kept.checkedAt)}.`}</p>}
      {kept !== null && (
        <>
          <label htmlFor={boxId}>Your resume’s text</label>
          <textarea
            id={boxId}
            value={text}
            rows={20}
            aria-describedby={countId}
            // Held while a save is out, so the saved text the answer brings
            // never overwrites words typed since, and while the resume goes, so
            // none go with it; readOnly keeps focus where it is.
            readOnly={held}
            aria-disabled={held}
            onChange={(event) => {
              if (held) {
                return
              }
              setText(event.target.value)
              setNotTaken('')
              // Saved no longer holds once the text differs from what was.
              if (said === SAVED) {
                setSaid('')
              }
            }}
          />
          <p id={countId}>
            {length.toLocaleString('en-US')} of {MAX_RESUME_TEXT_LENGTH.toLocaleString('en-US')}{' '}
            characters
          </p>
          <button
            type="button"
            aria-disabled={held || overCap}
            onClick={() => {
              void save()
            }}
          >
            Save <span className="visually-hidden">text</span>
          </button>
        </>
      )}
      <p role="alert">{notTaken || alerted}</p>
      {kept === null && (alerted !== '' || reading === 'retry') && (
        <button ref={retryButton} type="button" aria-disabled={reading !== null} onClick={retry}>
          Retry <span className="visually-hidden">resume text</span>
        </button>
      )}
    </section>
  )
}

// What a save that had no answer came to, by the text there is now: one that is
// checked, and is what the backend makes of this one, is as good as this save,
// whoever made it.
async function savedAfterAll(
  getToken: GetToken,
  signal: AbortSignal,
  text: string,
  uploadedAt: string,
): Promise<Outcome<TextSave>> {
  const now = await fetchResumeText(getToken, signal)
  if (now === 'aborted' || now === 'no resume') {
    return now
  }
  if (failed(now)) {
    return { refused: whyNot(now, UNSURE) }
  }
  const { resumeText } = now
  if (resumeText.uploadedAt !== uploadedAt) {
    return 'replaced'
  }
  return resumeText.checkedAt !== null &&
    resumeAsStored(resumeText.text ?? '') === resumeAsStored(text)
    ? now
    : { refused: NOT_SAVED }
}
