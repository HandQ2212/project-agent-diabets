/** Bộ biểu tượng nét, lưới 24. `aria-hidden`: chữ bên cạnh luôn mang nghĩa. */
import React from 'react';

const PATHS = {
  home: 'M4 11 12 4l8 7v8.5a.5.5 0 0 1-.5.5H15v-6H9v6H4.5a.5.5 0 0 1-.5-.5z',
  chat: 'M4 6.5A2.5 2.5 0 0 1 6.5 4h11A2.5 2.5 0 0 1 20 6.5v7a2.5 2.5 0 0 1-2.5 2.5H11l-4.5 4v-4A2.5 2.5 0 0 1 4 13.5zM8 8.5h8M8 11.7h5',
  gauge: 'M4 17a8 8 0 1 1 16 0M12 17l4-5.5M4 17h2.5M17.500 17H20',
  route: 'M6 20a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM18 8a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM16 6H9a3 3 0 0 0 0 6h6a3 3 0 0 1 0 6H8',
  layers: 'm12 4 8 4-8 4-8-4zM4 12l8 4 8-4M4 16l8 4 8-4',
  data: 'M5 6c0-1.100 3.100-2 7-2s7 .9 7 2-3.100 2-7 2-7-.9-7-2zM5 6v12c0 1.100 3.100 2 7 2s7-.9 7-2V6M5 12c0 1.100 3.100 2 7 2s7-.9 7-2',
  rules: 'M12 3.500 19 6v5.500c0 4.200-2.800 7.300-7 9-4.200-1.700-7-4.800-7-9V6zM9 12l2.200 2.200L15.200 10',
  planner: 'M9 6h11M9 12h11M9 18h7M4 5.500l1 1 1.500-2M4 11.500l1 1 1.500-2M4 17.500l1 1 1.500-2',
  calculator: 'M7 3.500h10A1.500 1.500 0 0 1 18.500 5v14a1.500 1.500 0 0 1-1.500 1.500H7A1.500 1.500 0 0 1 5.500 19V5A1.500 1.500 0 0 1 7 3.500zM8.500 7h7v2.500h-7zM8.700 13.500h.01M12 13.500h.01M15.300 13.500h.01M8.700 17h.01M12 17h.01M15.300 17h.01',
  prediction: 'M3 13h4l2.500-7 4.500 12 2.500-5H21',
  knowledge: 'M12 6.500C10 5 7.500 4.500 4 4.500v13.500c3.500 0 6 .5 8 2 2-1.500 4.500-2 8-2V4.500c-3.500 0-6 .5-8 2zM12 6.500V20',
  graph: 'M6 8a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM18 10a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM10 20a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM8 6.300l8 1.400M6.700 7.900l2.600 8.200M16.700 9.500l-5.400 7',
  learning: 'm12 5 10 4.500L12 14 2 9.500zM6 11.500V16c1.500 1.700 3.500 2.500 6 2.500s4.500-.8 6-2.500v-4.500M22 9.500V15',
  response: 'M4 20l1-4.500L16 4.500a1.800 1.800 0 0 1 2.500 0l1 1a1.800 1.800 0 0 1 0 2.500L8.500 19zM14 6.500l3.500 3.500',
  up: 'M12 19V5M6 11l6-6 6 6',
  right: 'M5 12h14M13 6l6 6-6 6',
  stop: 'M7 7h10v10H7z',
  plus: 'M12 5v14M5 12h14',
  check: 'm5 12.500 4.500 4.500L19 7.500',
  minus: 'M6 12h12',
  warn: 'M12 4 21 19.500H3zM12 10v4M12 16.800h.01',
  x: 'M6 6l12 12M18 6 6 18',
  phone: 'M7 4h3l1.500 4-2 1.500a11 11 0 0 0 5 5l1.500-2 4 1.500v3a2 2 0 0 1-2.200 2C10.500 18.500 5.500 13.500 5 6.200A2 2 0 0 1 7 4z',
  search: 'M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM16.200 16.200 20.500 20.500',
  stats: 'M4 20h16M7 20v-7M12 20V5M17 20v-10',
  download: 'M12 4v11M7 10.500l5 5 5-5M5 20h14',
  file: 'M7 3.500h7L19 8.500V20a.5.5 0 0 1-.5.5h-11.500A.5.5 0 0 1 6.500 20V4a.5.5 0 0 1 .5-.5zM13.500 3.500V9H19',
  memory: 'M7 4h10a1 1 0 0 1 1 1v15l-6-4-6 4V5a1 1 0 0 1 1-1z'
} as const;

export type IconName = keyof typeof PATHS;
export const iconPath = (name: IconName) => PATHS[name];

export function Icon({ name, size = 20 }: { name: IconName; size?: number }) {
  return (
    <svg className="icon" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={PATHS[name]} /></svg>
  );
}
