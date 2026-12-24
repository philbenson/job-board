import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { KeySetup } from './KeySetup.tsx'
import {
  FULL_LENGTH_DAY_USD,
  HUNDRED_RATINGS_USD,
  INTERVIEW_USD,
  PRICES_READ,
  PRICING_PAGE,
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

  it('shows the three costs as estimates, with the date and a link to the prices', () => {
    show()

    expect(
      screen.getByText((text) => /estimate/.test(text) && text.includes(PRICES_READ)),
    ).toBeInTheDocument()
    expect(item(/100 postings/)).toHaveTextContent(`About $${HUNDRED_RATINGS_USD} `)
    expect(item(/one interview/)).toHaveTextContent(`About $${INTERVIEW_USD} `)
    expect(item(/a day of scoring/)).toHaveTextContent(`At most about $${FULL_LENGTH_DAY_USD} `)
    expect(screen.getByRole('link', { name: 'current prices' })).toHaveAttribute(
      'href',
      PRICING_PAGE,
    )
  })

  it.each([
    [/refused, or stopped/, 4],
    [/run out of credit/, 2],
    [/monthly limit/, 3],
  ])('sends %s to the step that fixes it', (trouble, number) => {
    show()

    const line = screen
      .getAllByRole('listitem')
      .filter((each) => !steps().includes(each))
      .find((each) => trouble.test(each.textContent))
    expect(line).toHaveTextContent(`step ${number}`)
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
