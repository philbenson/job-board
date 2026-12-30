import { describe, expect, it } from 'vitest'

// Every module in this folder as source text, except tests and the generated
// file itself: only the clients that talk to the backend are held to this.
const modules = import.meta.glob<string>(
  ['./*.ts', '!./*.test.ts', '!./schema.ts'],
  { query: '?raw', import: 'default', eager: true },
)

const CALLS_FETCH = /\bfetch\(/
// `return request(` or `return request<Answer>(`, as every client asks, and not
// where a comment shows how.
const ASKS_THE_SERVICE = /^ +return request[<(]/m
const IMPORTS_SCHEMA = /from\s+['"]\.\/schema(\.ts)?['"]/

// Found as the test runs, never imported: the container image type-checks this folder
// without the backend's beside it.
const [description] = Object.values(
  import.meta.glob<{ paths: Record<string, unknown> }>('../../../backend/openapi.json', {
    import: 'default',
    eager: true,
  }),
)

const paths = (holds: (source: string) => boolean) =>
  Object.entries(modules)
    .filter(([, source]) => holds(source))
    .map(([path]) => path)

describe('API clients', () => {
  it('are found by how they ask', () => {
    // Without this, a glob or a pattern that matched nothing would pass the checks below.
    expect(paths((source) => ASKS_THE_SERVICE.test(source))).toContain('./health.ts')
  })

  it('ask the service through the one request function', () => {
    expect(paths((source) => CALLS_FETCH.test(source))).toEqual(['./request.ts'])
  })

  it('type what they ask for from the generated schema', () => {
    const untyped = paths(
      (source) => ASKS_THE_SERVICE.test(source) && !IMPORTS_SCHEMA.test(source),
    )

    expect(
      untyped,
      'these ask the service without importing the generated types from ./schema.ts',
    ).toEqual([])
  })

  it('name every route of the service', () => {
    const sources = Object.values(modules).join('\n')

    expect(
      Object.keys(description.paths).filter((route) => !sources.includes(`'${route}'`)),
      'no module of src/api/ takes its types from these routes, so the web app asks them nothing: write their requests, as briefs.ts does. One that the web app has no use for is left out here by its name',
    ).toEqual([])
  })
})
