import { type ReactNode, useId, useState } from 'react'
import {
  EVERY_LEAD,
  type LeadQuery,
  type LeadSort,
  type Workplace,
  WORKPLACE_NAMES,
} from '../../api/leads.ts'
import { MAX_SEARCH_LENGTH } from '../../api/serviceLimits.ts'
import { ChoiceSet } from '../controls/ChoiceSet.tsx'
import { type Choice, ChoiceField, YesNoField } from '../controls/Fields.tsx'
import { WITHIN_CHOICES } from './leadSearchText.ts'

const WORKPLACE_CHOICES = Object.entries(WORKPLACE_NAMES) as [Workplace, string][]

const OPEN = 'open'
const CLOSED = 'closed'
const JOBS_CHOICES: readonly Choice<string>[] = [
  [OPEN, 'Open jobs'],
  [CLOSED, 'Closed jobs'],
]

const SORT_CHOICES: readonly Choice<LeadSort>[] = [
  ['best', 'Best first'],
  ['newest', 'Newest first'],
  ['pay', 'Highest posted pay first'],
]

/**
 * What to look for among the leads, and how to order and group them. Nothing is asked
 * while it is being filled in. Neither Find nor Clear is held while leads are read,
 * since each takes the place of the search before it. `shown` is what the list on show
 * was asked with, to start from: the form leaves the page while there are no open leads,
 * and comes back with the order that the person chose. `weighing` is whether they are still
 * weighing any job: nobody else is offered to find those alone.
 */
export function LeadFilter({
  shown,
  weighing,
  onFind,
}: {
  shown: LeadQuery
  weighing: boolean
  onFind: (query: LeadQuery) => void
}) {
  const [typed, setTyped] = useState(shown)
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
          company: tidied(typed.company),
          place: tidied(typed.place),
        })
      }}
    >
      <h3 id={headingId}>Find a lead</h3>
      <ChoiceField
        label="Jobs"
        options={JOBS_CHOICES}
        value={typed.closed ? CLOSED : OPEN}
        held={false}
        onChange={(jobs) => {
          edit({ closed: jobs === CLOSED })
        }}
      />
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
        A city, with its suburbs, or a state or a country. New York and Washington are the
        cities: type NY or WA for the states.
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
      {(weighing || shown.still_weighing) && (
        <p>
          <YesNoField
            label="Only jobs you are still weighing"
            checked={typed.still_weighing}
            held={false}
            onChange={(still_weighing) => {
              edit({ still_weighing })
            }}
          />
        </p>
      )}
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
        gives no date or no pay comes last when the order goes by it, unless you starred it.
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

// Pasted text can hold tabs and line breaks, which the service refuses.
function tidied(text: string | null): string | null {
  return text?.trim().replace(/\s+/g, ' ') || null
}
