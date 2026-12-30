import { useAuth } from '@clerk/react'
import { useEffect, useId, useRef, useState } from 'react'
import { failed, type GetToken, type NoAnswer, type Refused, whyNot } from '../../api/request.ts'
import {
  fetchResume,
  LONGEST_ARRIVAL_MS,
  removeResume,
  uploadResume,
  type Resume,
} from '../../api/resume.ts'
import { MAX_RESUME_BYTES } from '../../api/serviceLimits.ts'
import { Confirm } from '../controls/Confirm.tsx'
import { focusHere } from '../controls/focusHere.ts'
import { showKeepingFocus } from '../controls/showKeepingFocus.ts'
import { PartHeading } from '../panel/PartHeading.tsx'
import { PAGE_PARTS } from '../panel/partsOfThePage.ts'
import { timeText } from '../wording/timeText.ts'
import { ResumeTextCheck } from './ResumeTextCheck.tsx'

// How every PDF file starts, which the backend checks too.
const PDF_SIGNATURE = '%PDF-'

const KILOBYTE = 1024
const MEGABYTE = 1024 * 1024

const LOADING = 'Loading your resume…'
const NOT_LOADED = 'Could not load your resume.'
const READING_BUSY = 'The service is busy reading resumes. Try again in a minute.'
const TOO_SLOW =
  'Your resume was not uploaded: it took too long to arrive. A smaller file may work.'
// Of a change that had no answer and is not there yet: it may still be under way.
const NOT_UPLOADED_YET = 'Your resume is not uploaded yet. Try again.'
const NOT_REMOVED_YET = 'Your resume is not removed yet. Try again.'
const UPLOAD_UNSURE =
  'Could not tell whether your resume was uploaded. Try again: it is safe to upload it twice.'
const REMOVAL_UNSURE =
  'Could not tell whether your resume was removed. Try again: it is safe to press twice.'

/** A change that takes the resume's text, and what is asked before it takes words of the person's own. */
type Change = 'remove' | 'replace'
const QUESTIONS: Record<Change, string> = {
  remove: 'Remove your resume? Its text goes with it, with anything you corrected or typed there.',
  replace:
    'Replace your resume? The new file’s text takes the place of this one, and anything you corrected or typed there is lost.',
}
const YES: Record<Change, string> = { remove: 'Remove it', replace: 'Replace it' }

type Loading =
  | { kind: 'loading' }
  | { kind: 'loaded'; resume: Resume | null }
  | { kind: 'failed'; why: NoAnswer }

/** What the status line says, and whether a request is out. */
type Shown =
  | { kind: 'idle' }
  | { kind: 'checking' }
  | { kind: 'uploading' }
  | { kind: 'removing' }
  | { kind: 'said'; message: string }

/**
 * The signed-in person's resume: loads it once on mount, and again with Retry
 * where that failed, which hands focus to the heading. It shows its size and
 * when it was uploaded, and uploads a chosen PDF or removes the one held. The
 * service reads the file once and keeps its text alone, which is said before the
 * person chooses. Below a resume held, the text read from it, for the person to check.
 * `onChange` hears of each upload, removal and saved text, which can change
 * what the interview is missing.
 *
 * Removing or replacing it asks first only where its text may hold words the
 * person corrected or typed, which the file could not give back.
 *
 * Invariant: at most one of the panel's own requests is out at a time, and
 * what is shown after one answers is what the backend recorded. A change that
 * had no answer may have been made, so the resume is read before anything is
 * said of it. While one is out the buttons are held with aria-disabled and
 * guarded handlers rather than disabled, which would drop keyboard focus to the
 * page.
 */
