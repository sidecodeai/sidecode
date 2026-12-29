import type { InterfaceLanguage } from '../../src/protocol/types';
import { useSettings } from '../../src/stores/settings';

export type InBoth<T> = Readonly<Record<InterfaceLanguage, T>>;
export type Words = InBoth<string>;

/** The answer in each language of the interface, which is English again afterwards. */
export function inBoth<T>(answer: () => T): InBoth<T> {
  const inLanguage = (language: InterfaceLanguage): T => {
    useSettings.setState({ language });
    return answer();
  };
  try {
    return { en: inLanguage('en'), 'zh-Hans': inLanguage('zh-Hans') };
  } finally {
    useSettings.setState({ language: 'en' });
  }
}

/** What is said, with an ordinary space where the system's clock has a narrow one. */
export const words = (say: () => string): Words => inBoth(() => plainSpaces(say()));

export const plainSpaces = (text: string): string => text.replace(/[\u00a0\u202f]/g, ' ');
