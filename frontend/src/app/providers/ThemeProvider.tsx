/**
 * @file ThemeProvider.tsx
 * @description Provedor de tema (claro/escuro/sistema) e modo privacidade (ocultação de valores monetários) persistidos em localStorage.
 */
import React, { createContext, useContext, useEffect, useState } from 'react';

/** Opções de preferência de tema suportadas pela interface. */
type Theme = 'light' | 'dark' | 'system';

/** Contrato de estado e ações disponibilizado pelo ThemeContext. */
interface ThemeContextType {
  theme: Theme;
  resolvedTheme: 'light' | 'dark';
  setTheme: (theme: Theme) => void;
  hideValues: boolean;
  toggleHideValues: () => void;
}

const ThemeContext = createContext<ThemeContextType>({
  theme: 'system',
  resolvedTheme: 'dark',
  setTheme: () => {},
  hideValues: false,
  toggleHideValues: () => {},
});

/**
 * Gerencia o tema ativo (sincronizando com prefers-color-scheme quando em 'system')
 * e a preferência de mascarar valores financeiros sensíveis na tela.
 */
export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const [theme, setThemeState] = useState<Theme>(() => {
    return (localStorage.getItem('hub:theme') as Theme) || 'system';
  });

  const [hideValues, setHideValues] = useState<boolean>(() => {
    return localStorage.getItem('hub:hideValues') === 'true';
  });

  const [systemDark, setSystemDark] = useState<boolean>(() => {
    return window.matchMedia('(prefers-color-scheme: dark)').matches;
  });

  // Observa alterações na preferência de tema do sistema operacional
  useEffect(() => {
    const mediaQuery = window.matchMedia('(prefers-color-scheme: dark)');
    const handler = (e: MediaQueryListEvent) => setSystemDark(e.matches);
    mediaQuery.addEventListener('change', handler);
    return () => mediaQuery.removeEventListener('change', handler);
  }, []);

  const resolvedTheme: 'light' | 'dark' = theme === 'system' ? (systemDark ? 'dark' : 'light') : theme;

  // Aplica atributo data-theme e classe .dark no <html> sempre que o tema resolvido muda
  useEffect(() => {
    const root = document.documentElement;
    root.setAttribute('data-theme', resolvedTheme);
    if (resolvedTheme === 'dark') {
      root.classList.add('dark');
    } else {
      root.classList.remove('dark');
    }
  }, [resolvedTheme]);

  /** Atualiza e persiste a preferência de tema no localStorage. */
  const setTheme = (t: Theme) => {
    setThemeState(t);
    localStorage.setItem('hub:theme', t);
  };

  /** Alterna e persiste o modo de privacidade que oculta valores monetários. */
  const toggleHideValues = () => {
    setHideValues((prev) => {
      const next = !prev;
      localStorage.setItem('hub:hideValues', String(next));
      return next;
    });
  };

  return (
    <ThemeContext.Provider value={{ theme, resolvedTheme, setTheme, hideValues, toggleHideValues }}>
      {children}
    </ThemeContext.Provider>
  );
}

/** Hook utilitário para consumir tema resolvido e modo de ocultação de valores. */
export function useTheme() {
  return useContext(ThemeContext);
}
