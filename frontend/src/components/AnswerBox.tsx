import { composed } from './profileText.ts'
import { useAskBeforeLeaving } from './useAskBeforeLeaving.ts'
import { WritingBox } from './WritingBox.tsx'

// The backend's cap, MAX_ANSWER_LENGTH in interview/answer_text.py, which refuses past it.
const MAX_ANSWER_LENGTH = 4_000

type Props = {
  text: string
  onText: (text: string) => void
  // Held while the answer is out and while the turn it started runs.
  held: boolean
  // The id of the question's words, when the interview waits on one.
  questionId: string | null
  onSend: () => void
}

/**
 * The box the person answers the interviewer's question in, with Send. What it
 * holds is nowhere else until it is taken, so the browser asks before the page is
 * left with words in it.
 */
export function AnswerBox({ text, onText, held, questionId, onSend }: Props) {
  useAskBeforeLeaving(composed(text) !== '')
  return (
    <WritingBox
      label="Your answer"
      cap={MAX_ANSWER_LENGTH}
      rows={6}
      text={text}
      onText={onText}
      held={held}
      aboutId={questionId}
      send="Send"
      onSend={onSend}
    />
  )
}
