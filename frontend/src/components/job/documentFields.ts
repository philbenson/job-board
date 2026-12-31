import type { DocumentToWrite, JobDocument } from '../../api/jobDocuments.ts'
import {
  MAX_DOCUMENT_ABOUT_LENGTH,
  MAX_DOCUMENT_LENGTH,
  MAX_JOB_DETAIL_LENGTH,
} from '../../api/serviceLimits.ts'
import { asStored } from '../controls/storedText.ts'
import type { Problems } from '../controls/useFormFields.ts'
import { whyNothingHappens } from '../controls/whyNothingHappens.ts'
import { DAY_TO_COME, isToCome } from '../wording/dayText.ts'
import { lengthOf } from '../wording/textAndNumbers.ts'

/** A field of the form, by the name that it is sent by. */
export type DocumentField = keyof DocumentToWrite
export type TypedDocument = Record<DocumentField, string>

export const DOCUMENT_LABELS: TypedDocument = {
  kind: 'Kind',
  title: 'Title',
  about: 'What it is and how it stands',
  written_on: 'Day it was written',
  text: 'Text',
}

const MOST: readonly (readonly [DocumentField, number])[] = [
  ['title', MAX_JOB_DETAIL_LENGTH],
  ['about', MAX_DOCUMENT_ABOUT_LENGTH],
  ['text', MAX_DOCUMENT_LENGTH],
]

/** The fields as the form opens, all empty for a new document. */
export function typedFrom(kept: JobDocument | null): TypedDocument {
  return {
    kind: kept?.kind ?? '',
    title: kept?.title ?? '',
    about: kept?.about ?? '',
    written_on: kept?.written_on ?? '',
    text: kept?.text ?? '',
  }
}

/** What the page can tell is wrong before it sends anything. */
export function wrongWith(typed: TypedDocument, opened: TypedDocument): Problems {
  const problems: Problems = {}
  for (const [name, most] of MOST) {
    const length = lengthOf(asStored(typed[name]))
    if (length > most) {
      problems[name] = whyNothingHappens('save', length, most)
    }
  }
  if (typed.kind === '') {
    problems.kind = 'Choose what kind of document it is.'
  }
  if (asStored(typed.title) === '') {
    problems.title = 'Give it a title.'
  }
  if (asStored(typed.text) === '') {
    problems.text = 'Paste its text.'
  }
  const day = typed.written_on
  if (day !== '' && day !== opened.written_on && isToCome(day)) {
    problems.written_on = DAY_TO_COME
  }
  return problems
}

/** All that the form says of a document, null for a part that there is none of. */
export function documentSaid(typed: TypedDocument): DocumentToWrite {
  return {
    // The form offers the kinds that there are, and `wrongWith` lets none but those through.
    kind: typed.kind as DocumentToWrite['kind'],
    title: typed.title,
    about: asStored(typed.about) === '' ? null : typed.about,
    written_on: typed.written_on === '' ? null : typed.written_on,
    text: typed.text,
  }
}

/** Whether a document is what was sent, which the service trims and composes as it keeps it. */
export function isWhatWasSent(kept: JobDocument, sent: DocumentToWrite): boolean {
  return (Object.keys(DOCUMENT_LABELS) as DocumentField[]).every(
    (name) => asStored(kept[name] ?? '') === asStored(sent[name] ?? ''),
  )
}
