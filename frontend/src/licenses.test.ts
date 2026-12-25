import { readdirSync, readFileSync } from 'node:fs'
import { build, type Rolldown } from 'vite'
import { beforeAll, describe, expect, it, vi } from 'vitest'

const FRONTEND = `${import.meta.dirname}/..`

/** The folder of the package a module comes from, or null for a module of the app's own. */
function packageFolder(moduleId: string): string | null {
  return /^.*\/node_modules\/(?:@[^/]+\/)?[^/]+/.exec(moduleId)?.[0] ?? null
}

/** The lines of a package's own license that say whose work it is. */
function copyrightLines(folder: string): string[] {
  const file = readdirSync(folder).find((name) => /^licen[sc]e/i.test(name))
  const text = file ? readFileSync(`${folder}/${file}`, 'utf8') : ''
  return text.split('\n').map((line) => line.trim()).filter((line) => /^copyright/i.test(line))
}

describe('the licenses the build writes for the pages to link to', () => {
  let licenses = ''
  let packages: string[] = []

  beforeAll(async () => {
    vi.stubEnv('NODE_ENV', 'production') // or React's development files would be built in
    const { output } = (await build({
      root: FRONTEND,
      logLevel: 'error',
      build: { write: false },
    })) as Rolldown.RolldownOutput
    vi.unstubAllEnvs()
    const modules = output.flatMap((file) => (file.type === 'chunk' ? file.moduleIds : []))
    packages = [...new Set(modules.map(packageFolder).filter((folder) => folder !== null))]
    const file = output.find(({ fileName }) => fileName === 'licenses.txt')
    licenses = file?.type === 'asset' ? String(file.source) : ''
  })

  it('name every package in the bundle, with its copyright and what it permits', () => {
    expect(packages.map((folder) => folder.split('/node_modules/').at(-1))).toContain('react-dom')
    for (const folder of packages) {
      const { name, version } = JSON.parse(
        readFileSync(`${folder}/package.json`, 'utf8'),
      ) as { name: string; version: string }
      const [, section = ''] = licenses.split(`## ${name} - ${version} `)
      const [own = ''] = section.split('\n## ')
      const copyright = copyrightLines(folder)
      expect(copyright, name).not.toEqual([])
      for (const line of copyright) {
        expect(own, name).toContain(line)
      }
      expect(own, name).toContain('Permission is hereby granted')
    }
  })
})
