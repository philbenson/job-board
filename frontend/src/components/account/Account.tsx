import {
  ClerkFailed,
  ClerkLoading,
  Show,
  SignInButton,
  UserButton,
} from '@clerk/react'
import { useCallback, useRef, useState, type Ref } from 'react'
import { flushSync } from 'react-dom'
import type { FailureCode } from '../../api/interview.ts'
import type { Lead } from '../../api/leads.ts'
import { isKeyFailure } from '../../api/modelKey.ts'
import type { ModelProvider } from '../../api/modelProviders.ts'
import { FilteredOutPanel } from '../filters/FilteredOutPanel.tsx'
import { InterviewPanel } from '../interview/InterviewPanel.tsx'
import { jobHeading } from '../job/jobHeading.ts'
import { LeadsPanel } from '../leads/LeadsPanel.tsx'
import { LeadWeightsPanel } from '../leads/LeadWeightsPanel.tsx'
import { LinksPanel } from '../links/LinksPanel.tsx'
import { MarksPanel } from '../marks/MarksPanel.tsx'
import { ModelKeyPanel } from '../modelKey/ModelKeyPanel.tsx'
import { UsagePanel } from '../modelKey/UsagePanel.tsx'
import { OwnJobsPanel } from '../ownJobs/OwnJobsPanel.tsx'
import { PanelBoundary } from '../panel/ErrorBoundary.tsx'
import { PAGE_PARTS } from '../panel/pageParts.ts'
import { ProfilePanel } from '../profile/ProfilePanel.tsx'
import { QuestionPanel } from '../questions/QuestionPanel.tsx'
import { ResumePanel } from '../resume/ResumePanel.tsx'
import { useTyping } from '../writings/useResumes.ts'
import { AccountPanel } from './AccountPanel.tsx'
import { DataDeleted } from './DataDeleted.tsx'
import { DeleteMyDataPanel } from './DeleteMyDataPanel.tsx'
import { BackToTop, PageLinks } from './PageLinks.tsx'

/**
 * Clerk's sign-in button, or the signed-in page. Until Clerk has loaded neither shows,
 * so the area says that it is loading, or that it could not load, rather than standing
 * empty.
 */
export function Account() {
  return (
    <section aria-label="Account">
      <ClerkLoading>
        <p>Loading sign-in…</p>
      </ClerkLoading>
      <ClerkFailed>
        <p>
          Sign-in could not load. Reload the page; if it goes on, something in the browser may be
          blocking it.
        </p>
      </ClerkFailed>
      <Show when="signed-out">
        <SignInButton mode="modal">
          <button type="button">Sign in</button>
        </SignInButton>
      </Show>
      <Show when="signed-in">
        <SignedIn />
      </Show>
    </section>
  )
}

/** Whether the person's data is there, is being deleted, or is gone. */
type Stage = 'here' | 'deleting' | 'deleted'

/**
 * Clerk's user button, the panels, and last the one that deletes what they show. The
 * panels go when the deletion is asked for, not when it is answered, since the person's
 * row has gone by then: the service makes that row at the first request that names
 * them, so one panel reading itself again, on a timer or on coming back into view,
 * would bring back an empty one. A person who keeps their data after a failure, or
 * starts again, gets the panels anew.
 *
 * It holds whose key is saved, by the last the key's panel said of it, since the words
 * on a deletion name it after that panel has gone.
 */
function SignedIn() {
  const [stage, setStage] = useState<Stage>('here')
  const [provider, setProvider] = useState<ModelProvider | null>(null)
  const statusLine = useRef<HTMLParagraphElement>(null)
  return (
    <>
      <UserButton />
      {stage === 'here' && (
        <Panels statusLine={statusLine} provider={provider} onProvider={setProvider} />
      )}
      {stage === 'deleted' ? (
        <DataDeleted
          provider={provider}
          onStartAgain={() => {
            flushSync(() => {
              setStage('here')
            })
            statusLine.current?.focus()
          }}
        />
      ) : (
        <PanelBoundary part={PAGE_PARTS.deletion}>
          <DeleteMyDataPanel
            provider={provider}
            onBegin={() => {
              setStage('deleting')
            }}
            onKeep={() => {
              setStage('here')
            }}
            onDeleted={() => {
              setStage('deleted')
            }}
          />
        </PanelBoundary>
      )}
    </>
  )
}

