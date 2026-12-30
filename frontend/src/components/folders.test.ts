import { expect, it } from 'vitest'

// Which folder here may import which: the rule, and the reason for it, are under "Where a
// component goes" in frontend/README.md. Tests may import anything.

type Files = Record<string, string>
type Panels = Record<string, string[]>

const files: Files = import.meta.glob<string>(
  ['../App.tsx', './**/*.{ts,tsx}', '!./**/*.test.{ts,tsx}'],
  { query: '?raw', import: 'default', eager: true },
)

// The shared folders, in their order: each may import those before it.
const SHARED = ['wording', 'controls', 'panel', 'job']
// The panels' folders, each with those of other panels that it imports, and why. They
// stand above it, so that no two can rest on each other.
const PANELS: Panels = {
  writings: [],
  filters: [],
  interview: [],
  leads: ['writings'], // a brief and a tailored resume open under each lead
  links: [],
  marks: ['writings'], // the same two open under each job applied to
  modelKey: [],
  profile: [],
  questions: [],
  resume: [],
}

/** What a file of each listed folder, and `App.tsx`, may import. */
const allowedBy = (panels: Panels): Record<string, string[] | undefined> => ({
  ...Object.fromEntries(SHARED.map((folder, place) => [folder, SHARED.slice(0, place)])),
  ...Object.fromEntries(
    Object.entries(panels).map(([folder, ties]) => [folder, [...SHARED, ...ties]]),
  ),
  account: [...SHARED, ...Object.keys(panels)],
  'App.tsx': [...SHARED, 'account'],
})

const folderOf = (path: string) => path.split('/')[1]

const HERE = 'file:///src/components/'
// A relative path in any quotes: one that a comment quotes counts as an import too.
const A_PATH = /['"`](\.{1,2}\/[^'"`\n]+)['"`]/g
// The part of a whole path that names a folder here, or `App.tsx`.
const A_PLACE = /(?<=^\/src\/components\/)[^/]+|(?<=^\/src\/)App(?:\.tsx)?$/

/** Each other folder that a file imports from, and `App.tsx`, by where its paths lead. */
function importedBy(path: string, source: string): string[] {
  return [...source.matchAll(A_PATH)]
    .map(([, to]) => A_PLACE.exec(new URL(to, new URL(path, HERE)).pathname)?.[0])
    .filter((place) => place !== undefined)
    .filter((place) => place !== folderOf(path))
}

function faultsOf(files: Files, panels: Panels): string[] {
  const allowed = allowedBy(panels)
  const imported = new Map<string, string[]>()
  const faults: string[] = []
  for (const [path, source] of Object.entries(files)) {
    const folder = folderOf(path)
    const mayImport = allowed[folder]
    if (mayImport === undefined) {
      faults.push(
        `${path} is in no folder listed here. List the folder of a new panel in PANELS, and move any other file to a folder that is listed.`,
      )
      continue
    }
    const others = importedBy(path, source)
    imported.set(folder, [...(imported.get(folder) ?? []), ...others])
    const advice =
      folder === 'App.tsx'
        ? 'Import it in account, which puts the panels on the page.'
        : 'Move what both need to a shared folder that comes before them, or, between two panels, name the tie in PANELS.'
    for (const other of others.filter((one) => !mayImport.includes(one))) {
      faults.push(`${path} imports ${other}, which ${folder} may not. ${advice}`)
    }
  }
  for (const folder of Object.keys(allowed).filter((one) => !imported.has(one))) {
    faults.push(`${folder} is listed, and holds no code. Delete it from its list.`)
  }
  const above: string[] = []
  for (const [folder, ties] of Object.entries(panels)) {
    for (const tie of ties) {
      if (!above.includes(tie)) {
        faults.push(
          `${folder} names ${tie}, which is not above it in PANELS. Put ${tie} first, unless it rests on ${folder} in its turn: then move what both need to a shared folder.`,
        )
      }
      if (!imported.get(folder)?.includes(tie)) {
        faults.push(`${folder} no longer imports ${tie}. Delete the tie from PANELS.`)
      }
    }
    above.push(folder)
  }
  return faults
}

it('finds no import that the rule refuses, and nothing listed that has gone', () => {
  expect(faultsOf(files, PANELS)).toEqual([])
})

// The cases have lists of their own, so that a tie added above changes none of them.
const MADE_UP: Panels = { writings: [], leads: ['writings'], links: [] }
const importing = (path: string) => `import { x } from '${path}'\n`
const KEEPS_THE_RULE: Files = {
  ...Object.fromEntries(
    [...SHARED, 'writings', 'links', 'account'].map((folder) => [`./${folder}/x.ts`, '']),
  ),
  './leads/x.ts': importing('../writings/x.ts'),
  '../App.tsx': importing('./components/account/x.ts'),
}

it.each<[string, { files?: Files; panels?: Panels; said: string }]>([
  [
    'a folder that is not listed',
    {
      files: { './salary/x.ts': '' },
      said: './salary/x.ts is in no folder listed here. List the folder of a new panel in PANELS',
    },
  ],
  [
    'a file outside the folders',
    { files: { './Panel.tsx': '' }, said: './Panel.tsx is in no folder listed here' },
  ],
  [
    'a shared folder that imports a later one',
    {
      files: { './controls/x.ts': importing('../panel/x.ts') },
      said: './controls/x.ts imports panel, which controls may not',
    },
  ],
  [
    'a shared folder that imports a panel',
    {
      files: { './job/x.ts': importing('../leads/x.ts') },
      said: './job/x.ts imports leads, which job may not',
    },
  ],
  [
    'a tie that is not listed',
    {
      files: { './links/x.ts': importing('../leads/x.ts') },
      said: './links/x.ts imports leads, which links may not. Move what both need',
    },
  ],
  [
    'an import in double quotes',
    {
      files: { './links/x.ts': 'import { x } from "../leads/x.ts"' },
      said: './links/x.ts imports leads, which links may not',
    },
  ],
  [
    'an import from a folder within a folder',
    {
      files: { './links/list/x.ts': importing('../../leads/x.ts') },
      said: './links/list/x.ts imports leads, which links may not',
    },
  ],
  [
    'an import of App.tsx',
    {
      files: { './account/x.ts': importing('../../App.tsx') },
      said: './account/x.ts imports App.tsx, which account may not',
    },
  ],
  [
    'a panel that App.tsx imports itself',
    {
      files: { '../App.tsx': importing('./components/leads/x.ts') },
      said: '../App.tsx imports leads, which App.tsx may not. Import it in account',
    },
  ],
  [
    'a listed tie that has gone',
    { files: { './leads/x.ts': '' }, said: 'leads no longer imports writings' },
  ],
  [
    'a listed folder that has gone',
    { panels: { salary: [] }, said: 'salary is listed, and holds no code' },
  ],
  [
    'two panels that rest on each other',
    {
      files: { './writings/x.ts': importing('../leads/x.ts') },
      panels: { writings: ['leads'] },
      said: 'writings names leads, which is not above it in PANELS',
    },
  ],
])('names %s', (_what, { files, panels, said }) => {
  expect(faultsOf({ ...KEEPS_THE_RULE, ...files }, { ...MADE_UP, ...panels })).toEqual([
    expect.stringContaining(said),
  ])
})

it('lets a file import its own folder, however deep it stands and however it says so', () => {
  const deep = importing('../words/x.ts') + importing('../../links/x.ts')

  expect(faultsOf({ ...KEEPS_THE_RULE, './links/list/x.ts': deep }, MADE_UP)).toEqual([])
})
