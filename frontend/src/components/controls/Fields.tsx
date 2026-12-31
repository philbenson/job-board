import { type ReactNode, useId } from 'react'
import { grouped, lengthOf } from '../wording/textAndNumbers.ts'
import { asStored } from './storedText.ts'

// Each field is held like the lists: aria-disabled and a guarded handler, never
// disabled, which would drop keyboard focus. A held box or list is drawn again from its
// value, unchanged.

/** A value a control sends, with the words it shows for it. */
export type Choice<Value extends string> = readonly [Value, string]

type FieldProps<Value> = {
  label: string
  held: boolean
  onChange: (next: Value) => void
}

/** A field that is typed or chosen. Its `problem` marks it as wrong, and '' does not. */
type TypedProps = FieldProps<string> & {
  value: string
  /** What the field is called in the body it is sent in. */
  name?: string | undefined
  problem?: string | undefined
}

/**
 * The words under a field, its note and then what is wrong with it, and what ties them to
 * it. They are no alert: `useFormFields` says that something is wrong and moves focus to
 * the field, whose description they are.
 */
function useWordsUnder(note: ReactNode, problem: string): {
  tied: { 'aria-describedby': string | undefined; 'aria-invalid': true | undefined }
  words: ReactNode
} {
  const id = useId()
  const lines = [note, problem].filter((line) => line !== undefined && line !== '')
  return {
    tied: {
      'aria-describedby': lines.map((_line, place) => `${id}${place}`).join(' ') || undefined,
      'aria-invalid': problem !== '' || undefined,
    },
    words: lines.map((line, place) => (
      // Their order is all that tells them apart, and it never changes.
      <span
        key={place}
        id={`${id}${place}`}
        className={line === problem ? 'under-field wrong' : 'under-field'}
      >
        {line}
      </span>
    )),
  }
}

export function YesNoField({
  label,
  checked,
  held,
  onChange,
}: FieldProps<boolean> & { checked: boolean }) {
  return (
    <label>
      <input
        type="checkbox"
        checked={checked}
        aria-disabled={held}
        onChange={(event) => {
          if (!held) {
            onChange(event.target.checked)
          }
        }}
      />
      {label}
    </label>
  )
}

/**
 * A whole number, typed as text that may hold commas: a number input would refuse them,
 * and the page says itself what is not a whole number. The note shows under the input
 * and describes it.
 */
export function WholeNumberField({
  label,
  value,
  held,
  onChange,
  name,
  note,
  problem = '',
}: TypedProps & { note?: string }) {
  const id = useId()
  const { tied, words } = useWordsUnder(note, problem)
  return (
    <p>
      <label htmlFor={id}>{label}</label>{' '}
      <input
        id={id}
        type="text"
        inputMode="numeric"
        name={name}
        value={value}
        readOnly={held}
        aria-disabled={held}
        {...tied}
        onChange={(event) => {
          if (!held) {
            onChange(event.target.value)
          }
        }}
      />
      {words}
    </p>
  )
}

/** A line of text, as wide as the page. */
export function TextField({
  label,
  value,
  held,
  onChange,
  name,
  note,
  problem = '',
  type = 'text',
}: TypedProps & { note?: ReactNode; type?: 'text' | 'url' }) {
  const id = useId()
  const { tied, words } = useWordsUnder(note, problem)
  return (
    <p>
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        className="whole-line"
        type={type}
        name={name}
        autoComplete="off"
        value={value}
        readOnly={held}
        aria-disabled={held}
        {...tied}
        onChange={(event) => {
          if (!held) {
            onChange(event.target.value)
          }
        }}
      />
      {words}
    </p>
  )
}

/** A text of several lines, with how long it is of the most it may be, where that is `cap`. */
export function LongTextField({
  label,
  value,
  held,
  onChange,
  name,
  note,
  problem = '',
  cap,
  rows,
}: TypedProps & { note?: string; cap?: number; rows: number }) {
  const id = useId()
  const countId = useId()
  const counted = cap !== undefined
  const { tied, words } = useWordsUnder(note, problem)
  return (
    <div className="long-field">
      <label htmlFor={id}>{label}</label>
      <textarea
        id={id}
        name={name}
        rows={rows}
        value={value}
        readOnly={held}
        aria-disabled={held}
        {...tied}
        aria-describedby={
          [tied['aria-describedby'], counted && countId].filter(Boolean).join(' ') || undefined
        }
        onChange={(event) => {
          if (!held) {
            onChange(event.target.value)
          }
        }}
      />
      {words}
      {counted && (
        <span id={countId} className="under-field">
          {grouped(lengthOf(asStored(value)))} of {grouped(cap)} characters
        </span>
      )}
    </div>
  )
}

/** A day, none of them after `latest`. */
export function DayField({
  label,
  value,
  held,
  onChange,
  name,
  note,
  problem = '',
  latest,
}: TypedProps & { note?: string; latest: string }) {
  const id = useId()
  const { tied, words } = useWordsUnder(note, problem)
  return (
    <p>
      <label htmlFor={id}>{label}</label>{' '}
      <input
        id={id}
        type="date"
        name={name}
        max={latest}
        value={value}
        readOnly={held}
        aria-disabled={held}
        {...tied}
        onChange={(event) => {
          if (!held) {
            onChange(event.target.value)
          }
        }}
      />
      {words}
    </p>
  )
}

export function ChoiceField({
  label,
  options,
  value,
  held,
  onChange,
  name,
  problem = '',
}: TypedProps & { options: readonly Choice<string>[] }) {
  const id = useId()
  const { tied, words } = useWordsUnder(undefined, problem)
  return (
    <p>
      <label htmlFor={id}>{label}</label>{' '}
      <select
        id={id}
        name={name}
        value={value}
        aria-disabled={held}
        {...tied}
        onChange={(event) => {
          if (!held) {
            onChange(event.target.value)
          }
        }}
      >
        {options.map(([optionValue, optionLabel]) => (
          <option key={optionValue} value={optionValue}>
            {optionLabel}
          </option>
        ))}
      </select>
      {words}
    </p>
  )
}
