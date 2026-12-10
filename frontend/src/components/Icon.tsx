// Small stroke icons, drawn here so the app loads nothing from outside.
const PATHS = {
  sparkle: "M12 4l1.8 4.7L18.5 10.5l-4.7 1.8L12 17l-1.8-4.7L5.5 10.5l4.7-1.8zM18.5 15.5l.8 2 2 .8-2 .8-.8 2-.8-2-2-.8 2-.8z",
  workspace: "M4 5h7v7H4zM13 5h7v4h-7zM13 11h7v8h-7zM4 14h7v5H4z",
  tracker: "M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01",
  library: "M12 6c-2-1.5-5-1.5-8-.5v13c3-1 6-1 8 .5 2-1.5 5-1.5 8-.5v-13c-3-1-6-1-8 .5zM12 6v13",
  user: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 20c1-4 5-5 8-5s7 1 8 5",
  wifi: "M4 9c5-4 11-4 16 0M7 12.5c3-2.5 7-2.5 10 0M10 16c1.2-1 2.8-1 4 0M12 19h.01",
  exam: "M7 4h10v16H7zM10 9h4M10 13h4M10 17h2",
  fees: "M4 7h16v12H4zM4 11h16M15 15h2",
  hostel: "M4 20V9l8-5 8 5v11zM10 20v-5h4v5",
  leave: "M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.600A4 4 0 0 1 19 10c0 5.6-7 10-7 10zM9.500 11.500h5M12 9v5",
  arrow: "M5 12h14M13 6l6 6-6 6",
  plus: "M12 5v14M5 12h14",
  check: "M5 12.500l4.500 4.500L19 7.500",
  clock: "M12 20a8 8 0 1 0 0-16 8 8 0 0 0 0 16zM12 8v4l3 2",
  stop: "M7 7l10 10M17 7L7 17",
  mail: "M4 6h16v12H4zM4 7l8 6 8-6",
} as const;

export type IconName = keyof typeof PATHS;

export default function Icon({ name, className = "size-5" }: { name: IconName; className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      aria-hidden="true"
      className={`shrink-0 fill-none stroke-current stroke-[1.8] ${className}`}
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d={PATHS[name]} />
    </svg>
  );
}
