# Fortunex ERP — web client

React + TypeScript + Material UI (Vite), styled after Microsoft Dynamics 365. Sign-in with
Microsoft Entra ID (MSAL, redirect flow, tokens in sessionStorage).

```powershell
cd frontend/web
npm ci
copy .env.example .env.local   # Entra SPA client id, tenant id, API scope
npm run dev                    # http://localhost:5173, /api proxied to Django on :8000
```

`npm run dev:localdemo` signs in with the [local demo's](../../docs/modules/local-demo.md) people instead of Microsoft (development server only).

Checks: `npm run typecheck`, `npm run lint`, `npm test`, `npm run build`.

Structure: `src/app` (bootstrap, MSAL, config), `src/layout` (app bar, navigation, company
switcher), `src/design-system` (theme tokens), `src/shared` (API client, problem errors, company
state), `src/modules/*` (screens per ERP module; a module appears in navigation only when it ships).
