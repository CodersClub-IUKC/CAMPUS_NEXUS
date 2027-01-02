import { createTheme } from '@mui/material/styles';
import type { Mode } from './mode';

export const CAMPUS = { accent: '#1b55e2', 'accent-strong': '#1443b8', 'accent-dark': '#7fa1f0', 'accent-strong-dark': '#a3bcf5' };

/** Form fields, menus and dialogs. The greys match the ones in styles.css. */
export function buildTheme(colors: Record<string, string>, mode: Mode) {
  const dark = mode === 'dark';
  return createTheme({
    palette: {
      mode,
      primary: dark
        ? { main: colors['accent-dark'] ?? CAMPUS['accent-dark'], dark: colors['accent-strong-dark'] ?? CAMPUS['accent-strong-dark'], contrastText: '#0c0e15' }
        : { main: colors.accent, dark: colors['accent-strong'], contrastText: '#ffffff' },
      text: dark ? { primary: '#eceef6', secondary: '#a6acc2' } : { primary: '#0a1033', secondary: '#545c7e' },
      error: { main: dark ? '#ff9a90' : '#b3261e' },
      ...(dark && { background: { paper: '#1f222d', default: '#13151d' } }),
    },
    typography: { fontFamily: "'Red Hat Text Variable', system-ui, sans-serif", button: { textTransform: 'none', fontWeight: 700 } },
    shape: { borderRadius: 14 },
    components: {
      MuiMenuItem: { styleOverrides: { root: { minHeight: 44, fontWeight: 500 } } },
      MuiPaper: { styleOverrides: { root: { backgroundImage: 'none' }, rounded: { borderRadius: 18 } } },
      MuiOutlinedInput: { styleOverrides: { root: { background: 'var(--paper)', fontWeight: 600 } } },
    },
  });
}

/** Puts the role's colours, for both modes, on the page for styles.css to use. */
export function applyColors(colors: Record<string, string>) {
  for (const [name, value] of Object.entries(colors)) document.documentElement.style.setProperty(`--role-${name}`, value);
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', colors.frame);
}
