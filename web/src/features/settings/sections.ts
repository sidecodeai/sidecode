/**
 * The sections of Settings, in the order the nav and the narrow list draw them,
 * each at `/settings/<id>`. Connected apps (A71) is there only on a gateway that
 * serves its list.
 */
import { CircleUserRound, Mic, Plug, SlidersHorizontal, type LucideIcon } from 'lucide-react';
import { strings } from '../../strings';

export type SectionId = 'general' | 'voice' | 'connected-apps' | 'account';

export interface Section {
  id: SectionId;
  icon: LucideIcon;
}

const SECTIONS: Section[] = [
  { id: 'general', icon: SlidersHorizontal },
  { id: 'voice', icon: Mic },
  { id: 'connected-apps', icon: Plug },
  { id: 'account', icon: CircleUserRound },
];

/** The sections this gateway has: Connected apps where it serves them. */
export const sectionsFor = (connectedApps: boolean): Section[] =>
  SECTIONS.filter(({ id }) => id !== 'connected-apps' || connectedApps);

export const sectionPath = (id: SectionId): string => `/settings/${id}`;

/** The section's name: the nav's label and the narrow screen's title. */
export function sectionLabel(id: SectionId): string {
  const labels: Record<SectionId, string> = {
    general: strings.settings.general,
    voice: strings.settings.voice,
    'connected-apps': strings.connectedApps.title,
    account: strings.settings.account,
  };
  return labels[id];
}

/** The sentence under the section's row in the narrow list. */
export function sectionNote(id: SectionId): string {
  const notes: Record<SectionId, string> = {
    general: strings.settings.generalNote,
    voice: strings.settings.voiceNote,
    'connected-apps': strings.connectedApps.intro,
    account: strings.settings.accountNote,
  };
  return notes[id];
}
