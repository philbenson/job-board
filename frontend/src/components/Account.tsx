import {
  ClerkFailed,
  ClerkLoading,
  Show,
  SignInButton,
  UserButton,
} from '@clerk/react'
import { useCallback, useRef, useState, type Ref } from 'react'
import { flushSync } from 'react-dom'
import type { FailureCode } from '../api/interview.ts'
import type { Lead } from '../api/leads.ts'
import { isKeyFailure } from '../api/modelKey.ts'
import type { ModelProvider } from '../api/modelProviders.ts'
import { AccountPanel } from './AccountPanel.tsx'
import { PanelBoundary } from './Boundary.tsx'
import { DataDeleted } from './DataDeleted.tsx'
import { DeleteMyDataPanel } from './DeleteMyDataPanel.tsx'
import { FilteredOutPanel } from './FilteredOutPanel.tsx'
import { InterviewPanel } from './InterviewPanel.tsx'
import { LeadsPanel } from './LeadsPanel.tsx'
import { LeadWeightsPanel } from './LeadWeightsPanel.tsx'
import { LinksPanel } from './LinksPanel.tsx'
import { MarksPanel } from './MarksPanel.tsx'
import { ModelKeyPanel } from './ModelKeyPanel.tsx'
import { ProfilePanel } from './ProfilePanel.tsx'
import { QuestionPanel } from './QuestionPanel.tsx'
import { ResumePanel } from './ResumePanel.tsx'
import { UsagePanel } from './UsagePanel.tsx'
import { useTyping } from './useResumes.ts'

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
        <p>Sign-in could not load. Reload the page to try again.</p>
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
        <PanelBoundary heading="Delete my data">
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
 * What the backend made of the sign-in, in a line `statusLine` points at, then
 * the person's model key, what it was used for, their resume, the interview
 * beside their profile, the weights their leads are ranked by, the leads, the
 * box to ask about them, the jobs they applied to and passed on, the jobs they
 * added by link, and what their filters dropped.
 *
 * The page counts the changes the key and resume panels report, and the
 * interview reads itself again for each, so what it says is missing stays
 * current without a reload. It counts the interviewer's saves the same way, and
 * the profile reads itself again for each, so they show beside the
 * conversation; the interviewer's turns, the questions about the leads, and the
 * briefs and resumes written for them, as they end, for what they came to on the
 * person's key to show, and those of them that ended because of the key or were
 * refused before they began, for the key's panel to read it again and say how it
 * stands; and the saves of the
 * weights, for the leads to show in their new order. It counts the marks made
 * among the leads apart from those undone in the lists of marked jobs, so each
 * has the other read again and not itself, and either has the jobs added by
 * link say how they are marked. It holds the job the person wants to ask about,
 * which a lead or a job applied to sets, and which stays until they take it off
 * or its question is answered. It holds what they type over a tailored resume, so
 * that a lead they mark as applied to has it in the list it goes to.
 * `onProvider` hears from the key's panel whose key is saved, which every panel
 * that says what is sent, or why a run failed, is given to name.
 *
 * Each panel is in a boundary of its own, so that a fault in one leaves the
 * others.
 */
function Panels({
  statusLine,
  provider,
  onProvider,
}: {
  statusLine: Ref<HTMLParagraphElement>
  provider: ModelProvider | null
  onProvider: (provider: ModelProvider | null) => void
}) {
  const [changes, setChanges] = useState(0)
  const changed = useCallback(() => {
    setChanges((count) => count + 1)
  }, [])
  const [saves, setSaves] = useState(0)
  const saved = useCallback(() => {
    setSaves((count) => count + 1)
  }, [])
  const [runs, setRuns] = useState(0)
  const [keyFailures, setKeyFailures] = useState(0)
  const runEnded = useCallback((failure: FailureCode | null) => {
    setRuns((count) => count + 1)
    // `key-gone` never stands on a key: the one the run was started on was
    // refused, replaced or removed meanwhile, so what is shown of it is old.
    if (isKeyFailure(failure) || failure === 'key-gone') {
      setKeyFailures((count) => count + 1)
    }
  }, [])
  // Only a sentence comes with a refusal, and one of the reasons is a key that the
  // service stopped using for something the page never saw, as the ratings.
  const askRefused = useCallback(() => {
    setKeyFailures((count) => count + 1)
  }, [])
  const [weightSaves, setWeightSaves] = useState(0)
  const weightsSaved = useCallback(() => {
    setWeightSaves((count) => count + 1)
  }, [])

  const [marksMade, setMarksMade] = useState(0)
  const marked = useCallback(() => {
    setMarksMade((count) => count + 1)
  }, [])
  const [marksUndone, setMarksUndone] = useState(0)
  const undone = useCallback(() => {
    setMarksUndone((count) => count + 1)
  }, [])

  const questionBox = useRef<HTMLTextAreaElement>(null)
  const [about, setAbout] = useState<Lead | null>(null)
  const askAbout = useCallback((lead: Lead) => {
    // The job is above the box by the time a screen reader reads the box.
    flushSync(() => {
      setAbout(lead)
    })
    questionBox.current?.focus()
  }, [])
  const forget = useCallback((lead: Lead) => {
    setAbout((now) => (now === lead ? null : now))
  }, [])
  const typing = useTyping()

  return (
    <>
      <PanelBoundary>
        <AccountPanel ref={statusLine} />
      </PanelBoundary>
      <PanelBoundary heading="Model key">
        <ModelKeyPanel failures={keyFailures} onChange={changed} onProvider={onProvider} />
      </PanelBoundary>
      <PanelBoundary heading="What your key was used for">
        <UsagePanel changes={runs} />
      </PanelBoundary>
      <PanelBoundary heading="Resume">
        <ResumePanel onChange={changed} />
      </PanelBoundary>
      {/* Side by side on a wide window, the conversation first; see index.css. */}
      <div className="interview-area">
        <PanelBoundary heading="Interview">
          <InterviewPanel
            changes={changes}
            provider={provider}
            onSaved={saved}
            onTurnEnded={runEnded}
            onRefused={askRefused}
          />
        </PanelBoundary>
        <PanelBoundary heading="Your profile">
          <ProfilePanel saves={saves} />
        </PanelBoundary>
      </div>
      <PanelBoundary heading="How your leads are ranked">
        <LeadWeightsPanel onSaved={weightsSaved} />
      </PanelBoundary>
      <PanelBoundary heading="Your leads">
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
      <PanelBoundary heading="Ask about your leads">
        <QuestionPanel
          box={questionBox}
          about={about}
          provider={provider}
          onForget={forget}
          onEnded={runEnded}
          onRefused={askRefused}
        />
      </PanelBoundary>
      <PanelBoundary heading="Jobs you applied to">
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
      <PanelBoundary heading="Jobs you passed on">
        <MarksPanel
          kind="passed"
          changes={marksMade}
          onUndone={undone}
          onOtherKind={marked}
        />
      </PanelBoundary>
      <PanelBoundary heading="Add a job by its link">
        <LinksPanel changes={marksMade + marksUndone} />
      </PanelBoundary>
      <PanelBoundary heading="Filtered out">
        <FilteredOutPanel />
      </PanelBoundary>
    </>
  )
}
