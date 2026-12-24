# Front end

The job board's web app: React and TypeScript, built with Vite. For now it shows the app's name, whether the backend service answers, and sign-in through Clerk; once a person is signed in, it says whether the service recognised them, lets them save, replace or remove their own Anthropic API key, which the page sends to the service and never keeps in the browser, says what the key was used for in the last 30 days and about what that cost, lets them edit every section of their profile, each saved to the backend on its own (target titles, the job titles they are looking for; then nearby titles, places, pay, skills, gaps and trade-offs, deal-breakers, companies, pace and rules of their own; scoring reads every section but pace), and lets them upload one PDF resume, see its size and when it was uploaded, remove it, and check, correct and save the text the service read from it. Below the resume comes the onboarding interview, beside the profile on a screen 64rem wide or wider and above it on a narrower one: it says what is missing before the interview can start (a working key, a checked resume text), starts it, shows the conversation with each speaker named, takes each answer, tries a failed turn again and deletes the conversation after asking. It reads the interview again while a turn runs, and when the key or the resume changes; when the interviewer saves a section, the profile shows it, except in a section with edits not yet saved, which keeps them and says so. The profile is read again in the same way as the page comes back into view. Below those a panel sets how much fit, newness, pay and place each count in the total that orders their leads, and under it come the leads: the open postings scored for them, the starred ones first, then the highest total first. Each shows its score out of 5 with the reason for it, its fit, its total out of 100, what matches the person and what falls short, the workplace, the pay posted and the pay to ask for, as far as each is known, and a link to the posting; one that comes from Jobicy says so, with a link to it there. One whose application form asks for at most one short written answer is tagged "Quick apply", and one whose form the service has not read says "Form unknown". A search above them keeps those of one company, place, kind of workplace or age, puts the newest or the highest pay first, and puts each company's together; it covers every lead, of which the list shows 100 at a time. Each lead can be marked as applied to or passed on, which takes it from the list the next time that is read, and the two panels under the leads list the jobs applied to and those passed on, each with an undo. Each job applied to also shows its latest stage and opens to its dated updates, which can be added, corrected and removed; undoing one that has any asks first. A lead can also be starred, which puts it above the others in every order the next time the list is read. Between the leads and those two panels is a box to ask a question about the leads, or about one job, chosen from a lead or a job applied to: the panel says what is sent to Anthropic and how many questions are left, reads the question again every two seconds while it is being answered, and shows the last question with its answer, in which a lead is a link and nothing else is. A panel of its own takes the address of a job they found themselves, says how each job added this way stands, and removes it. The next panel holds the words the person rules out of a job title, shows what a change to them would drop or let back before it is saved, and lists the open postings that were filtered out before scoring, each with why. Below them all, a person can delete everything the service keeps of them: the page says what goes and what stays, and asks first. From that yes on every other panel is off the page, since any request would make the person's row anew, and once the service says it is done a message stands in their place until the person starts again.

The model key panel also says how to get a key, step by step, and about what it costs. The steps are in `src/components/KeySetup.tsx` and the prices in `src/components/keyCosts.ts`, each with the date it was read, to be changed when Anthropic changes its pages or prices. The panel under it, `src/components/UsagePanel.tsx`, says about what the key's use has cost, which the service works out from its own copy of the prices, in `backend/src/job_board/providers/anthropic.py`: `src/components/keyCosts.test.ts` fails when the two differ.

It needs Node 24.15 or newer on the 24 line, or Node 26 or newer; the continuous integration runs on both Node 24.15.0 and Node 26. Node 25 runs with warnings from the test packages, which do not support it. Install the packages from the lock file first:

```sh
npm ci
```

## Settings

| Variable | What it is |
| --- | --- |
| `VITE_CLERK_PUBLISHABLE_KEY` | Clerk's publishable key, from the API keys page of the Clerk dashboard. It is public by design: it ships in the page. Copy `.env.example` to `.env.local`, which git ignores, and set it there. Without it the app runs with sign-in off and says sign-in is not configured. |

Open the dev server at `http://localhost:5173`: the backend accepts session tokens only from the origins in its `CLERK_AUTHORIZED_PARTIES`, and its example lists that one.

## Commands

| Command | What it does |
| --- | --- |
| `npm run dev` | Serves the app with live reload. Requests to `/api/…` go to the backend at `http://127.0.0.1:8000` with the `/api` prefix removed, so start the backend on port 8000 first; without it the page says the service is unavailable. |
| `npm run lint` | Lints with oxlint; a warning fails the run. |
| `npm run typecheck` | Type checks with the TypeScript compiler, writing no output. |
| `npm test` | Runs the tests once with Vitest and Testing Library on jsdom. Tests replace the network and Clerk, so neither a backend nor a Clerk application is needed. |
| `npm run build` | Type checks, then writes the production build to `dist/`. |
| `npm run preview` | Serves the production build locally. |
| `npm run api:types` | Regenerates `src/api/schema.ts`, the request and response types, from the backend's OpenAPI description in `../backend/openapi.json`. Run it after the backend rewrites that file, and commit both together. Install the generator first with `npm ci --prefix codegen`, and again after each change to `codegen/package-lock.json`, since an older install writes different output. |

## The API types

`src/api/schema.ts` is generated, never edited by hand: the API client and the tests' response bodies are typed from it, so a field the backend renames fails `npm run typecheck`. The generator, openapi-typescript, lives in `codegen/` with its own packages and lock file because it needs TypeScript 5 and cannot install beside the TypeScript 7 compiler the app uses; that folder goes once a generator release works with TypeScript 7.

The continuous integration runs `npm ci`, then installs the generator, regenerates the types and fails if they differ from the committed file, then runs lint, type check, tests and build, in that order. It also runs when `backend/openapi.json` changes.
