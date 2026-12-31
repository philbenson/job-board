import type { ReactNode } from 'react'
import { ignoreHeldEnter } from './ignoreHeldEnter.ts'
import { StatusLine } from './StatusLine.tsx'
import type { FormFields } from './useFormFields.ts'

/**
 * A form of the `fields` that `useFormFields` holds, with its Save at the foot, and the
 * line that says why nothing was saved. `about` is what the form is of, for a screen
 * reader's list of buttons, since the page may have several.
 */
export function EditForm<Name extends string>({
  name,
  fields: { form, said },
  save = 'Save',
  about,
  held,
  onSave,
  onCancel,
  children,
}: {
  name: string
  fields: Pick<FormFields<Name>, 'form' | 'said'>
  save?: string
  about: string
  held: boolean
  onSave: () => void
  onCancel?: () => void
  children: ReactNode
}) {
  return (
    <form
      ref={form}
      noValidate
      aria-label={name}
      onKeyDown={ignoreHeldEnter}
      onSubmit={(event) => {
        event.preventDefault()
        if (!held) {
          onSave()
        }
      }}
    >
      {children}
      <button type="submit" aria-disabled={held} aria-label={`${save}: ${about}`}>
        {save}
      </button>
      {onCancel !== undefined && (
        <>
          {' '}
          <button
            type="button"
            aria-disabled={held}
            aria-label={`Cancel: ${about}`}
            onClick={held ? undefined : onCancel}
          >
            Cancel
          </button>
        </>
      )}
      <StatusLine {...said} role="alert" />
    </form>
  )
}
