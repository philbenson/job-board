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
import { PanelBoundary } from '../panel/ErrorBoundary.tsx'
import { PAGE_PARTS } from '../panel/partsOfThePage.ts'
import { ProfilePanel } from '../profile/ProfilePanel.tsx'
import { QuestionPanel } from '../questions/QuestionPanel.tsx'
import { ResumePanel } from '../resume/ResumePanel.tsx'
import { useTyping } from '../writings/useResumes.ts'
import { AccountPanel } from './AccountPanel.tsx'
import { DataDeleted } from './DataDeleted.tsx'
import { DeleteMyDataPanel } from './DeleteMyDataPanel.tsx'
import { BackToTop, PageLinks } from './PageLinks.tsx'

/**
 * Clerk's sign-in button when signed out, and the signed-in page when signed
 * in. Until Clerk has loaded neither shows, so the area says it is loading, or
 * that Clerk could not load, rather than standing empty.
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
 * Clerk's user button, the panels, and last the one that deletes what they
 * show. The panels are on the page only while the data is there: the service
 * makes a person's row at the first request that names them, so one panel
 * reading itself again, on a timer or on coming back into view, would bring
 * back an empty row just after the deletion. They go when it is asked for, not
 * when it is done, since the answer comes after the row has gone. A person who
 * keeps their data after a failure, or starts again, gets them anew.
 *
 * It holds whose key is saved, by the last the key's panel said of it, since the
 * words on a deletion name it after that panel has gone.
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
 * What the backend made of the sign-in and a link to each part, then the parts:
 * the person's model key, what it was used for, their resume, the interview
 * beside their profile, the weights their leads are ranked by, the leads, the box
 * to ask about them, the jobs they applied to and passed on, the jobs they added
 * by link, and what their filters dropped. From the leads down each part can be
 * long, and ends with a link back to the first links.
 *
 * A panel that changes what another shows reports it here. The page counts those
 * reports, and the other panel reads itself again for each new count, so what it
 * says stays current without a reload.
 *
 * Each panel is in a boundary of its own, so that a fault in one leaves the
 * others.
 */
function Panels({
  statusLine,
  provider,
  onProvider,
}: {
  /** Points at the line that says what the backend made of the sign-in. */
  statusLine: Ref<HTMLParagraphElement>
  /** Whose key is saved, for each panel that says what is sent, or why a run failed, to name. */
  provider: ModelProvider | null
  /** Hears whose key is saved, from the key's panel. */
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
  // The interviewer's turns, the questions, the briefs and the tailored resumes
  // that ended, for what they came to on the person's key to show.
  const [runs, setRuns] = useState(0)
  // Those that ended because of the key, or were refused before they began, for
  // the key's panel to say how the key stands.
  const [keyFailures, setKeyFailures] = useState(0)
  const runEnded = useCallback((failure: FailureCode | null) => {
    setRuns((count) => count + 1)
    // `key-gone` never stands on a key: the one the run was started on was
    // refused, replaced or removed meanwhile, so what is shown of it is old.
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
  // marked jobs, so each has the other read again and not itself. Either has the
  // jobs added by link say how they are marked.
  const [marksMade, setMarksMade] = useState(0)
  const marked = useCallback(() => {
    setMarksMade((count) => count + 1)
  }, [])
  const [marksUndone, setMarksUndone] = useState(0)
  const undone = useCallback(() => {
    setMarksUndone((count) => count + 1)
  }, [])

  const questionBox = useRef<HTMLTextAreaElement>(null)
  // The job to ask about, which a lead or a job applied to sets. It stays until the
  // person takes it off or its question is answered.
  const [about, setAbout] = useState<Lead | null>(null)
  // Its title where it was asked about, for the way back to that job.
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
      {/* Side by side on a wide window, the conversation first; see index.css. */}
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
          changes={weightSaves + marksUndone}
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
          changes={marksMade}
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
          changes={marksMade}
          onUndone={undone}
          onOtherKind={marked}
        />
      </PanelBoundary>
      <BackToTop />
      <PanelBoundary part={PAGE_PARTS.links}>
        <LinksPanel changes={marksMade + marksUndone} />
      </PanelBoundary>
      <BackToTop />
      <PanelBoundary part={PAGE_PARTS.filteredOut}>
        <FilteredOutPanel />
      </PanelBoundary>
      <BackToTop />
    </>
  )
}
