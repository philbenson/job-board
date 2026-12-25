import {
  CopyTheKey,
  EXAMPLE_LIMIT_USD,
  KeyCosts,
  NoLongerUsed,
  NotConfirmed,
  type StepsProps,
  StepsReadOn,
  WhatAKeyIs,
} from './KeyStepParts.tsx'
import { Outside } from './Outside.tsx'

// When the steps below were last read against Anthropic's own pages. Change it
// only on reading them all again.
const STEPS_READ = 'December 24, 2026'

const CONSOLE = 'https://platform.claude.com'
const PLAN_CREDITS = `${CONSOLE}/docs/en/about-claude/api-credits-for-subscribers`

/** From no account with Anthropic to a key saved here. */
export function AnthropicSteps({ offered, provider }: StepsProps) {
  const { keys_page, limits_page } = provider
  return (
    <>
      <WhatAKeyIs model="Anthropic’s Claude" />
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
          organization, your country, and what you will use the account for. If it is only for you,
          look for the answers that fit one person.
        </li>
        <li>
          <strong>Buy a little credit.</strong> If you claimed a plan’s credit, you can skip this
          until it runs out. On the{' '}
          <Outside to={`${CONSOLE}/spending/billing`}>Billing page</Outside>, choose Buy credits.
          The least you can buy is $5. It cannot be refunded, and what is left of it expires after a
          year. When it runs out, requests stop until you add more. If automatic reload is on,
          Anthropic buys more for you when the credit you bought runs low, even while a plan’s
          credit is left: to stop that, choose Manage auto-reload, then Turn off.
        </li>
        <li>
          <strong>Set a low monthly limit.</strong> Do this before the app uses your key. On the{' '}
          <Outside to={limits_page.address}>{limits_page.name}</Outside>, find Monthly spend limit,
          the one for your whole organization, and choose Set limit or Adjust limit. Start with an
          amount you would not mind losing, such as ${EXAMPLE_LIMIT_USD}: the costs below say how
          soon that can be gone. The limit stops requests, rather than only warning you: once a
          month’s requests have cost that much, Anthropic refuses more of them for a time, unless
          you raise the limit.
        </li>
        <li>
          <strong>Make the key.</strong> On the{' '}
          <Outside to={keys_page.address}>{keys_page.name}</Outside>, choose Create key. If you are
          first offered other ways to connect, choose Somewhere else. Then fill in:
          <ul>
            <li>a name you will know it by, such as “Job board”;</li>
            <li>
              Expires: how long it lasts, which you cannot change later. When it expires you need a
              new key; with Never, it lasts until you turn it off;
            </li>
            <li>Linked account: your own name, marked “(you)”;</li>
            <li>
              Scope: choose a workspace, such as the default one, and not Organization, since this
              app cannot use a key for the whole organization.
            </li>
          </ul>
        </li>
        <CopyTheKey provider={provider} more="Anthropic shows the whole key only once." />
      </ol>
      <KeyCosts
        offered={offered}
        provider={provider}
        stops="only your monthly limit at Anthropic does (step 3)"
      />
      <p>If something goes wrong:</p>
      <ul>
        <li>
          If a key is refused or stopped working, make a new one: step 4. Check its Scope, and that
          it has not expired.
        </li>
        <NotConfirmed provider={provider} />
        <li>
          If the account has run out of credit, buy more: step 2. If you kept no copy of the key,
          make a new one to save: step 4.
        </li>
        <li>
          If scoring, the interview, a question about your leads, a brief or a tailored resume
          stops and nothing here says why, you may have reached your own monthly limit (step 3),
          or the one Anthropic sets for your account’s usage tier, which you cannot raise in step 3
          and which lifts on the first of the month.
        </li>
        <NoLongerUsed provider={provider} />
      </ul>
      <StepsReadOn provider={provider} day={STEPS_READ} />
    </>
  )
}
