/**
 * A part of the signed-in page. The `id` is its heading's, for a link on the page to
 * point at, so nothing else on the page may have it.
 */
export type Part = { id: string; heading: string }

/** Every part, in the order of the links to them: those read each day first. */
export const PAGE_PARTS = {
  leads: { id: 'your-leads', heading: 'Your leads' },
  question: { id: 'ask', heading: 'Ask about your leads' },
  applied: { id: 'applied', heading: 'Jobs you applied to' },
  passed: { id: 'passed', heading: 'Jobs you passed on' },
  links: { id: 'links', heading: 'Add a job by its link' },
  ownJobs: { id: 'jobs-you-added', heading: 'Jobs you added' },
  filteredOut: { id: 'filtered-out', heading: 'Filtered out' },
  key: { id: 'model-key', heading: 'Model key' },
  usage: { id: 'usage', heading: 'What your key was used for' },
  resume: { id: 'resume', heading: 'Resume' },
  interview: { id: 'interview', heading: 'Interview' },
  profile: { id: 'profile', heading: 'Your profile' },
  weights: { id: 'weights', heading: 'How your leads are ranked' },
  deletion: { id: 'delete-my-data', heading: 'Delete my data' },
} satisfies Record<string, Part>