/**
 * From the leads down each part can be long, and ends with a link back to the links at
 * the start.
 *
 * A panel that changes what another shows reports it here. The page counts those
 * reports, and the other panel reads itself again for each new count, so what it says
 * stays current without a reload.
 *
 * Each panel is in a boundary of its own, so that a fault in one leaves the others.
 */
function Panels({
  statusLine,
  provider,
  onProvider,
}: {
  /** The line that says what the backend made of the sign-in. */
  statusLine: Ref<HTMLParagraphElement>
  /** Whose key is saved, for the panels that name it. */
  provider: ModelProvider | null
  onProvider: (provider: ModelProvider | null) => void
}) {
  // Changes to the key and the resume, for the interview to say what it still needs.
  const [changes, setChanges] = useState(0)
  const changed = useCallback(() => {
    setChanges((count) => count + 1)
  }, [])
  // Sections the interviewer saved, for the profile to show beside the conversation.
  const [saves, setSaves] = useState(0)
  const saved = useCallback(() => {
    setSaves((count) => count + 1)
  }, [])
  // The runs of a model that this page saw end. Each new count has what they came to on
  // the person's key read again.
  const [runs, setRuns] = useState(0)
  // Those that ended because of the key, or were refused before they began, for
  // the key's panel to say how the key stands.
  const [keyFailures, setKeyFailures] = useState(0)
  const runEnded = useCallback((failure: FailureCode | null) => {
    setRuns((count) => count + 1)
    // `key-gone` says that the key the run began on was refused, replaced or removed
    // meanwhile, so what is shown of the key is old. The service keeps that code on no
    // key, so `isKeyFailure` does not find it.
    if (isKeyFailure(failure) || failure === 'key-gone') {
      setKeyFailures((count) => count + 1)
    }
  }, [])
  // A refusal brings a sentence and no code. It can be for a key that stopped
  // working in something the page never saw, such as the ratings.
  const askRefused = useCallback(() => {
    setKeyFailures((count) => count + 1)
  }, [])
  // Saves of the weights, and those that may have been made, for the leads to show
  // in their new order.
  const [weightSaves, setWeightSaves] = useState(0)
  const weightsSaved = useCallback(() => {
    setWeightSaves((count) => count + 1)
  }, [])

  // Marks made among the leads are counted apart from those undone in the lists of
  // marked jobs, so each has the other read again and not itself. An undo that finds a
  // newer mark of the other kind counts as a mark made, since the list of that kind has
  // to be read again, and only that count does it. Either has the jobs added by link,
  // and those that the person added themselves, say how they are marked.
  const [marksMade, setMarksMade] = useState(0)
  const marked = useCallback(() => {
    setMarksMade((count) => count + 1)
  }, [])
  const [marksUndone, setMarksUndone] = useState(0)
  const undone = useCallback(() => {
    setMarksUndone((count) => count + 1)
  }, [])

  // Changes to the jobs that the person added themselves, and those that may have been
  // made. Any of them can add a lead or a closed job, take one away or change its words,
  // and a removal takes the mark on the job with it.
  const [ownJobChanges, setOwnJobChanges] = useState(0)
  const ownJobChanged = useCallback(() => {
    setOwnJobChanges((count) => count + 1)
  }, [])

  const questionBox = useRef<HTMLTextAreaElement>(null)
  // The job to ask about, which a lead or a job applied to sets, until the person takes
  // it off or its question is answered.
  const [about, setAbout] = useState<Lead | null>(null)
  // Its title where it was asked about, for the way back.
  const askedFrom = useRef<HTMLElement | null>(null)
  const askAbout = useCallback((lead: Lead) => {
    askedFrom.current = jobHeading(document.activeElement?.closest('li'))
    // The job is above the box by the time a screen reader reads the box.
    flushSync(() => {
      setAbout(lead)
    })
    questionBox.current?.focus()
  }, [])
  const backToJob = useCallback(() => {
    const title = askedFrom.current
    // A job can have left its list since: taken back, or marked as another kind.
    const place = title?.isConnected ? title : document.getElementById(PAGE_PARTS.leads.id)
    place?.focus()
  }, [])
  const forget = useCallback((lead: Lead) => {
    setAbout((now) => (now === lead ? null : now))
  }, [])
  // Held here so that what is typed over a lead's tailored resume is still there
  // once the lead is marked as applied to and goes to the other list.
  const typing = useTyping()

  return (
    <>
      <PanelBoundary>
        <AccountPanel ref={statusLine} />
      </PanelBoundary>
      <PageLinks />
      <PanelBoundary part={PAGE_PARTS.key}>
        <ModelKeyPanel failures={keyFailures} onChange={changed} onProvider={onProvider} />
      </PanelBoundary>
      <PanelBoundary part={PAGE_PARTS.usage}>
        <UsagePanel changes={runs} />
      </PanelBoundary>
      <PanelBoundary part={PAGE_PARTS.resume}>
        <ResumePanel onChange={changed} />
      </PanelBoundary>
      {/* Side by side on a wide window; see index.css. */}
      <div className="interview-area">
        <PanelBoundary part={PAGE_PARTS.interview}>
          <InterviewPanel
            changes={changes}
            provider={provider}
            onSaved={saved}
            onTurnEnded={runEnded}
            onRefused={askRefused}
          />
        </PanelBoundary>
        <PanelBoundary part={PAGE_PARTS.profile}>
          <ProfilePanel saves={saves} />
        </PanelBoundary>
      </div>
      <PanelBoundary part={PAGE_PARTS.weights}>
        <LeadWeightsPanel onSaved={weightsSaved} />
      </PanelBoundary>
      <PanelBoundary part={PAGE_PARTS.leads}>
        <LeadsPanel
          changes={weightSaves + marksUndone + ownJobChanges}
          provider={provider}
          onMarked={marked}
          onAsk={askAbout}
          onWritingEnded={runEnded}
          onWritingRefused={askRefused}
          typing={typing}
        />
      </PanelBoundary>
      <BackToTop />
      <PanelBoundary part={PAGE_PARTS.question}>
        <QuestionPanel
          box={questionBox}
          about={about}
          provider={provider}
          onBack={backToJob}
          onForget={forget}
          onEnded={runEnded}
          onRefused={askRefused}
        />
      </PanelBoundary>
      <BackToTop />
      <PanelBoundary part={PAGE_PARTS.applied}>
        <MarksPanel
          kind="applied"
          changes={marksMade + ownJobChanges}
          provider={provider}
          onUndone={undone}
          onOtherKind={marked}
          onAsk={askAbout}
          onWritingEnded={runEnded}
          onWritingRefused={askRefused}
          typing={typing}
        />
      </PanelBoundary>
      <BackToTop />
      <PanelBoundary part={PAGE_PARTS.passed}>
        <MarksPanel
          kind="passed"
          changes={marksMade + ownJobChanges}
          onUndone={undone}
          onOtherKind={marked}
        />
      </PanelBoundary>
      <BackToTop />
      <PanelBoundary part={PAGE_PARTS.links}>
        <LinksPanel changes={marksMade + marksUndone + ownJobChanges} />
      </PanelBoundary>
      <BackToTop />
      <PanelBoundary part={PAGE_PARTS.ownJobs}>
        <OwnJobsPanel changes={marksMade + marksUndone} onChanged={ownJobChanged} />
      </PanelBoundary>
      <BackToTop />
      <PanelBoundary part={PAGE_PARTS.filteredOut}>
        <FilteredOutPanel />
      </PanelBoundary>
      <BackToTop />
    </>
  )
}
