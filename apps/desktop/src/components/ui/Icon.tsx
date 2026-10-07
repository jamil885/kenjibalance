import type { NavigationIcon } from "../../app/navigation";

type IconName = NavigationIcon | "chevron" | "sun" | "moon" | "database" | "check";

type IconProps = {
  name: IconName;
  size?: number;
};

const paths: Record<IconName, readonly string[]> = {
  dashboard: ["M4 4h6v6H4z", "M14 4h6v9h-6z", "M4 14h6v6H4z", "M14 17h6v3h-6z"],
  accounting: ["M5 4h14v16H5z", "M8 8h8", "M8 12h8", "M8 16h5"],
  operations: ["M5 7h14", "M15 4l4 3-4 3", "M19 17H5", "M9 14l-4 3 4 3"],
  banking: ["M3 9h18", "M5 9v9", "M9 9v9", "M15 9v9", "M19 9v9", "M2 20h20", "M12 3 3 7h18z"],
  receivables: ["M4 6h16v12H4z", "M8 10h8", "M12 8v4", "M9 15h6"],
  payables: ["M4 6h16v12H4z", "M8 10h8", "M12 8v4", "M8 15h8", "M16 13l2 2-2 2"],
  assets: ["M4 8 12 4l8 4-8 4z", "M4 8v8l8 4 8-4V8", "M12 12v8"],
  reports: ["M5 20V10", "M10 20V4", "M15 20v-7", "M20 20V7", "M3 20h19"],
  fiscal: ["M6 3h12v18H6z", "M9 7h6", "M9 11h6", "M9 15h3"],
  documents: ["M6 3h8l4 4v14H6z", "M14 3v5h5", "M9 12h6", "M9 16h6"],
  audit: ["M12 3l8 4v5c0 5-3 8-8 10-5-2-8-5-8-10V7z", "M9 12l2 2 4-5"],
  settings: ["M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8", "M4 12h2", "M18 12h2", "M12 4v2", "M12 18v2", "M6.3 6.3l1.4 1.4", "M16.3 16.3l1.4 1.4", "M17.7 6.3l-1.4 1.4", "M7.7 16.3l-1.4 1.4"],
  chevron: ["M9 5l7 7-7 7"],
  sun: ["M12 7a5 5 0 1 0 0 10 5 5 0 0 0 0-10", "M12 2v2", "M12 20v2", "M4.9 4.9l1.4 1.4", "M17.7 17.7l1.4 1.4", "M2 12h2", "M20 12h2", "M4.9 19.1l1.4-1.4", "M17.7 6.3l1.4-1.4"],
  moon: ["M20 15.5A8 8 0 0 1 8.5 4 8.5 8.5 0 1 0 20 15.5z"],
  database: ["M4 6c0-2 3.6-3 8-3s8 1 8 3-3.6 3-8 3-8-1-8-3z", "M4 6v6c0 2 3.6 3 8 3s8-1 8-3V6", "M4 12v6c0 2 3.6 3 8 3s8-1 8-3v-6"],
  check: ["M5 12l4 4L19 6"],
};

export function Icon({ name, size = 19 }: IconProps) {
  return (
    <svg
      aria-hidden="true"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {paths[name].map((path) => <path key={path} d={path} />)}
    </svg>
  );
}
