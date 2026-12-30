import { render, screen, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import type { ModelProvider, ProviderCode } from '../../api/modelProviders.ts'
import { ANTHROPIC, OFFERED, OPENAI } from '../../test/providerAnswers.ts'
import { KeySetup } from './KeySetup.tsx'
import { KeyCosts } from './KeyStepParts.tsx'

const EACH = OFFERED.providers.map((provider) => [provider.name, provider] as const)

function show(code: ProviderCode): void {
  render(<KeySetup open onToggle={vi.fn()} offered={OFFERED} chosen={code} />)
}

// The items of the one numbered list, in order, without those of a list in one.
function steps(): HTMLElement[] {
  const list = screen.getAllByRole('list').find((each) => each.tagName === 'OL')
  return list === undefined ? [] : [...list.querySelectorAll<HTMLElement>(':scope > li')]
}

function step(number: number): HTMLElement {
  const found = steps()[number - 1]
  if (found === undefined) {
    throw new Error(`there is no step ${number}`)
  }
  return found
}

function item(words: RegExp): HTMLElement {
  const found = screen.getAllByRole('listitem').find((each) => words.test(each.textContent))
  if (found === undefined) {
    throw new Error(`no line says ${words}`)
  }
  return found
}

/** What to do about a trouble, which is said after the steps and may hold the same words. */
function trouble(words: RegExp): HTMLElement {
  const found = screen
    .getAllByRole('listitem')
    .filter((each) => !steps().some((step) => step.contains(each)))
    .find((each) => words.test(each.textContent))
  if (found === undefined) {
    throw new Error(`no trouble says ${words}`)
  }
  return found
}

function expectLink(within_: HTMLElement, name: string, address: string): void {
  expect(within(within_).getByRole('link', { name })).toHaveAttribute('href', address)
}

describe('KeySetup', () => {
  it.each([
    [
      'anthropic',
      [
        'Make an account with Anthropic.',
        'Buy a little credit.',
        'Set a low monthly limit.',
        'Make the key.',
        'Copy the key straight here.',
      ],
    ],
    [
      'openai',
      [
        'Make an account with OpenAI.',
        'Buy a little credit.',
        'Set a low monthly limit, and have it enforced.',
        'Make the key.',
        'Copy the key straight here.',
      ],
    ],
    [
      'google',
      [
        'Open Google AI Studio.',
        'Set up billing.',
        'Set a low monthly cap.',
        'Make the key.',
        'Copy the key straight here.',
      ],
    ],
  ] as const)('goes from no account to a saved key of %s, the limit before the key', (code, titles) => {
    show(code)

    expect(steps()).toHaveLength(titles.length)
    for (const [place, title] of titles.entries()) {
      expect(step(place + 1)).toHaveTextContent(title)
    }
  })

  // What each provider's steps have in common.
  describe.each(EACH)('for a key of %s', (name, provider: ModelProvider) => {
    it('says what a key is, and whose box it goes into', () => {
      show(provider.code)

      expect(screen.getByText(/Treat it like a password/)).toHaveTextContent(`ask ${name}’s`)
      expect(step(5)).toHaveTextContent(`marked ${name} API key`)
      expect(step(5)).toHaveTextContent('if your browser offers to save it, say no')
    })

    it('links to the page a limit is set on, and to the one a key is made on', () => {
      show(provider.code)

      expectLink(step(3), provider.limits_page.name, provider.limits_page.address)
      expectLink(step(4), provider.keys_page.name, provider.keys_page.address)
    })

    it('says a key goes on working after it is removed or replaced here, and where to end it', () => {
      show(provider.code)

      const line = trouble(/no longer use/)
      expect(line).toHaveTextContent('removing or replacing it here does not')
      expectLink(line, provider.turn_off_page.name, provider.turn_off_page.address)
    })

    it('promises no ceiling', () => {
      show(provider.code)

      expect(screen.getByRole('group')).not.toHaveTextContent(/at most/i)
      expect(item(/a day of scoring/)).toHaveTextContent('does not stop at an amount of money')
    })

    it('says when its pages were read, and that they may have changed since', () => {
      show(provider.code)

      expect(screen.getByText(/may have changed/)).toHaveTextContent(
        `read from ${name}’s pages on December 24, 2026`,
      )
    })

    it('opens every page in a new tab', () => {
      show(provider.code)

      for (const link of screen.getAllByRole('link')) {
        expect(link).toHaveAttribute('target', '_blank')
        expect(link).toHaveAttribute('rel', 'noopener noreferrer')
      }
    })
  })

  it.each([
    ['anthropic', 'monthly limit', 'Anthropic', 'lifts on the first of the month'],
    ['openai', 'monthly limit', 'OpenAI', 'is higher for an account that has bought more credit'],
    ['google', 'cap', 'Google', 'lifts on the first of the month'],
  ] as const)(
    'names each thing that runs on a key of %s as one a limit may have stopped, and both limits',
    (code, own, name, tier) => {
      show(code)

      expect(trouble(/nothing here says why/)).toHaveTextContent(
        'If the interview, a question about your leads, a brief or a tailored resume stops and ' +
          `nothing here says why, you may have reached your own ${own} (step 3), or the one ` +
          `${name} sets for your account’s usage tier, which you cannot raise in step 3 and ` +
          `which ${tier}.`,
      )
    },
  )

  it.each([
    ['anthropic', ['platform.claude.com']],
    ['openai', ['platform.openai.com', 'developers.openai.com']],
    ['google', ['aistudio.google.com', 'console.cloud.google.com']],
  ] as const)('links only to addresses of its own for a key of %s', (code, hosts) => {
    show(code)

    const linked = screen
      .getAllByRole<HTMLAnchorElement>('link')
      .map((link) => new URL(link.href).host)
    expect(new Set(linked)).toEqual(new Set(hosts))
  })

  it('shows every cost the service answers with, so none it gains is left out', () => {
    const costsShown = (costs: ModelProvider['costs']) => {
      const provider = { ...ANTHROPIC, costs }
      const { container, unmount } = render(
        <KeyCosts offered={OFFERED} provider={provider} stops="" />,
      )
      const words = container.textContent
      unmount()
      return words
    }
    const before = costsShown(ANTHROPIC.costs)

    const ignored = Object.keys(ANTHROPIC.costs).filter(
      (kind) => costsShown({ ...ANTHROPIC.costs, [kind]: 98_765 }) === before,
    )
    expect(ignored).toEqual([])
  })

  it("shows the service's estimates of the chosen provider, their date and its prices", () => {
    show('openai')

    expect(screen.getByText(/estimate/)).toHaveTextContent('OpenAI’s prices on Dec 23, 2026')
    expect(item(/100 postings/)).toHaveTextContent('About $1.50 to rate 100 postings.')
    expect(item(/one interview/)).toHaveTextContent(
      'About 85 cents for one interview. A long one costs more, since all that was said is sent again with each question. This app does not limit how many you start.',
    )
    expect(item(/most questions/)).toHaveTextContent(
      'About 5 cents for most questions about your leads, and about 45 cents for the longest. You can ask 20 in any 24 hours.',
    )
    expect(item(/most briefs/)).toHaveTextContent(
      'About 5 cents for most briefs about a job, and about 15 cents for the longest. You can ask for 10 in any 24 hours.',
    )
    expect(item(/most resumes tailored/)).toHaveTextContent(
      'About 10 cents for most resumes tailored for a job, and about 20 cents for the longest. You can ask for 10 in any 24 hours.',
    )
    expect(item(/a day of scoring/)).toHaveTextContent('About $10 for a day of scoring')
    expect(screen.getByText(/The model this app uses/)).toHaveTextContent('GPT-6.2 Sol')
    expectLink(document.body, 'current prices', OPENAI.prices_page.address)
  })

  it.each([
    [ANTHROPIC, 3],
    [OPENAI, 6],
  ])('says beside the first cost how soon a day after day of it uses up the limit', (provider, days) => {
    show(provider.code)

    expect(step(3)).toHaveTextContent('such as $10')
    expect(item(/100 postings/)).toHaveTextContent(
      `Up to 100 are rated in a day, so a monthly limit of $10 can be gone in ${days} days.`,
    )
  })

  it('counts those days by the ratings a day allows, and says one day as one', () => {
    render(
      <KeySetup
        open
        onToggle={vi.fn()}
        offered={{ ...OFFERED, ratings_a_day: 300 }}
        chosen="anthropic"
      />,
    )

    expect(item(/100 postings/)).toHaveTextContent('Up to 300 are rated in a day')
    expect(item(/100 postings/)).toHaveTextContent('can be gone in 1 day.')
  })

  describe('for Anthropic', () => {
    it('says a Claude subscription does not pay for a key by itself', () => {
      show('anthropic')

      expect(
        screen.getByText(/A paid Claude subscription does not pay for a key by itself/),
      ).toBeInTheDocument()
    })

    it('says the limit stops requests, and is the one for the whole organization', () => {
      show('anthropic')

      expect(step(3)).toHaveTextContent('stops requests, rather than only warning you')
      expect(step(3)).toHaveTextContent('whole organization')
      expect(item(/a day of scoring/)).toHaveTextContent(
        'only your monthly limit at Anthropic does (step 3)',
      )
    })

    it('asks for a key kept to a workspace, since one for the organization cannot be used', () => {
      show('anthropic')

      expect(step(4)).toHaveTextContent('Scope: choose a workspace')
      expect(step(4)).toHaveTextContent('not Organization')
    })

    it("lets a person with a plan's credit skip buying any, and warns of automatic reload", () => {
      show('anthropic')

      expect(step(2)).toHaveTextContent('you can skip this until it runs out')
      expect(step(2)).toHaveTextContent('even while a plan’s credit is left')
    })

    it.each([
      [/refused or stopped/, 4],
      [/run out of credit/, 2],
    ])('sends %s to the step that fixes it', (words, number) => {
      show('anthropic')

      expect(trouble(words)).toHaveTextContent(`step ${number}`)
    })
  })

  it.each([
    ['anthropic', 'Anthropic'],
    ['openai', 'OpenAI'],
    ['google', 'Google'],
  ] as const)('says to save a key that %s did not confirm again, and not to make another', (code, name) => {
    show(code)

    expect(trouble(/not confirmed/)).toHaveTextContent(
      `If a key is not confirmed, ${name} gave no clear answer about it: save the same key again later.`,
    )
  })

  describe('for OpenAI', () => {
    it('says a ChatGPT subscription does not pay for a key, but that two plans have a credit', () => {
      show('openai')

      const said = screen.getByText(/A ChatGPT subscription does not pay for a key by itself/)
      expect(said).toHaveTextContent('Only the Pro and Business plans include')
      expect(step(2)).toHaveTextContent('you can skip this until it runs out')
    })

    it('warns that automatic reload is on unless it is turned off', () => {
      show('openai')

      expect(step(2)).toHaveTextContent('Use auto-reload, which is on unless you turn it off')
    })

    it('says that a hard limit stops requests, and an alert does not', () => {
      show('openai')

      expect(step(3)).toHaveTextContent('Enforce a hard limit')
      expect(step(3)).toHaveTextContent('An alert only tells you')
      expect(item(/a day of scoring/)).toHaveTextContent(
        'only your hard limit at OpenAI does (step 3)',
      )
    })

    it('keeps the key able to ask a model', () => {
      show('openai')

      expect(step(4)).toHaveTextContent('Permissions at All')
    })

    it('says that a key held to a list of addresses is refused, and a new one like it too', () => {
      show('openai')

      expect(trouble(/list of allowed IP addresses/)).toHaveTextContent(
        'a new key like it would be refused too',
      )
    })

    it.each([
      [/refused or stopped/, 4],
      [/run out of credit/, 2],
    ])('sends %s to the step that fixes it', (words, number) => {
      show('openai')

      expect(trouble(words)).toHaveTextContent(`step ${number}`)
    })
  })

  describe('for Google', () => {
    it('says billing must be on and why, and that Google asks for a person of 18', () => {
      show('google')

      const said = screen.getByText(/The model this app uses needs billing/)
      expect(said).toHaveTextContent('does not use what is sent to improve its products')
      expect(said).toHaveTextContent('18 or older')
    })

    it('says what stops requests: credit that runs out, and not billing paid afterwards', () => {
      show('google')

      expect(step(2)).toHaveTextContent('With Prepay')
      expect(step(2)).toHaveTextContent('With Postpay')
    })

    it('says the cap is experimental and can be overshot', () => {
      show('google')

      expect(step(3)).toHaveTextContent('Google calls the cap experimental')
      expect(step(3)).toHaveTextContent('the bill can go past it')
    })

    it('says a key just made may be refused for a minute, in the step and among the troubles', () => {
      show('google')

      expect(step(5)).toHaveTextContent('can be refused for about a minute')
      expect(trouble(/refused or stopped/)).toHaveTextContent(
        'wait a minute and save it again',
      )
    })

    it('sends a refused key to the Billing page before a new one, which would be refused too', () => {
      show('google')

      const line = trouble(/refused or stopped/)
      expect(line).toHaveTextContent(
        'If the key’s project has no billing set up, or an unpaid balance, put that right there and save the same key again: a new key of that project would be refused too. If it has neither problem, make a new key: step 4.',
      )
      expectLink(line, 'Billing page', 'https://aistudio.google.com/billing')
    })

    it.each([
      [/refused or stopped/, 4],
      [/run out of credit/, 2],
      [/limits requests on your key/, 2],
    ])('sends %s to the step that fixes it', (words, number) => {
      show('google')

      expect(trouble(words)).toHaveTextContent(`step ${number}`)
    })
  })
})
