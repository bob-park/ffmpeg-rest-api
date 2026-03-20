# ffmpeg-api

## Project Level
**Dynamic** — Fullstack API service with Next.js + bkend.ai BaaS

## Project Overview
FFmpeg-based media processing API service.
- Upload media files, process with FFmpeg, deliver results
- Auth via bkend.ai (JWT)
- File storage via bkend.ai presigned URLs
- Job tracking via bkend.ai data tables

## Tech Stack
- **Frontend/API**: Next.js 14+ (App Router), TypeScript
- **Styling**: Tailwind CSS
- **Backend**: bkend.ai (Auth + Data + Storage)
- **Media Processing**: FFmpeg (via server-side execution)
- **State**: Zustand
- **Data Fetching**: TanStack Query
- **Deployment**: Vercel (frontend) + bkend.ai (backend)

## Key Commands
```bash
npm run dev      # Start development server
npm run build    # Build for production
npm run lint     # Run ESLint
```

## PDCA Documents
- Plans: `docs/01-plan/`
- Design: `docs/02-design/`
- Analysis: `docs/03-analysis/`
- Reports: `docs/04-report/`

## bkit Rules
- Always create Plan document before implementing new features (`/pdca plan <feature>`)
- Run gap analysis after implementation (`/pdca analyze <feature>`)
- Match rate >= 90% required before closing a feature