export function ResumePanel({ onChange }: { onChange?: () => void }) {
  const { getToken } = useAuth()
  const [loading, setLoading] = useState<Loading>({ kind: 'loading' })
  // Whether the read that Retry asked for is out, and how many were asked for, by
  // it or by the text's own Retry, which runs the loading effect again.
  const [retrying, setRetrying] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const [chosen, setChosen] = useState<File | null>(null)
  const [shown, setShown] = useState<Shown>({ kind: 'idle' })
  const requestController = useRef<AbortController | null>(null)
  // The read of the resume, which a change to it gives up as it is sent, and not
  // before: it would show the resume as it was, and a change not sent alters nothing.
  const readController = useRef<AbortController | null>(null)
  // Whether the text may hold the person's own words, as its check tells, and the
  // change that waits for them to say so.
  const [ownWords, setOwnWords] = useState(true)
  const [asking, setAsking] = useState<Change | null>(null)
  const section = useRef<HTMLElement>(null)
  const heading = useRef<HTMLHeadingElement>(null)
  const chooser = useRef<HTMLInputElement>(null)
  const held =
    shown.kind === 'checking' || shown.kind === 'uploading' || shown.kind === 'removing'
  const chooserId = useId()
  const keptId = useId()
  const copiesId = useId()

  useEffect(() => {
    const controller = new AbortController()
    readController.current = controller
    void fetchResume(getToken, controller.signal).then((read) => {
      // An aborted load belongs to an effect that has been cleaned up; see
      // ServiceStatus for why its answer must not be shown.
      if (read === 'aborted') {
        return
      }
      setRetrying(false)
      if (failed(read)) {
        // Read again for its text, the resume on the page stays, with why that failed.
        setLoading((before) => (before.kind === 'loaded' ? before : { kind: 'failed', why: read }))
        return
      }
      // The Retry that asked, here or beside the text, may go with focus on it.
      showKeepingFocus(heading.current, () => {
        setLoading({ kind: 'loaded', resume: read.resume })
        if (read.resume === null) {
          // There is nothing left to replace or remove.
          setAsking(null)
        }
      })
    })
    return () => {
      controller.abort()
    }
  }, [getToken, attempt])

  function retry(): void {
    if (!retrying) {
      setRetrying(true)
      setAttempt((count) => count + 1)
    }
  }

  // A request still out when the panel goes has nobody to tell.
  useEffect(
    () => () => {
      requestController.current?.abort()
    },
    [],
  )

  function begin(kind: 'checking' | 'removing'): AbortSignal {
    const controller = new AbortController()
    requestController.current = controller
    setShown({ kind })
    return controller.signal
  }

  function say(message: string): void {
    setShown({ kind: 'said', message })
  }

  async function upload(resume: Resume | null): Promise<void> {
    if (held) {
      return
    }
    if (chosen === null) {
      say('Choose a PDF first')
      return
    }
    // Read from the file itself, not its name or the type the browser guessed.
    if (chosen.size > MAX_RESUME_BYTES) {
      // Said at once, before the file goes up a slow line for nothing.
      say(`A resume can be at most ${MAX_RESUME_BYTES / MEGABYTE} MB`)
      return
    }
    const file = chosen
    const signal = begin('checking')
    let startsRight: boolean
    try {
      startsRight = await startsAsAPdf(file)
    } catch {
      // The browser cannot read a file that changed or went on disk after it
      // was chosen, until it is chosen again.
      say('Could not read that file; choose it again')
      return
    }
    if (!startsRight) {
      say('That file is not a PDF')
      return
    }
    if (resume !== null && ownWords && asking !== 'replace') {
      setShown({ kind: 'idle' })
      setAsking('replace')
      return
    }
    readController.current?.abort()
    setShown({ kind: 'uploading' })
    const began = performance.now()
    const sent = await uploadResume(getToken, file, signal)
    // The answer that a file came too slowly may not reach a browser that is
    // still sending it.
    const slow = performance.now() - began >= LONGEST_ARRIVAL_MS
    const uploaded =
      sent === 'unknown'
        ? await uploadedAfterAll(getToken, signal, file, resume, slow ? TOO_SLOW : NOT_UPLOADED_YET)
        : sent
    if (uploaded === 'aborted') {
      return
    }
    if (uploaded === 'busy') {
      say(READING_BUSY)
      return
    }
    if (uploaded === 'too slow') {
      say(TOO_SLOW)
      return
    }
    if (failed(uploaded)) {
      say(whyNot(uploaded, 'Could not upload your resume'))
      return
    }
    // The question leaves the page, with the button that holds focus.
    showKeepingFocus(heading.current, () => {
      setLoading({ kind: 'loaded', resume: uploaded.resume })
      setAsking(null)
    })
    // A file chosen while this one went up is kept, to be sent next.
    setChosen((current) => (current === file ? null : current))
    if (chooser.current?.files?.[0] === file) {
      chooser.current.value = ''
    }
    say('Resume uploaded')
    onChange?.()
  }

  async function remove(): Promise<void> {
    if (held) {
      return
    }
    if (ownWords && asking !== 'remove') {
      setShown({ kind: 'idle' })
      setAsking('remove')
      return
    }
    readController.current?.abort()
    const signal = begin('removing')
    const sent = await removeResume(getToken, signal)
    const removal = sent === 'unknown' ? await removedAfterAll(getToken, signal) : sent
    if (removal === 'aborted') {
      return
    }
    if (failed(removal)) {
      say(whyNot(removal, 'Could not remove your resume'))
      return
    }
    setLoading({ kind: 'loaded', resume: null })
    setAsking(null)
    say('Resume removed')
    onChange?.()
    // The Remove button goes with the resume, and would take focus with it.
    if (focusHere(section.current)) {
      chooser.current?.focus()
    }
  }

  return (
    <section ref={section} aria-labelledby={PAGE_PARTS.resume.id}>
      <PartHeading part={PAGE_PARTS.resume} ref={heading} />
      {loading.kind !== 'loaded' && (
        <p role="status">{loading.kind === 'loading' || retrying ? LOADING : ''}</p>
      )}
      {loading.kind === 'failed' && (
        <>
          <p role="alert">{retrying ? '' : whyNot(loading.why, NOT_LOADED)}</p>
          <button type="button" aria-disabled={retrying} onClick={retry}>
            Retry <span className="visually-hidden">resume</span>
          </button>
        </>
      )}
      {loading.kind === 'loaded' && (
        <>
          <p>
            {loading.resume === null
              ? 'No resume yet'
              : `${sizeOf(loading.resume.sizeBytes)}, uploaded ${timeText(loading.resume.uploadedAt)}`}
          </p>
          <p id={keptId}>The service keeps the text of your resume, not the file.</p>
          <label htmlFor={chooserId}>Choose a PDF</label>{' '}
          <input
            id={chooserId}
            ref={chooser}
            type="file"
            accept="application/pdf,.pdf"
            aria-describedby={keptId}
            aria-disabled={held}
            onChange={(event) => {
              // aria-disabled does not stop a file input opening, so a choice
              // made while a request is out is taken too: what the input
              // shows is what is sent next.
              setChosen(event.target.files?.[0] ?? null)
              if (!held) {
                setShown({ kind: 'idle' })
                setAsking(null)
              }
            }}
          />{' '}
          {asking === null ? (
            <>
              <button
                type="button"
                aria-disabled={held}
                onClick={() => {
                  void upload(loading.resume)
                }}
              >
                {loading.resume === null ? 'Upload' : 'Replace'}{' '}
                <span className="visually-hidden">resume</span>
              </button>{' '}
              {loading.resume !== null && (
                <button
                  type="button"
                  aria-describedby={copiesId}
                  aria-disabled={held}
                  onClick={() => {
                    void remove()
                  }}
                >
                  Remove <span className="visually-hidden">resume</span>
                </button>
              )}
            </>
          ) : (
            <Confirm
              key={asking}
              question={QUESTIONS[asking]}
              yes={YES[asking]}
              about="your resume"
              held={held}
              // The status line below says how the change went.
              problem=""
              onYes={() => {
                void (asking === 'remove' ? remove() : upload(loading.resume))
              }}
              onKeep={() => {
                showKeepingFocus(heading.current, () => {
                  setAsking(null)
                  setShown({ kind: 'idle' })
                })
              }}
            />
          )}
          {loading.resume !== null && (
            <p id={copiesId}>
              Removing or replacing it leaves any copy in your interview, briefs and tailored
              resumes until you delete those, and what your profile took from it.
            </p>
          )}
          {/* The status line stays on the page while the panel shows, and
              changes its words, which is what a screen reader announces. */}
          <p role="status">{statusLine(shown)}</p>
          {/* Keyed on the upload, so a new file is read and checked afresh. */}
          {loading.resume !== null && (
            <ResumeTextCheck
              key={loading.resume.uploadedAt.getTime()}
              held={held}
              onOwnWords={setOwnWords}
              onNoResume={() => {
                // A change that is out will show the resume as it leaves it.
                if (!held) {
                  setAttempt((count) => count + 1)
                }
              }}
              onChange={onChange}
            />
          )}
        </>
      )}
    </section>
  )
}

