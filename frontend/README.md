# ConfigMesh Dashboard

A web page for managing feature flags. It is built with React, TypeScript, Vite and Tailwind CSS, and uses the same API as every other client.

## Setup

You need Node.js 24 or newer with npm, and the [backend](../README.md#backend-setup) running on port 8000.

```bash
cd frontend
npm ci          # installs exactly the versions in package-lock.json
npm run dev
```

Open <http://127.0.0.1:5173> and log in with the administrator account you created for the backend.

## What you can do

| Page            | Purpose                                                                                | Who may change something                                            |
| --------------- | -------------------------------------------------------------------------------------- | ------------------------------------------------------------------- |
| Organizations   | Choose or create an organization                                                       | Platform Administrators                                             |
| Flags           | Search flags, create one, set its value, percentage and targeting rules, or archive it | Developers; Release Managers if a protected environment is affected |
| History         | See what each version changed, and roll back                                           | Release Managers                                                    |
| SDK connections | See which applications receive changes automatically                                   | –                                                                   |
| Environments    | Create, rename and protect environments                                                | Organization Administrators                                         |
| Audit log       | See who did what                                                                       | Only Organization Administrators can see it                         |

The dashboard hides what your role does not allow, but only for convenience. The backend checks every request itself.

Members, user accounts and API keys are not part of the dashboard. Manage them at <http://127.0.0.1:8000/docs>.

## Checks

```bash
npm run lint    # types, code rules and formatting
npm test
npm run build   # writes the finished page to dist/
```

The tests use a stand-in for the backend, so nothing else has to run. `npm run format` corrects the formatting.

## Structure

| Path                 | Contents                                                      |
| -------------------- | ------------------------------------------------------------- |
| `src/app.tsx`        | Which address shows which page                                |
| `src/api/client.ts`  | Sends requests and turns errors into messages                 |
| `src/api/queries.ts` | Every request the dashboard makes, as React hooks             |
| `src/api/schema.ts`  | Types generated from the backend. Do not edit                 |
| `src/logic/`         | Values, targeting rules and version comparison, without React |
| `src/components/`    | Building blocks used by several pages                         |
| `src/pages/`         | The pages                                                     |

After changing the backend's API, start it and run `npm run api-types`. The type check then shows what no longer fits.

## How it works

- **Login:** the session token is in a cookie that scripts cannot read. See [Security](../docs/architecture/security.md#the-dashboards-login).
- **One address:** Vite passes requests for `/api` on to the backend, so the browser sees a single website. In Docker, nginx does the same (`nginx.conf.template`).
- **Simultaneous edits:** a form remembers the revision it started from. If someone else saved first, the backend refuses, and you can load the latest version.
- **After a change**, all loaded data is requested again, because one change can affect several pages.
