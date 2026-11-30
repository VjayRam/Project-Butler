# Butler frontend

Vite + React 18 + TypeScript SPA: landing, login/signup (email/password + Google), onboarding,
match dashboard, and settings.

- Setup and environment variables: [../docs/SETUP.md](../docs/SETUP.md)
- Conventions: [../CLAUDE.md](../CLAUDE.md) · Design tokens: [../DESIGN.md](../DESIGN.md)

```bash
npm install
cp .env.example .env     # VITE_API_URL=http://localhost:8001, VITE_SUPABASE_URL, VITE_SUPABASE_ANON_KEY
npm run dev              # http://localhost:5173
npm test                 # vitest
npm run build            # typecheck + production build
```

Layout: `src/pages` (routes) · `src/components` · `src/lib` (`api.ts` backend client, Supabase
client, session hook, Google scopes) · `src/index.css` (CSS-variable design system).
