# ServerVista on Vercel

The hosted version samples the current Python function process after the visitor enables monitoring. The browser keeps up to 180 samples in memory and can export them as CSV. Function instances can change between requests. No persistent database or continuous collector is used.

The full local ServerVista application remains in the repository root. Run the hosted version locally with `python -m flask --app app run` after installing requirements.

Run the frontend behavior tests with `node --test tests/frontend.test.cjs`. Matrix rain honors reduced-motion preferences and remembers the toggle in browser storage. The session chart uses separate axes for CPU percentage and memory in MiB.
