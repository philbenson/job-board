import { useAuth } from '@clerk/react'
import { useEffect, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import type { ModelProvider } from '../../api/modelProviders.ts'
import { deleteMyData } from '../../api/myData.ts'
import type { NoAnswer } from '../../api/request.ts'
import { Confirm } from '../controls/Confirm.tsx'
import { OutsideLink } from '../controls/OutsideLink.tsx'
import { PartHeading } from '../panel/PartHeading.tsx'
import { PAGE_PARTS } from '../panel/partsOfThePage.ts'

// What is typed into another panel and not saved is known to that panel alone,
// so the question warns of it always.
const QUESTION =
  'Delete all of this? It cannot be undone. Anything you have typed and not saved is lost too.'
const MAY_BE_DELETED =
  'The service did not say that it was done, so your data may have been deleted or not, and the ' +
  'deletion may still be under way.'
const PRESS_AGAIN = `${MAY_BE_DELETED} Pressing “Delete everything” again is safe, and finishes it.`
const NO_ANSWER: Record<NoAnswer, string> = {
  'signed-out':
    'Nothing was deleted: you are signed out. Sign in again, then delete your data.',
  'not-sent': 'Nothing was deleted: the service could not be asked. Try again.',
  'page-too-old': PRESS_AGAIN, // said of reads alone
  unknown: PRESS_AGAIN,
}
// Once a try had no answer, a later one that was refused or never sent says
// nothing of what that one did.
const NO_ANSWER_AFTER_UNKNOWN: Record<NoAnswer, string> = {
  'signed-out':
    `${MAY_BE_DELETED} You are signed out. Sign in again, then delete your data again: that is ` +
    'safe, and finishes it.',
  'not-sent': PRESS_AGAIN,
  'page-too-old': PRESS_AGAIN,
  unknown: PRESS_AGAIN,
}

/** Whether the question is asked, what became of the last try, and whether one is out. */
type Shown = { kind: 'closed' } | { kind: 'asking'; problem: string } | { kind: 'deleting' }

/**
 * Deletes everything the service keeps of the signed-in person, once they have
 * read what goes and what stays and have said yes to it. `provider` is whose key
 * is saved, or null where none is known, and then no page is linked for it.
 *
 * `onBegin` is called before anything is sent, for the rest of the page to stop
 * asking the service: a request that landed after the deletion would make the
 * person's row anew. `onDeleted` is called once the service has said it is
 * done, and `onKeep` when the person decides against it, before a try or after
 * one that failed.
 */
export function DeleteMyDataPanel({
  provider,
  onBegin,
  onKeep,
  onDeleted,
}: {
  provider: ModelProvider | null
  onBegin: () => void
  onKeep: () => void
  onDeleted: () => void
}) {
  const { getToken } = useAuth()
  const [shown, setShown] = useState<Shown>({ kind: 'closed' })
  const askButton = useRef<HTMLButtonElement>(null)
  const request = useRef<AbortController>(null)
  // Whether some try of this panel had no answer. It stays true when the question
  // is closed and asked again.
  const mayBeDeleted = useRef(false)

  // A deletion still out when the panel goes is not called back; only its
  // answer has nobody to tell.
  useEffect(
    () => () => {
      request.current?.abort()
    },
    [],
  )

  async function deleteEverything(): Promise<void> {
    const controller = new AbortController()
    request.current = controller
    setShown({ kind: 'deleting' })
    onBegin()
    const deletion = await deleteMyData(getToken, controller.signal)
    if (deletion === 'aborted') {
      return
    }
    if (deletion === 'deleted') {
      onDeleted()
      return
    }
    if (deletion === 'unknown') {
      mayBeDeleted.current = true
    }
    // The service's own "not deleted yet" is true whatever an earlier try did.
    const sentences = mayBeDeleted.current ? NO_ANSWER_AFTER_UNKNOWN : NO_ANSWER
    const problem = typeof deletion === 'string' ? sentences[deletion] : deletion.notDeleted
    setShown({ kind: 'asking', problem })
  }

  function keep(): void {
    flushSync(() => {
      setShown({ kind: 'closed' })
      onKeep()
    })
    askButton.current?.focus()
  }

  return (
    <section aria-labelledby={PAGE_PARTS.deletion.id}>
      <PartHeading part={PAGE_PARTS.deletion} />
      <p>This deletes everything the service keeps of you:</p>
      <ul>
        <li>your profile, and the interview that filled it</li>
        <li>the text of your resume</li>
        <li>
          the service’s copy of your {provider?.name ?? 'model'} key, and the counts of what it was
          used for
        </li>
        <li>
          the scores and stars of your leads, and the jobs you applied to or passed on, with
          their updates
        </li>
        <li>the record of the jobs that scoring asked about and got no score for</li>
        <li>the last question you asked about your leads, and its answer</li>
        <li>
          the briefs written about your jobs, and the resumes tailored for them, with your own
          changes
        </li>
        <li>the links you added</li>
        <li>your filter words, and the record of what was filtered out</li>
        <li>the weights your leads are ranked by</li>
      </ul>
      <p>What stays:</p>
      <ul>
        <li>
          Your sign-in account, which Clerk keeps. If this service allows it, you can delete it
          from the account menu at the top of this page. Delete your data here first: without the
          account you cannot sign in to do it. Any key you saved here would go on being used,
          and you would go on paying, until whoever runs this service deletes your data.
        </li>
        {provider === null ? (
          <li>
            Any key you saved, at the company that made it. It goes on working until you turn it
            off there. What was already sent to the model’s provider cannot be called back.
          </li>
        ) : (
          <li>
            The key itself, at {provider.name}. It goes on working until you turn it off on{' '}
            {provider.name}’s{' '}
            <OutsideLink to={provider.turn_off_page.address}>{provider.turn_off_page.name}</OutsideLink>.
            What was already sent to {provider.name}, or to the provider of a key you used before
            this one, cannot be called back.
          </li>
        )}
        <li>
          The job postings, and the job boards your links named, each with the day it was last
          linked and nothing that says you added it.
        </li>
        <li>Backup copies, which the service’s host may keep for some days.</li>
      </ul>
      {shown.kind === 'closed' ? (
        <button
          ref={askButton}
          type="button"
          onClick={() => {
            setShown({ kind: 'asking', problem: '' })
          }}
        >
          Delete my data
        </button>
      ) : (
        <Confirm
          question={QUESTION}
          yes="Delete everything"
          about="your data"
          held={shown.kind === 'deleting'}
          problem={shown.kind === 'asking' ? shown.problem : ''}
          onYes={() => {
            void deleteEverything()
          }}
          onKeep={keep}
        />
      )}
      {/* The status line stays on the page while the panel shows, and changes
          its words, which is what a screen reader announces. */}
      <p role="status">
        {shown.kind === 'deleting' && 'Deleting your data…'}
      </p>
    </section>
  )
}
