# Front end

The job board's web app: React and TypeScript, built with Vite. This page is for whoever changes it; [what job-board does](../docs/what-it-does.md) describes the features themselves. Run every command on this page from this folder.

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

## Where a component goes

The web app is one page of panels, such as the leads and the resume. The code of a panel is in a folder of `src/components/`, named like its client in `src/api/`, the module that asks the service for what the panel shows, since the two are read together. A panel about another one's subject stands in that one's folder: how the leads are ranked is in `leads`, and what the key was used for in `modelKey`. The brief and the tailored resume are in `writings`, since both the leads and the jobs applied to show them. `account` puts the panels on the page, and holds what stands around them, and what is about the account itself, such as deleting the person's data.

What several folders use is in four shared ones, and each of these imports only those before it:

1. `wording`: words that several panels say, and how a text, a number or a day is read and written
2. `controls`: fields, buttons and links, what keeps and sends what is typed, what copies a text, and where focus goes
3. `panel`: a panel's heading, its list, its place on the page, what shows when it breaks, and when it asks the service again
4. `job`: one job, as every list shows and changes it

A panel's folder imports any of the four, and another panel's only where `PANELS` in `src/components/folders.test.ts` ties the two. The folder imported from stands above the other in `PANELS`, so no two rest on each other, and you can change a panel knowing only the few folders that it rests on. A new panel's folder is added there too, with an empty list. `account` alone imports them all, and `src/App.tsx` imports `account` and the shared ones. A test may import anything, and stands in the folder of what it tests.

`folders.test.ts` holds this rule. When it fails, its message says what is wrong and what to do. Move the code before you think of adding a tie to `PANELS`.

A new form that is saved with a button is an `EditForm` over `useFormFields`, both in `controls`. `job/DocumentForm.tsx` is a short example.

The panels stand on the page in the order that `Panels` in `src/components/account/Account.tsx` gives them. Their headings, and the links to them at the top of the page, are in `src/components/panel/pageParts.ts`, in the order of the links. [What the job board does](../docs/what-it-does.md) says what each is for.

## What the page reads again, and what it asks before it is left

The page reads again which key is saved as it comes back into view, in case the key was changed in another tab. It does so too after anything asked of a model fails on the key or is refused, and after the service refuses to remove the key. A reading that gets no answer says nothing, and is made again a minute later while the page is in view. The **Remove** button tells the service when the key on show was checked, so that a key saved since is never removed unseen.

The page reads the interview again while the interviewer, the model that asks the questions, works on its next one, when the key or the resume changes, and when a request to start, answer, retry or delete the interview got no reply. Where it could not load at all, the panel offers Retry. When the interviewer saves a section, the profile shows it, except in a section with edits not yet saved, which keeps them and says so until they are saved. The profile is also read again when the page comes back into view, and such a section keeps its edits then too. While a brief or a tailored resume is being written, or a question answered, the page reads it every two seconds.

The browser asks before the page is left, closed or loaded again while it holds something typed that is not saved: in the profile, the words that rule a title out, the weights the leads are ranked by, the resume's text, an answer in the interview, a tailored resume, a job of the person's own, or the note or a document beside a job. Each says so through `useAskBeforeLeaving`.

It does not ask about two things typed in a list: a reason for passing on a lead, and the note of an update to an application.

While words typed in a list are not saved, their job stays on the page as the list is read again: [Notes on jobs](../docs/what-it-does.md#notes-on-jobs) says what a person sees. That holds for those two, for a correction of a job that the person added, and for a note or a document beside a job. `rows` and `isGone` of `src/components/panel/useListPages.ts` do it. When other jobs have moved the job further down, the page reads on to it. When the list no longer has it, it keeps its place and is not counted. If the job itself was removed, as one that a person added can be, the save is refused, and the words are there to copy. A job whose note or documents only stand open is looked for too, and goes when the list no longer has it.

What the page refuses while words in a note, a document or an update are not saved is said in [Notes on jobs](../docs/what-it-does.md#notes-on-jobs) and [Updates on an application](../docs/what-it-does.md#updates-on-an-application), and the code is in `src/components/job/useWritingBeside.ts`. A search is not refused for a typed reason for passing, which goes when the search does not show its job.

## The steps for getting a key

The model key panel sends the person's key to the service, and the page keeps it nowhere itself. The panel also says how to get a key of each provider, step by step, and about what it costs. The steps are written here, one file a provider (`src/components/modelKey/AnthropicSteps.tsx`, `OpenAISteps.tsx` and `GoogleSteps.tsx`), each with the date its provider's pages were read. Change them when those pages change; the type check fails while a provider the service offers has none (`KeySetup.tsx`).

Nothing in the web app's code holds the price of a model. The names, the addresses of the providers' pages and about what each costs come from the service, in `GET /model-providers`, and `src/components/modelKey/costText.ts` rounds each cost so that none looks exact. What the key's use has cost (`src/components/modelKey/UsagePanel.tsx`) is worked out by the service too.

## Asking the service

Every request goes through `request` in `src/api/request.ts`, whose comment shows how to write a new client. It adds the sign-in, stops waiting at a limit, and tells apart six ways to have no answer: the service refused, with a sentence that says why; the sign-in has ended; a read succeeded, but in a form that the open web page cannot read; a change was never sent, or a read got no other answer that the page understands; a change was sent, got no answer that the page understands, and may have been made; and the page itself gave the request up.

A page that stays open while the service is deployed can be older than the service. An answer it cannot read then stays so until the page is loaded again, and the panel says that. A panel that by itself reads the interview, a question, what a model writes about a job or the key again stops at such an answer, and at a sign-in that has ended, until the page comes back into view.

After a change that may have been made, a panel reads once how things stand, and takes that reading as the answer. A change that lands after it shows at the next reading. Where the service can still be at work for many seconds, checking a key or taking in a resume, the panel says "not yet" of a change that the reading does not hold. It says that it cannot tell when the reading fails or does not settle it, as when an added job is not in the list. An answer in the interview counts as sent only once the conversation holds it. The save of a note, and the change or the removal of a document, read nothing after them, and say that they are safe to send twice. A new document is not, so the page looks for it, and once more before it sends it again (`src/components/job/addOnce.ts`). The deletion of a person's data has nothing to read, since a request would make their row anew: from the first try without an answer, the panel says that the data may be gone.

## When part of the page breaks

An error while a panel is drawn takes away that panel alone. Its heading stays, with a sentence that says to reload the page. Each panel in `src/components/account/Account.tsx` has a `PanelBoundary` for this. An error outside the panels leaves one sentence in the place of the whole page, by the boundary in `src/App.tsx`.

## The API types

`src/api/schema.ts` is generated, never edited by hand: the API client and the tests' response bodies are typed from it, so a field the backend renames fails `npm run typecheck`. The generator, openapi-typescript, lives in `codegen/` with its own packages and lock file because it needs TypeScript 5 and cannot install beside the TypeScript 7 compiler the app uses; that folder goes once a generator release works with TypeScript 7.

The continuous integration runs `npm ci`, then installs the generator, regenerates the types and fails if they differ from the committed file, then runs lint, type check, tests and build, in that order. It also runs when `backend/openapi.json` changes.
