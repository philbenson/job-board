# Front end

The job board's web app: React and TypeScript, built with Vite. It shows the app's name, whether the backend service answers, sign-in through Clerk, and a link to the licenses of the packages in it. This page is for whoever changes it; [what job-board does](../docs/what-it-does.md) describes the features themselves.

## Installing

The app needs Node 24.15 or newer on the 24 line, or Node 26 or newer; the continuous integration runs on both Node 24.15.0 and Node 26. Node 25 runs with warnings from the test packages, which do not support it. Install the packages from the lock file first:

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
| `npm run build` | Type checks, then writes the production build to `dist/`. In it is `licenses.txt`, the license of each package in the bundle, which the foot of the page links to. Vite makes it anew at each build, so a new package needs nothing written. Under `npm run dev` there is no such file, and the link opens the app again. |
| `npm run preview` | Serves the production build locally. |
| `npm run api:types` | Regenerates `src/api/schema.ts`, the request and response types, from the backend's OpenAPI description in `../backend/openapi.json`. Run it after the backend rewrites that file, and commit both together. Install the generator first with `npm ci --prefix codegen`, and again after each change to `codegen/package-lock.json`, since an older install writes different output. |

## What the page shows

Once a person is signed in, the page says whether the service recognised them. Below that is a link to each panel, those read each day first, and then the panels, in this order:

- **Model key.** They choose whose model to use, Anthropic's, OpenAI's or Google's, and save, replace or remove their own API key from that company. The page sends the key to the service and keeps it nowhere itself. A browser may offer to save it, and the steps say to refuse.
- **What the key was used for**, in the last 30 days, and about what it cost.
- **Resume.** They upload one PDF, see its size and when it was uploaded, and remove it. They also check, correct and save the text the service read from it.
- **Interview.** It says what is missing before it can start: a working key, or a checked resume text. Then it shows the conversation with each speaker named, takes each answer, tries a failed turn again, and deletes the conversation after asking. It stands beside the profile on a screen 64rem wide or wider.
- **Profile.** Each section is edited and saved on its own: the job titles they are looking for, then nearby titles, places, pay, skills, gaps and trade-offs, deal-breakers, companies, and rules of their own. Scoring reads every section.
- **How the leads are ranked.** They set how much fit, newness, pay and place each count in the total.
- **Leads.** These are the open postings scored for them, described below.
- **A question** about the leads, or about one job, chosen from a lead or a job applied to, with a button that goes back to that job. The panel says what is sent to the provider of their key and how many questions are left, and shows the last question with its answer, in which a lead is a link and nothing else is.
- **Jobs applied to, and jobs passed on.** Each has an undo. A job applied to also shows its latest stage and opens to its dated updates, which can be added, corrected and removed; undoing one that has any asks first.
- **Jobs they found themselves.** The panel takes the address of a job, says how each one added this way stands, and removes it. Once a job is scored, it shows the score, the fit and the reason.
- **Filtered out.** It holds the words they rule out of a job title and shows what a change to them would drop or let back before it is saved. Under those it lists the open postings that were left out before scoring, each with why, and says what would let each kind back.
- **Delete my data.** The page says what goes and what stays, and asks first. From that yes on every other panel is off the page, since any request would make the person's row anew. Once the service says it is done, a message stands in their place until the person starts again.

Each panel from the leads to what was filtered out ends with a link back to the links at the top. A panel's heading and the link to it are in `src/components/panel/pageParts.ts`.

The page reads again which key is saved as it comes back into view, in case the key was changed in another tab. It does so too after anything asked of a model fails on the key or is refused, and after the service refuses to remove the key. A reading that gets no answer says nothing, and is made again a minute later while the page is in view. Remove names the key on show by when it was checked, so that one saved since is never removed unseen.

The page reads the interview again while a turn runs, when the key or the resume changes, and when a start, an answer, a retry or a delete got no answer. Where it could not load at all, the panel offers Retry. When the interviewer saves a section, the profile shows it, except in a section with edits not yet saved, which keeps them and says so until they are saved. The profile is read again in the same way as the page comes back into view.

The browser asks before the page is left, closed or loaded again while it holds something typed that is not saved: in the profile, the words that rule a title out, the weights the leads are ranked by, the resume's text, an answer in the interview, or a tailored resume. Each says so through `useAskBeforeLeaving`.

It does not ask about two things typed in a list: a reason for passing on a lead, and the note of an update to an application. While either is typed and not sent, its job stays on the page as the list is read again, even when others have moved it further down. Where two readings in a row do not find the job, or a new search does not show it, it goes, and the words go with it with nothing said.

## The leads

The starred leads come first, then the highest total, with a job rated 1 last. Each shows its score out of 5 with the reason for it, its fit, its total out of 100, and what matches the person and what falls short. It also shows the workplace, the pay posted and the pay to ask for, as far as each is known, and a link to the posting; one that comes from Jobicy says so, with a link to it there. One whose application form asks for at most one short written answer is tagged "Quick apply", and one whose form the service has not read says that it is not known how long the form is.

