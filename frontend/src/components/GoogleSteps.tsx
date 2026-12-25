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

// When the steps below were last read against Google's own pages. Change it
// only on reading them all again.
const STEPS_READ = 'December 24, 2026'

const STUDIO = 'https://aistudio.google.com'

/** From no account with Google to a key saved here. */
export function GoogleSteps({ offered, provider }: StepsProps) {
  const { keys_page, limits_page } = provider
  const keysPage = <Outside to={keys_page.address}>{keys_page.name}</Outside>
  const billing = <Outside to={`${STUDIO}/billing`}>Billing page</Outside>
  return (
    <>
      <WhatAKeyIs model="Google’s Gemini" />
      <p>
        The model this app uses needs billing to be on, and with it Google says it does not use what
        is sent to improve its products. Google’s{' '}
        <Outside to={`${STUDIO}/docs/terms`}>terms</Outside> also ask that you be 18 or older.
      </p>
      <ol className="steps">
        <li>
          <strong>Open Google AI Studio.</strong> Go to{' '}
          <Outside to={`${STUDIO}/`}>Google AI Studio</Outside>, sign in with a Google account, and
          accept the terms. Google then makes a first project for you. If you already use Google
          Cloud it makes none: on the Projects page, choose Import projects, and pick one of yours.
        </li>
        <li>
          <strong>Set up billing.</strong> On the {keysPage}, find your project, and choose Set up
          billing in its Billing Tier column. Choose your country, accept the terms, and confirm how
          to reach you and how you pay. Google then asks for a first payment, usually of $5 or more,
          or lets you choose between Prepay and Postpay. With Prepay, every key stops when the
          credit you bought is gone, until you add more; what is left of it expires after a year,
          and is not refunded. With Postpay, you are charged afterwards for what was used, so
          nothing you paid ahead holds the bill down. Auto-reload buys more credit for you when it
          runs low: leave it off if you do not want that.
        </li>
        <li>
          <strong>Set a low monthly cap.</strong> Do this before the app uses your key. On the{' '}
          <Outside to={limits_page.address}>{limits_page.name}</Outside>, under Monthly spend cap,
          choose Edit spend cap. Start with an amount you would not mind losing, such as $
          {EXAMPLE_LIMIT_USD}: the costs below say how soon that can be gone. Google calls the cap
          experimental, and it can be about ten minutes behind, so the bill can go past it.
        </li>
        <li>
          <strong>Make the key.</strong> On the {keysPage}, choose Create API key, and the project
          you set up billing for.
        </li>
        <CopyTheKey
          provider={provider}
          more="A key you have just made can be refused for about a minute: if it is, wait, and save it again."
        />
      </ol>
      <KeyCosts
        offered={offered}
        provider={provider}
        stops="only the credit you bought and your cap at Google do (steps 2 and 3), and the cap can be late"
      />
      <p>If something goes wrong:</p>
      <ul>
        <li>
          If a key is refused or stopped working, and you have only just made it, wait a minute and
          save it again. Otherwise look at Google’s {billing}. If the key’s project has no billing
          set up, or an unpaid balance, put that right there and save the same key again: a new key
          of that project would be refused too. If it has neither problem, make a new key: step 4.
          If you kept no copy of the key, make a new one once the problem is put right.
        </li>
        <NotConfirmed provider={provider} />
        <li>
          If Google limits requests on your key, check that its project has billing: step 2. This
          app cannot see whether it has.
        </li>
        <li>
          If the account has run out of credit, buy more: step 2. On the {billing}, choose Buy
          credits. If you kept no copy of the key, make a new one to save: step 4.
        </li>
        <li>
          If scoring, the interview, a question about your leads, a brief or a tailored resume
          stops and nothing here says why, you may have reached your own cap (step 3), or the one
          Google sets for your account’s usage tier, which you cannot raise in step 3 and which
          lifts on the first of the month.
        </li>
        <NoLongerUsed provider={provider} />
      </ul>
      <StepsReadOn provider={provider} day={STEPS_READ} />
    </>
  )
}
