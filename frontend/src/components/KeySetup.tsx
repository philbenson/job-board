import type { Ref } from 'react'
import {
  EXAMPLE_LIMIT_DAYS,
  EXAMPLE_LIMIT_USD,
  FULL_LENGTH_DAY_USD,
  HUNDRED_RATINGS_USD,
  INTERVIEW_USD,
  LONGEST_QUESTION_USD,
  PRICED_MODEL,
  PRICES_READ,
  PRICING_PAGE,
  QUESTION_CENTS,
  QUESTIONS,
} from './keyCosts.ts'
import { Outside } from './Outside.tsx'

// When the steps below were last read against Anthropic's own pages. Change it
// only on reading them all again.
const STEPS_READ = 'December 24, 2026'

const CONSOLE = 'https://platform.claude.com'
/** Where a person makes a key, and turns one off. */
export const API_KEYS = `${CONSOLE}/keys/api-keys`
const PLAN_CREDITS = `${CONSOLE}/docs/en/about-claude/api-credits-for-subscribers`

/**
 * How a person with no account gets an Anthropic key: what one is, the steps,
 * what it costs, and which step puts a refusal right. It folds away, and
 * whether it is open is its parent's to say, which hears each time the person
 * opens or folds it.
 *
 * The steps name Anthropic's pages and buttons as its documentation does. Where
 * the documentation is silent they say what to look for instead.
 */
export function KeySetup({
  ref,
  open,
  onToggle,
}: {
  ref?: Ref<HTMLDetailsElement>
  open: boolean
  onToggle: (open: boolean) => void
}) {
  return (
    <details
      ref={ref}
      open={open}
      onToggle={(event) => {
        onToggle(event.currentTarget.open)
      }}
    >
      <summary>How to get a key</summary>
      <p>
        An API key is a long code that lets this app ask Anthropic’s Claude to work for you, on
        your bill. Treat it like a password: anyone who has it can spend your money. This app
        keeps it sealed, and shows only its last four characters.
      </p>
      <p>
        A paid Claude subscription does not pay for a key by itself, since Anthropic bills keys
        separately. The Max, Ultra and Team plans do include some monthly credit for keys, which
        you have to claim: see{' '}
        <Outside to={PLAN_CREDITS}>how to claim a plan’s credit</Outside>. The Free, Pro and
        Enterprise plans include none.
      </p>
      <ol className="steps">
        <li>
          <strong>Make an account with Anthropic.</strong> Open the{' '}
          <Outside to={`${CONSOLE}/`}>Claude Console</Outside>, sign up with your email address,
          and follow the link sent to it. A form then asks for the name and kind of your
          organization, your country, and what you will use the account for. If it is only for
          you, look for the answers that fit one person.
        </li>
        <li>
          <strong>Buy a little credit.</strong> If you claimed a plan’s credit, you can skip this
          until it runs out. On the{' '}
          <Outside to={`${CONSOLE}/spending/billing`}>Billing page</Outside>, choose Buy credits.
          The least you can buy is $5. It cannot be refunded, and what is left of it expires
          after a year. When it runs out, requests stop until you add more. If automatic reload
          is on, Anthropic buys more for you when the credit you bought runs low, even while a
          plan’s credit is left: to stop that, choose Manage auto-reload, then Turn off.
        </li>
        <li>
          <strong>Set a low monthly limit.</strong> Do this before the app uses your key. On the{' '}
          <Outside to={`${CONSOLE}/spending/spend-limits`}>Spend limits page</Outside>, find
          Monthly spend limit, the one for your whole organization, and choose Set limit or
          Adjust limit. Start with an amount you would not mind losing, such as $
          {EXAMPLE_LIMIT_USD}: the costs below say how soon that can be gone. The limit stops
          requests, rather than only warning you: once a month’s requests have cost that much,
          Anthropic refuses more of them for a time, unless you raise the limit.
        </li>
        <li>
          <strong>Make the key.</strong> On the{' '}
          <Outside to={API_KEYS}>API keys page</Outside>, choose Create key. If
          you are first offered other ways to connect, choose Somewhere else. Then fill in:
          <ul>
            <li>a name you will know it by, such as “Job board”;</li>
            <li>
              Expires: how long it lasts, which you cannot change later. When it expires you need
              a new key; with Never, it lasts until you turn it off;
            </li>
            <li>Linked account: your own name, marked “(you)”;</li>
            <li>
              Scope: choose a workspace, such as the default one, and not Organization, since this
              app cannot use a key for the whole organization.
            </li>
          </ul>
        </li>
        <li>
          <strong>Copy the key straight here.</strong> Anthropic shows the whole key only once.
          Copy it, paste it into the box above, marked Anthropic API key, and save it. If you
          have a key saved already, Replace shows the box. Keep no other copy: if you lose the
          key, make another.
        </li>
      </ol>
      <p>
        What it costs is an estimate, worked out from Anthropic’s prices on {PRICES_READ}. Your
        own bill can be lower or higher.
      </p>
      <ul>
        <li>
          About ${HUNDRED_RATINGS_USD} to rate 100 postings. While there are new postings to rate,
          that can be every day, so a monthly limit of ${EXAMPLE_LIMIT_USD} can be gone in{' '}
          {EXAMPLE_LIMIT_DAYS} days.
        </li>
        <li>
          About ${INTERVIEW_USD} for one interview. A long one costs more, since all that was
          said is sent again with each question.
        </li>
        <li>
          About {QUESTION_CENTS} cents for most questions about your leads, and about{' '}
          ${LONGEST_QUESTION_USD} for the longest. You can ask {QUESTIONS.aDay} in any 24 hours.
        </li>
        <li>
          About ${FULL_LENGTH_DAY_USD} for a day of scoring if your profile and every posting were
          as long as this app allows. It can be more: this app does not stop at an amount of
          money, only your monthly limit at Anthropic does (step 3).
        </li>
      </ul>
      <p>
        See Anthropic’s <Outside to={PRICING_PAGE}>current prices</Outside>. The model this app
        uses is {PRICED_MODEL}.
      </p>
      <p>If something goes wrong:</p>
      <ul>
        <li>
          If a key is refused, not confirmed, or stopped working, make a new one: step 4. Check
          its Scope, and that it has not expired.
        </li>
        <li>
          If the account has run out of credit, buy more: step 2. If you kept no copy of the key,
          make a new one to save: step 4.
        </li>
        <li>
          If scoring, the interview or a question about your leads stops and nothing here says
          why, you may have reached your own monthly limit (step 3), or the one Anthropic sets
          for your account’s usage tier, which you cannot raise in step 3 and which lifts on the
          first of the month.
        </li>
        <li>
          If you no longer use a key, turn it off on Anthropic’s{' '}
          <Outside to={API_KEYS}>API keys page</Outside>: removing or replacing it here does not,
          and until then it can still spend your money.
        </li>
      </ul>
      <p>
        These steps were read from Anthropic’s pages on {STEPS_READ}. Anthropic may have changed
        its pages since.
      </p>
    </details>
  )
}
