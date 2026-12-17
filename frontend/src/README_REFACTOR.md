# Frontend structure

- `App.js`: top-level state, API requests, workflow polling, and composition.
- `services/` is reserved for API helpers if/when the API layer is extracted in a later pass.
- `components/`: isolated dashboard sections, each with its own stylesheet.
- No package dependencies were added or changed.

Run from the frontend directory:

```bash
npm start
npm test -- --watchAll=false
npm run build
```
