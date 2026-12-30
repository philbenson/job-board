import type { TailoredLine, WrittenResume } from '../../api/tailoredResumes.ts'
import { type PartLevel, WrittenPart } from './LeadWriting.tsx'
import { WHAT_WAS_CHECKED, notKept } from './tailoredText.ts'

/**
 * A resume as the model wrote it, in its order, to be read first and checked
 * second: each line opens on the lines of the person's own that it came from.
 * One that gave way to their own words is marked, and has nothing to open.
 */
export function TailoredLines({ resume, level }: { resume: WrittenResume; level: PartLevel }) {
  const { source, contact, sections } = resume
  const theirs = (numbers: number[]): string =>
    numbers.map((number) => source[number - 1]).join('\n')
  return (
    <>
      <p>{WHAT_WAS_CHECKED}</p>
      {notKept(resume).map((said) => (
        <p key={said}>{said}</p>
      ))}
      {contact.length > 0 && <p className="said">{theirs(contact)}</p>}
      {/* Keyed by place: a model may give two sections one heading. */}
      {sections.map(({ heading, lines }, place) => (
        <WrittenPart
          key={place}
          heading={heading}
          level={level}
          lines={lines.map((line, at) => (
            <Line
              key={at}
              line={line}
              theirs={theirs(line.rests_on)}
              place={`line ${at + 1} under ${heading}`}
            />
          ))}
        />
      ))}
    </>
  )
}

function Line({ line, theirs, place }: { line: TailoredLine; theirs: string; place: string }) {
  return (
    <>
      <span className="said">{line.text}</span>{' '}
      {line.own_words ? (
        <span className="tag">Your own words</span>
      ) : (
        <details>
          <summary>
            From your resume<span className="visually-hidden">, for {place}</span>
          </summary>
          <p className="said">{theirs}</p>
        </details>
      )}
    </>
  )
}
