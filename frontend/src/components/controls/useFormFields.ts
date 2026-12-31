import { type RefObject, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import { focusHere } from './focusHere.ts'
import { useAskBeforeLeaving } from './useAskBeforeLeaving.ts'
import { type StatusWords, useStatusLine } from './useStatusLine.ts'
import { type OnUnsent, useUnsent } from './useUnsent.ts'

/** What is wrong with each field of a form that something is wrong with. */
export type Problems = Record<string, string>

/** What a save came to: the sentence to show, or null when there is nothing to say. */
export type SaveOutcome = 'made' | { problem: string; fields?: Problems | undefined } | null

type Typed<Name extends string> = Record<Name, string>

export type FormFields<Name extends string> = {
  form: RefObject<HTMLFormElement | null>
  typed: Typed<Name>
  /** The fields that are not as they were when the form opened. */
  changed: Name[]
  /** The words at the foot of the form. */
  said: StatusWords
  field: (name: Name) => {
    label: string
    name: Name
    value: string
    held: boolean
    problem: string | undefined
    onChange: (next: string) => void
  }
  /** How many saves were refused, when one of `names` is a reason of the last; else 0. */
  refusedIn: (names: readonly Name[]) => number
  /** Shows what is wrong before anything is sent, and returns whether anything is. */
  stops: (problems: Problems) => boolean
  /** Shows what a save came to. One that was made empties the form, if it is to be used again. */
  settle: (outcome: SaveOutcome) => void
}

const ALL = new Intl.ListFormat('en', { type: 'conjunction' })
const NO_WORDS = () => () => {}

/**
 * The fields of a form as they are typed, each a text, by the names that they are sent
 * by. What is typed stays through every refusal. While a field is not as the form opened,
 * the browser asks before the page is left, and `onUnsent` keeps the form on the page.
 *
 * A refusal shows beside the field that it is about, and focus goes to the first of
 * those, unless the person has left the form. The line at the foot names them all, since
 * one can be out of sight. A field's refusal goes as soon as the field is changed, and
 * that line with the last of them.
 */
export function useFormFields<Name extends string>(
  labels: Record<Name, string>,
  start: Typed<Name>,
  held: boolean,
  onUnsent: OnUnsent = NO_WORDS,
): FormFields<Name> {
  const form = useRef<HTMLFormElement>(null)
  const [opened] = useState(start)
  const [typed, setTyped] = useState(start)
  const [problems, setProblems] = useState<Problems>({})
  const [said, say] = useStatusLine()
  const changed = (Object.keys(opened) as Name[]).filter((name) => typed[name] !== opened[name])
  useAskBeforeLeaving(changed.length > 0)
  useUnsent(changed.length > 0, onUnsent)

  const refuse = (found: Problems, otherwise: string): void => {
    const isHere = (name: string): name is Name => Object.hasOwn(labels, name)
    const here = Object.keys(found).filter(isHere)
    const elsewhere = Object.entries(found).filter(([name]) => !isHere(name))
    const wrong = here.map((name) => labels[name])
    const words = [
      wrong.length > 0 ? `Nothing was saved. Look at: ${ALL.format(wrong)}.` : otherwise,
      ...(wrong.length > 0 ? elsewhere.map(([, says]) => says) : []),
    ].join(' ')
    const wasHere = focusHere(form.current)
    // The field is marked, and any part that hid it is open, by the time it gets focus.
    flushSync(() => {
      setProblems(Object.fromEntries(here.map((name) => [name, found[name]])))
      say(words)
    })
    if (wasHere) {
      form.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus()
    }
  }

  return {
    form,
    typed,
    changed,
    said,
    field: (name) => ({
      label: labels[name],
      name,
      value: typed[name],
      held,
      problem: problems[name],
      onChange: (next) => {
        setTyped((now) => ({ ...now, [name]: next }))
        const { [name]: here, ...others } = problems
        if (here !== undefined) {
          setProblems(others)
          if (Object.keys(others).length === 0) {
            say('')
          }
        }
      },
    }),
    refusedIn: (names) => (names.some((name) => problems[name] !== undefined) ? said.times : 0),
    stops: (found) => {
      const all = { ...unfinishedDays(form.current), ...found }
      const any = Object.keys(all).length > 0
      if (any) {
        refuse(all, '')
      } else {
        setProblems({})
        say('')
      }
      return any
    },
    settle: (outcome) => {
      if (outcome === 'made') {
        setTyped(opened)
      } else if (outcome !== null) {
        refuse(outcome.fields ?? {}, outcome.problem)
      }
    },
  }
}

/**
 * The fields that hold part of a day, by their names. The browser gives such a field's
 * value as empty, so without this the part typed would be dropped without a word.
 */
function unfinishedDays(form: HTMLFormElement | null): Problems {
  const days = form?.querySelectorAll<HTMLInputElement>('input[type="date"]') ?? []
  return Object.fromEntries(
    [...days]
      .filter((day) => day.validity.badInput)
      .map((day) => [day.name, 'Type the whole day, or clear the field.']),
  )
}
