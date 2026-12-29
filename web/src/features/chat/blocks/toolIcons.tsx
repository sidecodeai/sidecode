import {
  Bot,
  Brain,
  FilePenLine,
  FilePlus,
  FileText,
  Globe,
  ListChecks,
  Plug,
  Search,
  SquareTerminal,
  Wrench,
  type LucideIcon,
} from 'lucide-react';
import type { SessionEvent, ToolKind } from '../../../protocol/types';
import { toolCategory } from './toolCategory';

const ICONS: Record<string, LucideIcon> = {
  shell: SquareTerminal,
  read: FileText,
  edit: FilePenLine,
  write: FilePlus,
  search: Search,
  web: Globe,
  mcp: Plug,
  subagent: Bot,
  todo: ListChecks,
  other: Wrench,
};

export function ToolIcon({ category, size = 13 }: { category: ToolKind; size?: number }) {
  const Icon = ICONS[category] ?? Wrench;
  return <Icon size={size} aria-hidden />;
}

/** The icon of a step, which is a tool call or the agent thinking. */
export function StepIcon({ event }: { event: SessionEvent }) {
  if (event.kind !== 'tool_call') return <Brain size={16} aria-hidden />;
  return <ToolIcon category={toolCategory(event.tool, event.tool_kind)} size={16} />;
}
