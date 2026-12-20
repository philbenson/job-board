import { type ReactNode, useId, useState } from 'react'
import {
  EVERY_LEAD,
  type LeadQuery,
  type LeadSort,
  MAX_SEARCH_LENGTH,
  type Workplace,
  WORKPLACE_NAMES,
} from '../api/leads.ts'
import { ChoiceSet } from './ChoiceSet.tsx'
import type { Choice } from './profileChoices.ts'
import { ChoiceField, YesNoField } from './ProfileFields.tsx'

const WORKPLACE_CHOICES = Object.entries(WORKPLACE_NAMES) as [Workplace, string][]

// In days, as text, since a select holds nothing else.
const WITHIN_CHOICES: readonly Choice<string>[] = [
  ['', 'Any time'],
  ['3', 'The last 3 days'],
  ['7', 'The last week'],
  ['14', 'The last 2 weeks'],
  ['30', 'The last 30 days'],
]

const SORT_CHOICES: readonly Choice<LeadSort>[] = [
  ['best', 'Best first'],
  ['newest', 'Newest first'],
  ['pay', 'Highest posted pay first'],
]

/**
 * What to look for among the leads, and how to order and group them. Nothing
 * is asked while it is being filled in: Find sends it all, and Clear empties it
 * and asks for every lead again. Neither is held while leads are read, since
 * each takes the place of the search before it.
 */
export function LeadFilter({ onFind }: { onFind: (query: LeadQuery) => void }) {
  const [typed, setTyped] = useState(EVERY_LEAD)
  const headingId = useId()
  const edit = (change: Partial<LeadQuery>): void => {
    setTyped((query) => ({ ...query, ...change }))
  }

  return (
    <form
      role="search"
      aria-labelledby={headingId}
      onSubmit={(event) => {
        event.preventDefault()
        onFind({
          ...typed,
          company: typed.company?.trim() || null,
          place: typed.place?.trim() || null,
        })
      }}
    >
      <h3 id={headingId}>Find a lead</h3>
      <TextField
        label="Company"
        value={typed.company}
        onChange={(company) => {
          edit({ company })
        }}
      />
      <TextField
        label="Place"
        value={typed.place}
        onChange={(place) => {
          edit({ place })
        }}
      >
        A city, with its suburbs, or a state or a country.
      </TextField>
      <ChoiceSet
        legend="Workplace"
        choices={WORKPLACE_CHOICES}
        selected={typed.workplaces}
        held={false}
        onChange={(workplaces) => {
          edit({ workplaces })
        }}
      />
      <ChoiceField
        label="Published"
        options={WITHIN_CHOICES}
        value={String(typed.published_within_days ?? '')}
        held={false}
        onChange={(days) => {
          edit({ published_within_days: days === '' ? null : Number(days) })
        }}
      />
      <ChoiceField
        label="Order"
        options={SORT_CHOICES}
        value={typed.sort}
        held={false}
        onChange={(sort) => {
          edit({ sort: sort as LeadSort })
        }}
      />
      <p>
        <YesNoField
          label="Keep each company’s leads together"
          checked={typed.by_company}
          held={false}
          onChange={(by_company) => {
            edit({ by_company })
          }}
        />
      </p>
      <button type="submit">
        Find <span className="visually-hidden">leads</span>
      </button>{' '}
      <button
        type="button"
        onClick={() => {
          setTyped(EVERY_LEAD)
          onFind(EVERY_LEAD)
        }}
      >
        Clear <span className="visually-hidden">what to find</span>
      </button>
      <p>
        A posting that gives no date or no workplace is left out when you ask for one. One that
        gives no date or no pay comes last when the order goes by it.
      </p>
    </form>
  )
}

function TextField({
  label,
  value,
  onChange,
  children,
}: {
  label: string
  value: string | null
  onChange: (next: string) => void
  children?: ReactNode
}) {
  const id = useId()
  const noteId = useId()
  return (
    <p>
      <label htmlFor={id}>{label}</label>{' '}
      <input
        id={id}
        type="text"
        autoComplete="off"
        maxLength={MAX_SEARCH_LENGTH}
        value={value ?? ''}
        aria-describedby={children === undefined ? undefined : noteId}
        onChange={(event) => {
          onChange(event.target.value)
        }}
      />
      {children !== undefined && (
        <>
          <br />
          <span id={noteId}>{children}</span>
        </>
      )}
    </p>
  )
}
