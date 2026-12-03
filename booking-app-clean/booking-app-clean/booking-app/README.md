# Appointment booking prototype

## Run on Windows

1. Extract the ZIP and open the `booking-app` folder in VS Code. This is the folder containing `package.json`.
2. Open a terminal in that folder.
3. Run `npm install`, then `npm run dev`.
4. Visit http://localhost:3000 (or the address printed by Next.js).

Use `npm run typecheck` after starting the development server, and `npm run build` to check a production build. If VS Code still shows old errors, select TypeScript: Restart TS Server from its command palette.

## Prototype features

The original pages, booking steps, appointment management, admin screens, form validation and browser storage are retained. This is a frontend prototype: no real email, Firebase authentication or shared backend is implemented. Do not enter real confidential information.

## Changes

- Removed the identical duplicate application tree and extra nesting.
- Disabled Cache Components, partial prefetching and agent feedback; retained the original Tailwind compiler and dependency versions.
- Simplified FreshOnVisit to use a React key instead of a router-specific property. Standard navigation remounts page content; booking query changes reset the flow.
- Made the Zod resolver input and output types explicit; retained form validation.
- Replaced the generated LayoutProps type with an explicit children type.
- Used system fonts instead of bundling font binaries. Original font license remains for reference.
- Added a typecheck script. No node_modules or build cache is included.

Full dependency installation and browser/build tests were not possible in the preparation environment. Run the checks above locally.
