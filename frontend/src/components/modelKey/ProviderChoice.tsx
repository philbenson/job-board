import { useId } from 'react'
import type { ModelProvidersBody, ProviderCode } from '../../api/modelProviders.ts'
import { costText } from './costText.ts'

/**
 * The choice of whose model works for the person, one of those offered, each
 * with about what it costs. It says which is cheaper and never which is better:
 * nobody has measured that. While `held` the choice stays as it is, by
 * aria-disabled as the panel's buttons are, so focus stays on it.
 */
export function ProviderChoice({
  offered,
  chosen,
  held,
  onChoose,
}: {
  offered: ModelProvidersBody
  chosen: ProviderCode
  held: boolean
  onChoose: (code: ProviderCode) => void
}) {
  const group = useId()
  const noteId = useId()
  return (
    <fieldset aria-describedby={noteId}>
      <legend>Which company’s model to use</legend>
      {offered.providers.map(({ code, name, costs }) => (
        <div key={code}>
          <label>
            <input
              type="radio"
              name={group}
              checked={code === chosen}
              aria-disabled={held}
              onChange={() => {
                if (!held) {
                  onChoose(code)
                }
              }}
            />{' '}
            {name}, about {costText(costs.hundred_ratings)} to rate 100 postings
          </label>
        </div>
      ))}
      <p id={noteId}>
        How well the ratings fit has not been measured with any of them, so this is a choice about
        cost and about which company you have an account with. The costs are estimates.
      </p>
    </fieldset>
  )
}
