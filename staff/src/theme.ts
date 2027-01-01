import { createTheme } from '@mui/material/styles';

export const INK = '#0a1033';

export function buildTheme(colors: Record<string, string>) {
  return createTheme({
    palette: {
      primary: { main: colors.accent, dark: colors['accent-strong'], contrastText: '#ffffff' },
      text: { primary: INK, secondary: '#545c7e' },
      error: { main: '#b3261e' },
    },
    typography: { fontFamily: "'Red Hat Text Variable', system-ui, sans-serif", button: { textTransform: 'none', fontWeight: 700 } },
    shape: { borderRadius: 14 },
    components: {
      MuiMenuItem: { styleOverrides: { root: { minHeight: 44, fontWeight: 500 } } },
      MuiPaper: { styleOverrides: { rounded: { borderRadius: 18 } } },
      MuiOutlinedInput: { styleOverrides: { root: { background: '#fff', fontWeight: 600 } } },
    },
  });
}

/** Puts the role's colours on the page for styles.css to use. */
export function applyColors(colors: Record<string, string>) {
  for (const [name, value] of Object.entries(colors)) document.documentElement.style.setProperty(`--${name}`, value);
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', colors.frame);
}
