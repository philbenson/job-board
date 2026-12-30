import { expect, it } from 'vitest'

// Which folder here may import which: the rule, and the reason for it, are under "Where a
// component goes" in frontend/README.md. Tests may import anything.

type Files = Record<string, string>

const files: Files = import.meta.glob<string>(
  ['../App.tsx', './**/*.{ts,tsx}', '!./**/*.test.{ts,tsx}'],
  { query: '?raw', import: 'default', eager: true },
)

// The shared folders, in their order.
const SHARED = ['wording', 'forms', 'panel', 'job']
// The panels' folders, each with those of other panels that it imports, and why.
const PANELS: Record<string, string[]> = {
  filters: ['profile'], // the words that rule a title out are refused as a section's are
  interview: ['profile'], // the conversation names each section it fills
  leads: ['writings'], // a brief and a tailored resume open under each lead
  links: [],
  marks: ['writings'], // the same two open under each job applied to
  modelKey: [],
  profile: [],
  questions: [],
  resume: [],
  writings: [],
}

/** The folders that one may import, or null for one that is not listed. */
function mayImport(folder: string): string[] | null {
  if (folder === 'App.tsx') {
    return [...SHARED, 'account']
  }
  if (folder === 'account') {
    return [...SHARED, ...Object.keys(PANELS)]
  }
  if (folder in PANELS) {
    return [...SHARED, ...PANELS[folder]]
  }
  return SHARED.includes(folder) ? SHARED.slice(0, SHARED.indexOf(folder)) : null
}

// A path into another folder, whichever way it is imported.
const ANOTHER_FOLDER = /'(?:\.\.|\.\/components)\/(\w+)\//g

function faultsOf(files: Files): string[] {
  const faults: string[] = []
  const imported = new Set<string>()
  for (const [path, source] of Object.entries(files)) {
    const folder = path.split('/')[1]
    const allowed = mayImport(folder)
    if (allowed === null) {
      faults.push(
        `${path} is in no folder listed here. Move it to one, or list its folder in SHARED or PANELS.`,
      )
      continue
    }
    for (const [, other] of source.matchAll(ANOTHER_FOLDER)) {
      imported.add(`${folder} imports ${other}`)
      if (!allowed.includes(other)) {
        faults.push(
          `${path} imports ${other}, which ${folder} may not. Move what both need to a shared folder that comes before them, or, between two panels, name the tie in PANELS.`,
        )
      }
    }
  }
  for (const [folder, ties] of Object.entries(PANELS)) {
    for (const tie of ties) {
      if (!imported.has(`${folder} imports ${tie}`)) {
        faults.push(`${folder} no longer imports ${tie}. Delete the tie from PANELS.`)
      }
    }
  }
  return faults
}

it('finds no import that the rule refuses, and no tie that has gone', () => {
  expect(faultsOf(files)).toEqual([])
})

const importing = (folder: string) => `import { x } from '../${folder}/x.ts'\n`
// A made-up file for each panel, which imports what its ties say.
const KEEPS_THE_RULE: Files = Object.fromEntries(
  Object.entries(PANELS).map(([folder, ties]) => [
    `./${folder}/Panel.tsx`,
    ties.map(importing).join(''),
  ]),
)

it.each([
  ['a folder that is not listed', './salary/x.ts', '', './salary/x.ts is in no folder'],
  ['a file outside the folders', './Panel.tsx', '', './Panel.tsx is in no folder'],
  [
    'a shared folder that imports a later one',
    './forms/x.ts',
    importing('panel'),
    './forms/x.ts imports panel, which forms may not',
  ],
  [
    'a shared folder that imports a panel',
    './job/x.ts',
    importing('leads'),
    './job/x.ts imports leads, which job may not',
  ],
  [
    'a tie that is not listed',
    './links/x.ts',
    importing('marks'),
    './links/x.ts imports marks, which links may not',
  ],
  [
    'a panel that App.tsx imports itself',
    '../App.tsx',
    "import { x } from './components/leads/x.ts'",
    '../App.tsx imports leads, which App.tsx may not',
  ],
  ['a listed tie that has gone', './leads/Panel.tsx', '', 'leads no longer imports writings'],
])('names %s', (_what, path, source, said) => {
  expect(faultsOf({ ...KEEPS_THE_RULE, [path]: source })).toEqual([expect.stringContaining(said)])
})