A search above them keeps those of one company or place, of one or more kinds of workplace, and published as lately as the person asks. It can put the newest or the highest pay first, and keep each company's together. It covers every lead, of which the list shows 100 at a time.

Marking a lead as applied to or passed on takes it from the list the next time that is read. A star puts it above the others in every order, from the next reading too.

## The brief and the tailored resume

Under each lead and each job applied to are two buttons, **Write a brief** and **Tailor my resume**. Each opens a panel that says what is sent to the provider of their key and who pays, before the first is asked for. The panel shows what was written, as text, with buttons to have it written again, copy it, and throw it away after asking. A job can have one of each, and both can be under way at once. While one is being written the page reads it again every two seconds, as it does the answer to a question.

- **The brief** shows the words of the resume, or of the skills in the profile, that each fit rests on, and how many fits were left out.
- **The tailored resume** opens each line to the lines of the person's own resume that it came from. A line the service would not let stand is marked, with their own words in its place. They can change the text and go back to what was written, and the page says that their own changes are not checked. It keeps what they are typing while the lists are read again.

## Where a component goes

The code of a panel is in a folder of `src/components/`, named like its client in `src/api/`, since the two are read together. A panel about another one's subject stands in that one's folder: how the leads are ranked is in `leads`, and what the key was used for in `modelKey`. The brief and the tailored resume are in `writings`, since both the leads and the jobs applied to show them. `account` puts the panels on the page, and holds what stands around them, and what is about the account itself, such as deleting the person's data.

What several folders use is in four shared ones, and each of these imports only those before it:

1. `wording`: words that several panels say, and how a text, a number or a day is read and written
2. `controls`: fields, buttons and links, what keeps and sends what is typed, and where focus goes
3. `panel`: a panel's heading, its list, its place on the page, what shows when it breaks, and when it asks the service again
4. `job`: one job, as every list shows and changes it

A panel's folder imports any of the four, and another panel's only where `PANELS` in `src/components/folders.test.ts` ties the two. A tie goes to a folder above in that list, so no two rest on each other, and you can change a panel knowing only the few folders that it rests on. A new panel's folder is added there too, with an empty list. `account` alone imports them all, and `src/App.tsx` imports `account` and the shared ones. A test may import anything, and stands in the folder of what it tests.

`folders.test.ts` holds this rule. When it fails, its message says what is wrong and what to do. Move the code before you think of adding a tie to `PANELS`.

## The steps for getting a key

The model key panel also says how to get a key of each provider, step by step, and about what it costs. The steps are written here, one file a provider (`src/components/modelKey/AnthropicSteps.tsx`, `OpenAISteps.tsx` and `GoogleSteps.tsx`), each with the date its provider's pages were read. Change them when those pages change; the type check fails while a provider the service offers has none (`KeySetup.tsx`).

Nothing here holds a price. The names, the addresses of the providers' pages and about what each costs come from the service, in `GET /model-providers`, and `src/components/modelKey/costText.ts` rounds each cost so that none looks exact. What the key's use has cost (`src/components/modelKey/UsagePanel.tsx`) is worked out by the service too.

## Asking the service

Every request goes through `request` in `src/api/request.ts`, whose comment shows how to write a new client. It adds the sign-in, stops waiting at a limit, and tells apart six ways to have no answer: the service refused, with its sentence; the sign-in has ended; a read came back in a form that this page cannot read; nothing was changed; a change was sent and may have been made; and the page itself gave the request up.

A page that stays open while the service is deployed can be older than the service. An answer it cannot read then stays so until the page is loaded again, and the panel says that. A panel that by itself reads a turn, a question, a writing or the key again stops at such an answer, and at a sign-in that has ended, until the page comes back into view.

After a change that may have been made, a panel reads once how things stand, and takes that reading as the answer. A change that lands after it shows at the next reading. Where the service can still be at work for many seconds, checking a key or taking in a resume, the panel says "not yet" of a change that the reading does not hold. It says that it cannot tell when the reading fails or does not settle it, as when an added job is not in the list. An answer in the interview counts as sent only once the conversation holds it. The deletion of a person's data has nothing to read, since a request would make their row anew: from the first try without an answer, the panel says that the data may be gone.

## When part of the page breaks

An error while a panel is drawn takes away that panel alone. Its heading stays, with a sentence that says to reload the page. Each panel in `src/components/account/Account.tsx` has a `PanelBoundary` for this. An error outside the panels leaves one sentence in the place of the whole page, by the boundary in `src/App.tsx`.

## The API types

`src/api/schema.ts` is generated, never edited by hand: the API client and the tests' response bodies are typed from it, so a field the backend renames fails `npm run typecheck`. The generator, openapi-typescript, lives in `codegen/` with its own packages and lock file because it needs TypeScript 5 and cannot install beside the TypeScript 7 compiler the app uses; that folder goes once a generator release works with TypeScript 7.

The continuous integration runs `npm ci`, then installs the generator, regenerates the types and fails if they differ from the committed file, then runs lint, type check, tests and build, in that order. It also runs when `backend/openapi.json` changes.
