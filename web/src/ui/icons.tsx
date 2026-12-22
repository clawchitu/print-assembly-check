const PATHS = {
  down: 'M5 8l5 5 5-5',
  up: 'M5 12l5-5 5 5',
  prev: 'M5 4v12M15 5l-7 5 7 5z',
  next: 'M15 4v12M5 5l7 5-7 5z',
  play: 'M6 4.5l10 5.5-10 5.5z',
  pause: 'M7 4.5v11M13 4.5v11',
  list: 'M4 6h12M4 10h12M4 14h12',
  compare: 'M4.5 4h3a1.5 1.5 0 0 1 1.5 1.5v9A1.5 1.5 0 0 1 7.5 16h-3A1.5 1.5 0 0 1 3 14.5v-9A1.5 1.5 0 0 1 4.5 4zM12.5 4h3A1.5 1.5 0 0 1 17 5.5v9a1.5 1.5 0 0 1-1.5 1.5h-3a1.5 1.5 0 0 1-1.5-1.5v-9A1.5 1.5 0 0 1 12.5 4z',
  back: 'M12 5l-5 5 5 5',
  close: 'M5 5l10 10M15 5L5 15',
  copy: 'M7 7V5a1.5 1.5 0 0 1 1.5-1.5h6A1.5 1.5 0 0 1 16 5v6a1.5 1.5 0 0 1-1.5 1.5H13M5.5 7h6A1.5 1.5 0 0 1 13 8.5v6a1.5 1.5 0 0 1-1.5 1.5h-6A1.5 1.5 0 0 1 4 14.5v-6A1.5 1.5 0 0 1 5.5 7z',
  undo: 'M7 8h6a4 4 0 0 1 0 8H9M7 8l3-3M7 8l3 3',
  redo: 'M13 8H7a4 4 0 0 0 0 8h4M13 8l-3-3M13 8l-3 3',
  check: 'M4.5 10.5l3.5 3.5 7.5-8',
  warn: 'M10 3.5l7 12.5H3zM10 8.5v3.5M10 14v.1',
  cube: 'M10 3l6 3.5v7L10 17l-6-3.5v-7zM4 6.5l6 3.5 6-3.5M10 10v7',
} as const;

export function Icon({ name, size = 16 }: { name: keyof typeof PATHS; size?: number }) {
  return (
    <svg viewBox="0 0 20 20" width={size} height={size} fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  );
}
