import { useSyncExternalStore } from 'react';
import { DESKTOP_LANGUAGE_KEY, parseDesktopLanguage, translateDesktop, type DesktopLanguage } from './desktopMessages';
const listeners = new Set<() => void>();
function readLanguage(): DesktopLanguage { try { return parseDesktopLanguage(window.localStorage.getItem(DESKTOP_LANGUAGE_KEY)); } catch { return 'vi'; } }
let current = readLanguage();
function subscribe(listener: () => void) { listeners.add(listener); return () => { listeners.delete(listener); }; }
function getSnapshot() { return current; }
export function setDesktopLanguage(language: DesktopLanguage) {
  current = language;
  try { window.localStorage.setItem(DESKTOP_LANGUAGE_KEY, language); } catch { /* session preference still works */ }
  listeners.forEach(listener => listener());
}
export function useDesktopLanguage() {
  const language = useSyncExternalStore(subscribe, getSnapshot, getSnapshot);
  return { language, t: (text: string) => translateDesktop(language, text), setLanguage: setDesktopLanguage };
}
