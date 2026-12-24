import { render, screen, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { KeySetup } from './KeySetup.tsx'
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
} from './keyCosts.ts'

function show(): void {
  render(<KeySetup open onToggle={vi.fn()} />)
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

describe('KeySetup', () => {
  it('goes from no account to a saved key, the limit set before there is a key', () => {
    show()

    expect(steps()).toHaveLength(5)
    expect(step(1)).toHaveTextContent('Make an account with Anthropic.')
    expect(step(2)).toHaveTextContent('Buy a little credit.')
    expect(step(3)).toHaveTextContent('Set a low monthly limit.')
    expect(step(4)).toHaveTextContent('Make the key.')
    expect(step(5)).toHaveTextContent('Copy the key straight here.')
  })

  it('says what a key is, and that a Claude subscription does not pay for it by itself', () => {
    show()

    expect(screen.getByText(/Treat it like a password/)).toBeInTheDocument()
    expect(
      screen.getByText(/A paid Claude subscription does not pay for a key by itself/),
    ).toBeInTheDocument()
  })

  it('says the limit stops requests, and is the one for the whole organization', () => {
    show()

    expect(step(3)).toHaveTextContent('stops requests, rather than only warning you')
    expect(step(3)).toHaveTextContent('whole organization')
  })

  it('asks for a key kept to a workspace, since one for the organization cannot be used', () => {
    show()

    expect(step(4)).toHaveTextContent('Scope: choose a workspace')
    expect(step(4)).toHaveTextContent('not Organization')
  })

  it('shows the costs as estimates, with the date and a link to the prices', () => {
    show()

    expect(
      screen.getByText((text) => /estimate/.test(text) && text.includes(PRICES_READ)),
    ).toBeInTheDocument()
    expect(item(/100 postings/)).toHaveTextContent(`About $${HUNDRED_RATINGS_USD} `)
    expect(item(/one interview/)).toHaveTextContent(`About $${INTERVIEW_USD} `)
    expect(item(/most questions/)).toHaveTextContent(
      `About ${QUESTION_CENTS} cents for most questions about your leads, and about $${LONGEST_QUESTION_USD} for the longest. You can ask 20 in any 24 hours.`,
    )
    expect(item(/a day of scoring/)).toHaveTextContent(`About $${FULL_LENGTH_DAY_USD} `)
    expect(screen.getByText((text) => text.includes(PRICED_MODEL))).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'current prices' })).toHaveAttribute(
      'href',
      PRICING_PAGE,
    )
  })

  it('promises no ceiling, and says that only the limit at Anthropic is one', () => {
    show()

    expect(screen.getByRole('group')).not.toHaveTextContent(/at most/i)
    expect(item(/a day of scoring/)).toHaveTextContent(
      'only your monthly limit at Anthropic does (step 3)',
    )
  })

  it('says beside the first cost that it can be every day, and how long the limit lasts', () => {
    show()

    expect(step(3)).toHaveTextContent(`such as $${EXAMPLE_LIMIT_USD}`)
    expect(item(/100 postings/)).toHaveTextContent('that can be every day')
    expect(item(/100 postings/)).toHaveTextContent(
      `$${EXAMPLE_LIMIT_USD} can be gone in ${EXAMPLE_LIMIT_DAYS} days`,
    )
  })

  it("lets a person with a plan's credit skip buying any, and warns of automatic reload", () => {
    show()

    expect(step(2)).toHaveTextContent('you can skip this until it runs out')
    expect(step(2)).toHaveTextContent('even while a plan’s credit is left')
  })

  it('says a key goes on working at Anthropic after it is removed or replaced here', () => {
    show()

    const line = item(/no longer use/)
    expect(line).toHaveTextContent('removing or replacing it here does not')
    expect(within(line).getByRole('link', { name: 'API keys page' })).toHaveAttribute(
      'href',
      'https://platform.claude.com/keys/api-keys',
    )
  })

  it.each([
    [/refused, not confirmed, or stopped/, 4],
    [/run out of credit/, 2],
    [/scoring, the interview or a question .* reached your own monthly limit/, 3],
  ])('sends %s to the step that fixes it', (trouble, number) => {
    show()

    const line = screen
      .getAllByRole('listitem')
      .filter((each) => !steps().includes(each))
      .find((each) => trouble.test(each.textContent))
    expect(line).toHaveTextContent(`step ${number}`)
  })

  it("names the monthly limit Anthropic sets, which the person cannot raise, beside their own", () => {
    show()

    const line = item(/reached your own monthly limit/)
    expect(line).toHaveTextContent('the one Anthropic sets for your account’s usage tier')
    expect(line).toHaveTextContent('you cannot raise in step 3')
    expect(line).toHaveTextContent('lifts on the first of the month')
  })

  it('says when the steps were read, and that they may have changed since', () => {
    show()

    expect(
      screen.getByText(/read from Anthropic’s pages on December 24, 2026.*may have changed/),
    ).toBeInTheDocument()
  })

  it("links only to Anthropic's own addresses, each in a new tab", () => {
    show()

    const links = screen.getAllByRole<HTMLAnchorElement>('link')
    expect(links.length).toBeGreaterThan(0)
    for (const link of links) {
      expect(['platform.claude.com', 'support.claude.com']).toContain(new URL(link.href).host)
      expect(link).toHaveAttribute('target', '_blank')
      expect(link).toHaveAttribute('rel', 'noopener noreferrer')
    }
  })
})
