# Daily Tracker Frontend

Run `npm ci`, then `npm run dev` to open the React app at
`http://localhost:5173`. Keep the API running on port 8000. Vite proxies
`/api/*` to it and strips the API prefix. Use the exact frontend origin
when configuring application sign-in.

`npm run build` produces the frontend bundle. For the Google OAuth callback
and Vercel-to-Railway preview rewrite, see the
[Phase 0 setup](../context/phase-0-security.md).
