import { useId, useState, type FormEvent } from 'react'
import type { Choice } from '../controls/Fields.tsx'
import { ignoreHeldEnter } from '../controls/ignoreHeldEnter.ts'
import { useUnadded } from '../controls/unaddedText.ts'
import { useRemoveFocus } from '../controls/useRemoveFocus.ts'
import { composed } from '../wording/textAndNumbers.ts'

// A row's own key: its exact fields. Two stored items can share `keyOf`
// where this browser folds case further than the backend, which kept them
// apart; a key they share would draw one row for both.
function rowKey(item: unknown): string {
  return JSON.stringify(item)
}

export type SecondInput =
  | { kind: 'text'; label: string }
  | { kind: 'number'; label: string }
  | { kind: 'select'; label: string; options: readonly Choice<string>[] }

/** The item two typed values make, or why they make none. */
export type Made<Item> = { item: Item } | { notice: string }

type PairsEditorProps<Item> = {
  legend: string
  listLabel: string
  items: readonly Item[]
  onChange: (next: Item[]) => void
  /**
   * What an Add came to, for the part's notice line: why it was refused or, after
   * `onChange`, what it added.
   */
  onNotice: (notice: string) => void
  held: boolean
  firstLabel: string
  second: SecondInput
  /** As its Add names it: "office". */
  itemNoun: string
  /** `first` comes trimmed, composed and never blank, and `second` as typed or chosen. */
  itemFrom: (first: string, second: string) => Made<Item>
  /** The same for two items that the backend takes as one, to refuse a repeat. */
  keyOf: (item: Item) => string
  /** For its Remove and for notices. */
  nameOf: (item: Item) => string
  shownAs: (item: Item) => string
  cap: number
  /** As a sentence goes on: "offices". */
  pluralNoun: string
}

/**
 * A list of pairs, such as a city and days a week: two labelled inputs and Add, then
 * each item with a Remove named for it. An Add is refused, with a notice, for a blank
 * first part, what `itemFrom` refuses, a repeat by `keyOf`, or a list at its cap. One
 * that works says so, and a held control keeps focus but changes nothing, as in
 * TextListEditor.
 */
export function PairsEditor<Item>({
  legend,
  listLabel,
  items,
  onChange,
  onNotice,
  held,
  firstLabel,
  second,
  itemNoun,
  itemFrom,
  keyOf,
  nameOf,
  shownAs,
  cap,
  pluralNoun,
}: PairsEditorProps<Item>) {
  const secondStart = second.kind === 'select' ? (second.options[0]?.[0] ?? '') : ''
  const [first, setFirst] = useState('')
  const [secondValue, setSecondValue] = useState(secondStart)
  const { input: firstInput, removeButton, removing } = useRemoveFocus(items)
  const firstId = useId()
  const secondId = useId()
  const firstTyped = composed(first) !== ''
  // A choice always has a value, so only a typed second part counts alone.
  const secondAlone = !firstTyped && second.kind !== 'select' && composed(secondValue) !== ''
  useUnadded(
    firstTyped ? firstLabel : secondAlone ? second.label : null,
    secondAlone ? firstLabel : undefined,
  )

  function remove(item: Item): void {
    if (held) {
      return
    }
    const at = items.indexOf(item)
    const next = items[at + 1] ?? items[at - 1]
    removing(next === undefined ? null : rowKey(next))
    onChange(items.filter((listed) => listed !== item))
  }

  function add(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault()
    if (held) {
      return
    }
    const text = composed(first)
    if (text === '') {
      setFirst('')
      onNotice(`Fill in “${firstLabel}” first`)
      return
    }
    const made = itemFrom(text, secondValue)
    if ('notice' in made) {
      onNotice(made.notice)
      return
    }
    const key = keyOf(made.item)
    const existing = items.find((listed) => keyOf(listed) === key)
    if (existing !== undefined) {
      onNotice(`${nameOf(existing)} is already in your list`)
      return
    }
    if (items.length >= cap) {
      onNotice(`You can list at most ${cap} ${pluralNoun}`)
      return
    }
    onChange([...items, made.item])
    onNotice(`${nameOf(made.item)} added`)
    setFirst('')
    setSecondValue(secondStart)
  }

  return (
    <fieldset>
      <legend>{legend}</legend>
      {items.length > 0 && (
        <ul aria-label={listLabel}>
          {items.map((item) => {
            const key = rowKey(item)
            return (
              <li key={key}>
                <span>{shownAs(item)}</span>{' '}
                <button
                  type="button"
                  aria-label={`Remove ${nameOf(item)}`}
                  aria-disabled={held}
                  ref={removeButton(key)}
                  onKeyDown={ignoreHeldEnter}
                  onClick={() => {
                    remove(item)
                  }}
                >
                  Remove
                </button>
              </li>
            )
          })}
        </ul>
      )}
      <form onSubmit={add} onKeyDown={ignoreHeldEnter}>
        <label htmlFor={firstId}>{firstLabel}</label>{' '}
        <input
          id={firstId}
          ref={firstInput}
          type="text"
          value={first}
          readOnly={held}
          aria-disabled={held}
          onChange={(event) => {
            if (!held) {
              setFirst(event.target.value)
            }
          }}
        />{' '}
        <label htmlFor={secondId}>{second.label}</label>{' '}
        {second.kind === 'select' ? (
          <select
            id={secondId}
            value={secondValue}
            aria-disabled={held}
            onChange={(event) => {
              if (!held) {
                setSecondValue(event.target.value)
              }
            }}
          >
            {second.options.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        ) : (
          <input
            id={secondId}
            type="text"
            inputMode={second.kind === 'number' ? 'numeric' : undefined}
            value={secondValue}
            readOnly={held}
            aria-disabled={held}
            onChange={(event) => {
              if (!held) {
                setSecondValue(event.target.value)
              }
            }}
          />
        )}{' '}
        {/* Named for its item, after the word it shows, for the reasons `ProfilePart`
            gives. */}
        <button type="submit" aria-disabled={held}>
          Add{' '}
          <span className="visually-hidden">{itemNoun}</span>
        </button>
      </form>
    </fieldset>
  )
}
