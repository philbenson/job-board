import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { describe, expect, it } from 'vitest'
import { STATE_NAMES, type StateCode } from '../../api/profile.ts'
import { STATE_CHOICES } from '../profile/profileChoices.ts'
import { wholeNumberFrom } from '../wording/textAndNumbers.ts'
import { ChoiceSet } from './ChoiceSet.tsx'
import { ChoiceField, WholeNumberField, YesNoField } from './Fields.tsx'

function States({ initial, held = false }: { initial: StateCode[]; held?: boolean }) {
  const [states, setStates] = useState(initial)
  return (
    <>
      <ChoiceSet
        legend="States you can work from"
        choices={STATE_CHOICES}
        selected={states}
        onChange={setStates}
        held={held}
      />
      <output>{states.join(' ')}</output>
    </>
  )
}

describe('ChoiceSet', () => {
  it('names its group by its legend and offers every state by name, in the order of the names', () => {
    render(<States initial={[]} />)

    const group = screen.getByRole('group', { name: 'States you can work from' })
    const names = within(group)
      .getAllByRole('checkbox')
      .map((box) => box.closest('label')?.textContent)
    const expected = Object.values(STATE_NAMES).toSorted((a, b) => a.localeCompare(b))
    expect(names).toEqual(expected)
    expect(names).toHaveLength(51)
    expect(names.slice(0, 3)).toEqual(['Alabama', 'Alaska', 'Arizona'])
  })

  it('checks what is chosen and adds or drops a choice as it is ticked', async () => {
    const user = userEvent.setup()
    render(<States initial={['NY']} />)

    expect(screen.getByRole('checkbox', { name: 'New York' })).toBeChecked()
    await user.click(screen.getByRole('checkbox', { name: 'Maine' }))
    await user.click(screen.getByRole('checkbox', { name: 'New York' }))

    expect(screen.getByRole('status')).toHaveTextContent('ME')
    expect(screen.getByRole('checkbox', { name: 'New York' })).not.toBeChecked()
  })

  it('holds its boxes while held, changing nothing', async () => {
    const user = userEvent.setup()
    render(<States initial={['NY']} held />)
    const box = screen.getByRole('checkbox', { name: 'Maine' })

    expect(box).toHaveAttribute('aria-disabled', 'true')
    await user.click(box)

    expect(box).not.toBeChecked()
    expect(screen.getByRole('status')).toHaveTextContent('NY')
  })
})

describe('the single fields', () => {
  it('reads a whole number, its thousands grouped by commas or not, and nothing else as one', () => {
    expect(wholeNumberFrom('120000', 0, 2_000_000)).toBe(120_000)
    expect(wholeNumberFrom('120,000', 0, 2_000_000)).toBe(120_000)
    expect(wholeNumberFrom('1,000,000', 0, 2_000_000)).toBe(1_000_000)
    expect(wholeNumberFrom(' 7 ', 0, 2_000_000)).toBe(7)
    for (const typed of ['', '  ', '1.5', '-3', '1e5', '12 000', 'ten']) {
      expect(wholeNumberFrom(typed, 0, 2_000_000), typed).toBeNull()
    }
  })

  it.each(['3,5', '1,5', '120,00', '1200,000', '1,,000', ',7', '40,', ','])(
    'reads no number from %s, whose comma groups no thousands',
    (typed) => {
      expect(wholeNumberFrom(typed, 0, 2_000_000)).toBeNull()
    },
  )

  it('reads a number at either end of the range asked for, and none outside it', () => {
    expect(wholeNumberFrom('1', 1, 50)).toBe(1)
    expect(wholeNumberFrom('50', 1, 50)).toBe(50)
    for (const typed of ['0', '51', '99999999999999999999']) {
      expect(wholeNumberFrom(typed, 1, 50), typed).toBeNull()
    }
  })

  it('offers a number as text a keyboard of digits can fill, and holds it while held', async () => {
    function Floor({ held }: { held: boolean }) {
      const [typed, setTyped] = useState('')
      return <WholeNumberField label="Years of it" value={typed} onChange={setTyped} held={held} />
    }
    const user = userEvent.setup()
    const { rerender } = render(<Floor held={false} />)
    const input = screen.getByRole('textbox', { name: 'Years of it' })

    expect(input).toHaveAttribute('inputmode', 'numeric')
    await user.type(input, '12')
    expect(input).toHaveValue('12')

    rerender(<Floor held />)
    await user.type(input, '3')
    expect(input).toHaveValue('12')
    expect(input).toHaveAttribute('aria-disabled', 'true')
  })

  it('ticks a yes-or-no, and holds it while held', async () => {
    function Remote({ held }: { held: boolean }) {
      const [yes, setYes] = useState(false)
      return (
        <YesNoField label="A fully remote role is fine" checked={yes} onChange={setYes} held={held} />
      )
    }
    const user = userEvent.setup()
    const { rerender } = render(<Remote held={false} />)
    const box = screen.getByRole('checkbox', { name: 'A fully remote role is fine' })

    await user.click(box)
    expect(box).toBeChecked()
    rerender(<Remote held />)
    await user.click(box)
    expect(box).toBeChecked()
    expect(box).toHaveAttribute('aria-disabled', 'true')
  })

  it('chooses from a list, and holds it while held', async () => {
    function Published({ held }: { held: boolean }) {
      const [days, setDays] = useState('')
      return (
        <ChoiceField
          label="Published"
          options={[
            ['', 'Any time'],
            ['7', 'The last week'],
          ]}
          value={days}
          onChange={setDays}
          held={held}
        />
      )
    }
    const user = userEvent.setup()
    const { rerender } = render(<Published held={false} />)
    const select = screen.getByRole('combobox', { name: 'Published' })

    expect(select).toHaveValue('')
    await user.selectOptions(select, '7')
    expect(select).toHaveValue('7')
    rerender(<Published held />)
    await user.selectOptions(select, 'Any time')
    expect(select).toHaveValue('7')
    expect(select).toHaveAttribute('aria-disabled', 'true')
  })
})