// What an upload that had no answer came to, by the resume there is now: the
// file sent is one of its size, uploaded at another time than the one shown.
async function uploadedAfterAll(
  getToken: GetToken,
  signal: AbortSignal,
  file: File,
  shown: Resume | null,
  notThere: string,
): Promise<{ resume: Resume } | Refused | 'aborted'> {
  const now = await fetchResume(getToken, signal)
  if (now === 'aborted') {
    return now
  }
  if (failed(now)) {
    return { refused: whyNot(now, UPLOAD_UNSURE) }
  }
  const { resume } = now
  return resume !== null &&
    resume.uploadedAt.getTime() !== shown?.uploadedAt.getTime() &&
    resume.sizeBytes === file.size
    ? { resume }
    : { refused: notThere }
}

// What a removal that had no answer came to.
async function removedAfterAll(
  getToken: GetToken,
  signal: AbortSignal,
): Promise<'removed' | Refused | 'aborted'> {
  const now = await fetchResume(getToken, signal)
  if (now === 'aborted') {
    return now
  }
  if (failed(now)) {
    return { refused: whyNot(now, REMOVAL_UNSURE) }
  }
  return now.resume === null ? 'removed' : { refused: NOT_REMOVED_YET }
}

function statusLine(shown: Shown): string {
  switch (shown.kind) {
    case 'idle':
    case 'checking':
      return ''
    case 'uploading':
      return 'Uploading and reading your resume…'
    case 'removing':
      return 'Removing your resume…'
    case 'said':
      return shown.message
  }
}

async function startsAsAPdf(file: File): Promise<boolean> {
  const head = await file.slice(0, PDF_SIGNATURE.length).arrayBuffer()
  return new TextDecoder('latin1').decode(head) === PDF_SIGNATURE
}

// Kilobytes under a megabyte, as whole numbers and never 0; megabytes with
// one decimal from there. Binary units, as the 5 MB cap is.
function sizeOf(bytes: number): string {
  if (bytes < MEGABYTE) {
    return `${Math.max(1, Math.floor(bytes / KILOBYTE))} KB`
  }
  return `${(bytes / MEGABYTE).toFixed(1)} MB`
}
