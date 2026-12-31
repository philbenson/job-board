import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { asksBeforeLeaving } from '../../test/leaving.ts'
import { EditForm } from './EditForm.tsx'
import { DayField, LongTextField, TextField } from './Fields.tsx'
import { FoldedFields } from './FoldedFields.tsx'
import { type Problems, type SaveOutcome, useFormFields } from './useFormFields.ts'

const LABELS = { name: 'Name', about: 'About', day: 'Day', 'rating.score': 'Rating' }
type Name = keyof typeof LABELS
const START: Record<Name, string> = { name: 'Pier', about: '', day: '', 'rating.score': '' }

function Form({
  start = START,
  wrong = {},
  held = false,
  onSave = () => Promise.resolve(null),
  onUnsent,
}: {
  start?: Record<Name, string>
  wrong?: Problems
  held?: boolean
  onSave?: (typed: Record<Name, string>, changed: Name[]) => Promise<SaveOutcome>
  onUnsent?: () => () => void
}) {
  const fields = useFormFields(LABELS, start, held, onUnsent)
  const save = async () => {
    if (!fields.stops(wrong)) {
      fields.settle(await onSave(fields.typed, fields.changed))
    }
  }
  return (
    <EditForm name="Pier" fields={fields} about="the pier" held={held} onSave={() => void save()}>
      <TextField {...fields.field('name')} />
      <FoldedFields
        name="More of it"
        filled={start.about !== ''}
        refused={fields.refusedIn(['about', 'rating.score'])}
      >
        <LongTextField {...fields.field('about')} cap={5} rows={2} note="In a few words." />
        <TextField {...fields.field('rating.score')} />
      </FoldedFields>
      <DayField {...fields.field('day')} latest="2026-12-30" />
    </EditForm>
  )
}

const SAVE = { name: 'Save: the pier' }
const save = () => screen.getByRole('button', SAVE)
const folded = () => screen.getByText('More of it').closest('details')

describe('the fields of a form', () => {
  it('gives what was typed, and which fields are not as the form opened', async () => {
    const user = userEvent.setup()
    const onSave = vi.fn(() => Promise.resolve<SaveOutcome>(null))
    render(<Form onSave={onSave} />)
    await user.type(screen.getByLabelText('Name'), 's')
    await user.type(screen.getByLabelText('About'), 'Oak')
    await user.clear(screen.getByLabelText('About'))

    await user.click(save())

    expect(onSave).toHaveBeenCalledExactlyOnceWith({ ...START, name: 'Piers' }, ['name'])
    expect(screen.getByLabelText('Name')).toHaveValue('Piers')
  })

  it('is as it opened once what was typed is saved', async () => {
    const user = userEvent.setup()
    const letGo = vi.fn()
    const onUnsent = vi.fn(() => letGo)
    render(<Form onSave={() => Promise.resolve('made')} onUnsent={onUnsent} />)
    expect(asksBeforeLeaving()).toBe(false)
    expect(onUnsent).not.toHaveBeenCalled()
    await user.type(screen.getByLabelText('Name'), 's')
    expect(asksBeforeLeaving()).toBe(true)
    expect(onUnsent).toHaveBeenCalled()
    expect(letGo).not.toHaveBeenCalled()

    await user.click(save())

    expect(screen.getByLabelText('Name')).toHaveValue('Pier')
    expect(asksBeforeLeaving()).toBe(false)
    expect(letGo).toHaveBeenCalled()
  })

  it('shows each refusal beside its field, names them all, and goes to the first on the page', async () => {
    const user = userEvent.setup()
    const fields = { 'rating.score': 'Too high.', name: 'Too short.', elsewhere: 'And the rest.' }
    render(<Form onSave={() => Promise.resolve({ problem: 'Not saved.', fields })} />)

    await user.click(save())

    expect(screen.getByLabelText('Name')).toHaveAccessibleDescription('Too short.')
    expect(screen.getByLabelText('Rating')).toHaveAccessibleDescription('Too high.')
    expect(screen.getByLabelText('About')).toBeValid()
    expect(screen.getByRole('alert')).toHaveTextContent(
      'Nothing was saved. Look at: Rating and Name. And the rest.',
    )
    expect(screen.getByLabelText('Name')).toHaveFocus()
    expect(folded()).toHaveAttribute('open')

    await user.type(screen.getByLabelText('Rating'), '4')
    expect(screen.getByLabelText('Rating')).toBeValid()
    expect(screen.getByLabelText('Name')).toBeInvalid()
    expect(screen.getByRole('alert')).not.toBeEmptyDOMElement()

    await user.type(screen.getByLabelText('Name'), 's')
    expect(screen.getByRole('alert')).toBeEmptyDOMElement()
  })

  it('says the one sentence of a refusal that is about no field here', async () => {
    const user = userEvent.setup()
    const refusal = { problem: 'Not saved.', fields: { elsewhere: 'And the rest.' } }
    render(<Form onSave={() => Promise.resolve(refusal)} />)

    await user.click(save())

    expect(screen.getByRole('alert')).toHaveTextContent('Not saved.')
    expect(save()).toHaveFocus()
  })

  it('goes to a field that was folded away, and opens again at the next refusal', async () => {
    const user = userEvent.setup()
    render(<Form wrong={{ about: 'Too long.' }} />)
    expect(folded()).not.toHaveAttribute('open')

    await user.click(save())
    expect(folded()).toHaveAttribute('open')
    expect(screen.getByLabelText('About')).toHaveFocus()
    expect(screen.getByLabelText('About')).toHaveAccessibleDescription(
      'In a few words. Too long. 0 of 5 characters',
    )

    await user.click(screen.getByText('More of it'))
    await vi.waitFor(() => {
      expect(folded()).not.toHaveAttribute('open')
    })
    await user.click(save())
    expect(folded()).toHaveAttribute('open')
  })

  it('sends nothing while it is held', async () => {
    const user = userEvent.setup()
    const onSave = vi.fn(() => Promise.resolve<SaveOutcome>(null))
    render(<Form held onSave={onSave} />)

    await user.click(save())
    await user.type(screen.getByLabelText('Name'), 's{Enter}')

    expect(save()).toHaveAttribute('aria-disabled', 'true')
    expect(screen.getByLabelText('Name')).toHaveValue('Pier')
    expect(onSave).not.toHaveBeenCalled()
  })

  it('takes the last refusal away with the next save', async () => {
    const user = userEvent.setup()
    let answer: (outcome: SaveOutcome) => void = () => {}
    const onSave = vi
      .fn<() => Promise<SaveOutcome>>()
      .mockResolvedValueOnce({ problem: 'Not saved.' })
      .mockReturnValueOnce(new Promise((resolve) => (answer = resolve)))
    render(<Form onSave={onSave} />)
    await user.click(save())
    expect(screen.getByRole('alert')).toHaveTextContent('Not saved.')

    await user.click(save())

    expect(screen.getByRole('alert')).toBeEmptyDOMElement()
    await act(async () => {
      answer(null)
    })
  })

  it('opens what is folded from the start when a part of it is filled', () => {
    render(<Form start={{ ...START, about: 'Oak' }} />)

    expect(folded()).toHaveAttribute('open')
  })
})
