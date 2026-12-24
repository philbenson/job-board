import { render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { DataDeleted } from './DataDeleted.tsx'

it('says to turn a key off, and links no page, when it is not known whose key was saved', () => {
  render(<DataDeleted provider={null} onStartAgain={vi.fn()} />)

  expect(screen.getByRole('region', { name: 'Your data is deleted' })).toHaveTextContent(
    'If you had saved a model key, turn it off with the company that made it too: it goes on working until you do.',
  )
  expect(screen.queryByRole('link')).not.toBeInTheDocument()
})
