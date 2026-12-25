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

// When the steps below were last read against OpenAI's own pages. Change it
// only on reading them all again.
const STEPS_READ = 'December 24, 2026'

const PLATFORM = 'https://platform.openai.com'
const PLAN_CREDITS = 'https://developers.openai.com/api/docs/guides/chatgpt-api-credits'

/** From no account with OpenAI to a key saved here. */
export function OpenAISteps({ offered, provider }: StepsProps) {
  const { keys_page, limits_page } = provider
  const billing = (
    <Outside to={`${PLATFORM}/settings/organization/billing/overview`}>Billing page</Outside>
  )
  return (
    <>
      <WhatAKeyIs model="OpenAI’s GPT" />
      <p>
        A ChatGPT subscription does not pay for a key by itself, since OpenAI bills keys
        separately. Only the Pro and Business plans include some monthly credit for keys, once the
        subscription is seven days old, and you have to claim it: see{' '}
        <Outside to={PLAN_CREDITS}>how to claim a plan’s credit</Outside>.
      </p>
      <ol className="steps">
        <li>
          <strong>Make an account with OpenAI.</strong> Open the{' '}
          <Outside to={`${PLATFORM}/`}>OpenAI Platform</Outside> and sign up. Before your first key
          OpenAI checks a mobile phone number of yours, so have the phone by you.
        </li>
        <li>
          <strong>Buy a little credit.</strong> If you claimed a plan’s credit, you can skip this
          until it runs out. On the {billing}, choose Add payment details, and then an amount. The
          least you can buy is $5. It is not normally refunded, and what is left of it expires after
          a year. Before you confirm, look at Use auto-reload, which is on unless you turn it off:
          with it, OpenAI buys more for you when the credit runs low. When the credit runs out,
          OpenAI refuses requests until you add more, though not always at once.
        </li>
        <li>
          <strong>Set a low monthly limit, and have it enforced.</strong> Do this before the app
          uses your key. On the <Outside to={limits_page.address}>{limits_page.name}</Outside>, under
          Spend, choose Edit spend limit. As the Monthly spend limit, start with an amount you would
          not mind losing, such as ${EXAMPLE_LIMIT_USD}: the costs below say how soon that can be
          gone. Turn on Enforce a hard limit too, and then choose Save: that is what makes OpenAI
          refuse requests, once a month’s have cost that much, until the next month or until you
          raise the limit. An alert only tells you. The bill can go slightly over, since the limit
          does not act at once.
        </li>
        <li>
          <strong>Make the key.</strong> On the{' '}
          <Outside to={keys_page.address}>{keys_page.name}</Outside>, choose Create new secret key.
          Give it a name you will know it by, such as “Job board”, and leave its Permissions at All:
          a key marked Read only cannot ask a model.
        </li>
        <CopyTheKey provider={provider} more="OpenAI shows the whole key only once." />
      </ol>
      <KeyCosts
        offered={offered}
        provider={provider}
        stops="only your hard limit at OpenAI does (step 3)"
      />
      <p>If something goes wrong:</p>
      <ul>
        <li>
          If a key is refused or stopped working, make a new one: step 4. Check its Permissions.
        </li>
        {/* https://developers.openai.com/api/docs/guides/error-codes, read on 2026-12-25 */}
        <li>
          If your project or organization has a list of allowed IP addresses, OpenAI refuses its
          keys here, since this app asks from an address of its own: a new key like it would be
          refused too. Use a key of a project and an organization with no such list.
        </li>
        <NotConfirmed provider={provider} />
        <li>
          If the account has run out of credit, buy more: step 2. Once you have bought some, the{' '}
          {billing} calls it Buy credits or Add to credit balance. If you kept no copy of the key,
          make a new one to save: step 4.
        </li>
        <li>
          If scoring, the interview, a question about your leads, a brief or a tailored resume
          stops and nothing here says why, you may have reached your own monthly limit (step 3),
          or the one OpenAI sets for your account’s usage tier, which you cannot raise in step 3
          and which is higher for an account that has bought more credit.
        </li>
        <NoLongerUsed provider={provider} />
      </ul>
      <StepsReadOn provider={provider} day={STEPS_READ} />
    </>
  )
}
