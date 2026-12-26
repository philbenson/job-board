import { fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { describe, expect, it } from 'vitest'
import { TextListEditor } from './TextListEditor.tsx'

// The editor as a part uses it: the part holds the list and the notice line.
function Rules({ initial, held = false }: { initial: string[]; held?: boolean }) {
  const [rules, setRules] = useState(initial)
  const [notice, setNotice] = useState('')
  return (
    <>
      <TextListEditor
        items={rules}
        onChange={(next) => {
          setRules(next)
          setNotice('')
        }}
        onNotice={setNotice}
        held={held}
        inputLabel="Add a rule"
        listLabel="Your own rules"
        oneNoun="A rule"
        itemNoun="rule"
        pluralNoun="rules"
        cap={3}
        maxLength={12}
      />
      <p role="status">{notice}</p>
    </>
  )
}

function shownRules(): string[] {
  const list = screen.queryByRole('list', { name: 'Your own rules' })
  return list === null
    ? []
    : within(list)
        .getAllByRole('listitem')
        .map((item) => item.firstChild?.textContent ?? '')
}

describe('TextListEditor', () => {
  it('speaks of its own noun, cap and longest length', async () => {
    const user = userEvent.setup()
    render(<Rules initial={['No travel', 'No nights']} />)
    const input = screen.getByRole('textbox', { name: 'Add a rule' })

    await user.type(input, 'NO TRAVEL{Enter}')
    expect(screen.getByRole('status')).toHaveTextContent('No travel is already in your list')

    fireEvent.change(input, { target: { value: 'x'.repeat(13) } })
    await user.type(input, '{Enter}')
    expect(screen.getByRole('status')).toHaveTextContent(
      `A rule can be at most 12 characters: ${'x'.repeat(13)}`,
    )

    fireEvent.change(input, { target: { value: 'x'.repeat(12) } })
    await user.type(input, '{Enter}')
    expect(shownRules()).toEqual(['No travel', 'No nights', 'x'.repeat(12)])
    expect(screen.getByRole('status')).toHaveTextContent(`${'x'.repeat(12)} added`)

    await user.type(input, 'No weekends{Enter}')
    expect(shownRules()).toHaveLength(3)
    expect(screen.getByRole('status')).toHaveTextContent('You can list at most 3 rules')
  })

  it('removes one item for an Enter held down on its Remove, which passes focus to the next', async () => {
    const user = userEvent.setup()
    render(<Rules initial={['No travel', 'No nights', 'No calls']} />)
    screen.getByRole('button', { name: 'Remove No travel' }).focus()

    await user.keyboard('{Enter>6/}')

    expect(shownRules()).toEqual(['No nights', 'No calls'])
    expect(screen.getByRole('button', { name: 'Remove No nights' })).toHaveFocus()

    await user.keyboard('{Enter}')

    expect(shownRules()).toEqual(['No calls'])
  })

  it('keeps saying what was added while the Enter that added it is held down', async () => {
    const user = userEvent.setup()
    render(<Rules initial={[]} />)
    await user.type(screen.getByRole('textbox', { name: 'Add a rule' }), 'No travel')

    await user.keyboard('{Enter>30/}')

    expect(shownRules()).toEqual(['No travel'])
    expect(screen.getByRole('status')).toHaveTextContent('No travel added')
  })

  it('shows an empty list as nothing when it has no words for one', () => {
    render(<Rules initial={[]} />)

    expect(screen.queryByRole('list')).not.toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: 'Add a rule' })).toHaveValue('')
  })

  it('holds every control while held, changing nothing', async () => {
    const user = userEvent.setup()
    render(<Rules initial={['No travel']} held />)
    const input = screen.getByRole('textbox', { name: 'Add a rule' })

    for (const control of [
      input,
      screen.getByRole('button', { name: 'Add rule' }),
      screen.getByRole('button', { name: 'Remove No travel' }),
    ]) {
      expect(control).toHaveAttribute('aria-disabled', 'true')
      expect(control).not.toBeDisabled()
    }
    await user.type(input, 'No nights{Enter}')
    await user.click(screen.getByRole('button', { name: 'Remove No travel' }))

    expect(shownRules()).toEqual(['No travel'])
    expect(input).toHaveValue('')
  })

  it('adds nothing typed before the hold, by Add or by Enter, while held', async () => {
    const user = userEvent.setup()
    const { rerender } = render(<Rules initial={['No travel']} />)
    const input = screen.getByRole('textbox', { name: 'Add a rule' })
    await user.type(input, 'No nights')

    rerender(<Rules initial={['No travel']} held />)
    await user.click(screen.getByRole('button', { name: 'Add rule' }))
    await user.type(input, '{Enter}')

    expect(shownRules()).toEqual(['No travel'])
    expect(input).toHaveValue('No nights')
  })

  it('takes a letter filler alone, which shows nothing, as blank', async () => {
    const user = userEvent.setup()
    render(<Rules initial={[]} />)
    const input = screen.getByRole('textbox', { name: 'Add a rule' })

    await user.type(input, '\u3164{Enter}')

    expect(shownRules()).toEqual([])
    expect(input).toHaveValue('')
    expect(screen.getByRole('status')).toHaveTextContent('Type a rule first')
  })

  it('trims invisible format characters with the whitespace at both ends, as the backend does', async () => {
    const user = userEvent.setup()
    render(<Rules initial={[]} />)
    const input = screen.getByRole('textbox', { name: 'Add a rule' })

    // A zero-width space alone is blank.
    fireEvent.change(input, { target: { value: ' \u200B ' } })
    await user.type(input, '{Enter}')
    expect(shownRules()).toEqual([])
    expect(input).toHaveValue('')
    expect(screen.getByRole('status')).toHaveTextContent('Type a rule first')

    // A zero-width space and a byte order mark at the ends do not count
    // towards the longest length.
    fireEvent.change(input, { target: { value: `\u200B${'x'.repeat(12)}\uFEFF ` } })
    await user.type(input, '{Enter}')
    expect(screen.getByRole('status')).toHaveTextContent(`${'x'.repeat(12)} added`)

    // A direction control stays, for the backend to refuse.
    fireEvent.change(input, { target: { value: '\u2066No nights' } })
    await user.type(input, '{Enter}')
    expect(shownRules()).toEqual(['x'.repeat(12), '\u2066No nights'])
  })

  it('keeps a flag spelled in tags whole at the end, as the backend does, and trims other tags', async () => {
    const user = userEvent.setup()
    render(<Rules initial={[]} />)
    const input = screen.getByRole('textbox', { name: 'Add a rule' })
    const tags = '\u{E0067}\u{E0062}\u{E0073}\u{E0063}\u{E0074}\u{E007F}'
    const scotland = `\u{1F3F4}${tags}`

    fireEvent.change(input, { target: { value: `In ${scotland}\u200B ` } })
    await user.type(input, '{Enter}')
    fireEvent.change(input, { target: { value: `No nights${tags}` } })
    await user.type(input, '{Enter}')

    expect(shownRules()).toEqual([`In ${scotland}`, 'No nights'])
  })

  describe('when the list is replaced from outside', () => {
    function given(items: string[]) {
      return (
        <>
          <TextListEditor
            items={items}
            onChange={() => {}}
            onNotice={() => {}}
            held={false}
            inputLabel="Add a rule"
            listLabel="Your own rules"
            oneNoun="A rule"
            itemNoun="rule"
            pluralNoun="rules"
            cap={3}
            maxLength={12}
          />
          <button type="button">Elsewhere</button>
        </>
      )
    }

    it('moves focus to the input when the Remove that had it went with its item', () => {
      const { rerender } = render(given(['No travel', 'No nights']))
      screen.getByRole('button', { name: 'Remove No nights' }).focus()

      rerender(given(['No travel']))

      expect(screen.getByRole('textbox', { name: 'Add a rule' })).toHaveFocus()
    })

    it('leaves focus on a Remove whose item stays', () => {
      const { rerender } = render(given(['No travel', 'No nights']))
      const kept = screen.getByRole('button', { name: 'Remove No travel' })
      kept.focus()

      rerender(given(['No travel']))

      expect(kept).toHaveFocus()
    })

    it('takes no focus when none was on a Remove that went', () => {
      const { rerender } = render(given(['No travel', 'No nights']))
      screen.getByRole('button', { name: 'Remove No nights' }).focus()
      const elsewhere = screen.getByRole('button', { name: 'Elsewhere' })
      elsewhere.focus()

      rerender(given(['No travel']))
      expect(elsewhere).toHaveFocus()

      elsewhere.blur()
      rerender(given([]))
      expect(document.body).toHaveFocus()
    })
  })
})
