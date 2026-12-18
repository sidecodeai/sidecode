/**
 * The New session drawer. The device picker is a Popover, which renders its
 * panel in a portal on `document.body` — a sibling of the drawer overlay rather
 * than a descendant. It has to open, stay open, and not take the drawer down
 * with it when the user clicks inside it.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { NewSessionDrawer } from '../src/features/sessions/NewSessionDrawer';
import { useDevices } from '../src/stores/devices';
import { useSessions } from '../src/stores/sessions';
import { strings } from '../src/strings';
import { rpc } from '../src/lib/gateway';
import { useSettings } from '../src/stores/settings';
import { claudeAgent, codexAgent, devices } from '../mock/fixtures';
import { labelled } from './choice';

vi.mock('../src/lib/gateway', () => ({
  rpc: vi.fn(async (method: string, params: Record<string, unknown>) => {
    if (method === 'device.dirs') return { path: '/Users/me', parent: null, entries: [], recent: [] };
    if (method === 'device.git') return { git: null };
    if (method === 'session.create') {
      // Only the fields the drawer navigates on; the store keeps the rest.
      return { session: { ...params, session_id: 'ses-new' } };
    }
    throw new Error(`unexpected ${method}`);
  }),
}));

const onClose = vi.fn();

beforeEach(() => {
  onClose.mockReset();
  vi.mocked(rpc).mockClear();
  useDevices.setState({ devices, loaded: true, error: null });
  useSessions.setState({ sessions: {}, loaded: true, agentFilter: null });
});

const renderDrawer = () =>
  render(
    <MemoryRouter>
      <NewSessionDrawer open onClose={onClose} />
    </MemoryRouter>,
  );

describe('NewSessionDrawer', () => {
  it('opens the device menu above the drawer and selects from it', async () => {
    renderDrawer();

    const trigger = screen.getByRole('button', { name: labelled(strings.newSession.device) });
    expect(trigger).toHaveAttribute('aria-expanded', 'false');

    await userEvent.click(trigger);

    expect(trigger).toHaveAttribute('aria-expanded', 'true');
    const menu = screen.getByRole('listbox', { name: strings.newSession.device });
    // The panel is portalled, so it is outside the drawer's own subtree.
    expect(screen.getByRole('dialog').contains(menu)).toBe(false);

    const second = devices[1]!;
    await userEvent.click(screen.getByRole('option', { name: new RegExp(second.name) }));

    // The drawer survived the click inside the portalled panel.
    expect(onClose).not.toHaveBeenCalled();
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(trigger).toHaveAttribute('aria-expanded', 'false');
    expect(screen.getByText(second.name)).toBeInTheDocument();
  });

  // The Mac's picker reads the same: the field, then the device and its state.
  it('reads the device it is on and whether it is online, and marks that row', async () => {
    renderDrawer();

    const trigger = screen.getByRole('button', { name: 'Device, mac-studio-office, online' });
    expect(trigger).toHaveAttribute('aria-haspopup', 'listbox');
    await userEvent.click(trigger);
    const rows = screen.getAllByRole('option');
    expect(rows.map((row) => row.getAttribute('aria-selected'))).toEqual(['true', 'false']);
    expect(rows[0]).toHaveTextContent('mac-studio-office');

    await userEvent.click(rows[1]!);
    expect(trigger).toHaveAccessibleName('Device, ci-runner-01, online');
  });

  it('changes nothing when the device it is on is picked again', async () => {
    renderDrawer();
    const path = screen.getByRole('textbox', { name: strings.newSession.workingDirectory });
    // The home listing fills the path in; the reader has not touched it.
    await waitFor(() => expect(path).toHaveValue('/Users/me'));
    const codex = screen.getByRole('button', { name: /Codex/ });
    await userEvent.click(codex);
    await userEvent.click(screen.getByRole('switch', { name: strings.newSession.speed }));

    const trigger = screen.getByRole('button', { name: labelled(strings.newSession.device) });
    await userEvent.click(trigger);
    await userEvent.click(screen.getByRole('option', { name: /mac-studio-office/ }));

    // No listing is asked for again, so the path stays, and so do the agent
    // and its options.
    expect(path).toHaveValue('/Users/me');
    expect(codex).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('switch', { name: strings.newSession.speed })).toHaveAttribute('aria-checked', 'true');
    expect(screen.getByRole('button', { name: new RegExp(strings.newSession.start) })).toBeEnabled();

    // Another device starts them over, from its own listing.
    await userEvent.click(trigger);
    await userEvent.click(screen.getByRole('option', { name: /ci-runner-01/ }));
    expect(screen.queryByRole('switch', { name: strings.newSession.speed })).not.toBeInTheDocument();
    expect(vi.mocked(rpc)).toHaveBeenCalledWith('device.dirs', { device_id: 'dev-ci' });
  });

  it('closes an open list alone on Escape, keeping the drawer, the choice and the focus', async () => {
    renderDrawer();
    const model = screen.getByRole('button', { name: labelled(strings.newSession.model) });
    await userEvent.click(model);
    await userEvent.click(screen.getByRole('option', { name: 'Opus 4.1' }));
    await userEvent.click(model);
    expect(screen.getByRole('listbox', { name: strings.newSession.model })).toBeInTheDocument();

    await userEvent.keyboard('{Escape}');

    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();
    expect(model).toHaveAccessibleName('Model, Opus 4.1');
    expect(model).toHaveFocus();

    // The next Escape is the drawer's.
    await userEvent.keyboard('{Escape}');
    expect(onClose).toHaveBeenCalledOnce();
  });

  it('reads it in the interface language', () => {
    useSettings.setState({ language: 'zh-Hans' });
    try {
      renderDrawer();
      expect(screen.getByRole('button', { name: '设备：mac-studio-office，在线' })).toBeInTheDocument();
    } finally {
      useSettings.setState({ language: 'en' });
    }
  });

  it('labels its fields in sentence case', () => {
    renderDrawer();

    for (const label of [
      strings.newSession.device,
      strings.newSession.agent,
      strings.newSession.workingDirectory,
      strings.newSession.git,
    ]) {
      expect(label).toBe(label.charAt(0) + label.slice(1).toLowerCase());
    }
    expect(screen.getByText(strings.newSession.workingDirectory)).toBeInTheDocument();
  });

  it('offers no first-message field', () => {
    renderDrawer();

    expect(screen.queryByRole('textbox', { name: /message/i })).not.toBeInTheDocument();
    expect(document.querySelector('textarea')).toBeNull();
  });
});

/**
 * A21 — the forms keep list pickers: Model, Effort, Permissions in that order,
 * with the speed switch after the three when the agent offers one
 * (`docs/DESIGN.md` § "The composer", "The model card").
 */
describe('NewSessionDrawer options', () => {
  const labels = () => [...document.querySelectorAll('.label')].map((el) => el.textContent);

  it('lists Model, Effort and Permissions in that order', () => {
    renderDrawer();

    const order = labels();
    const model = order.indexOf(strings.newSession.model);
    expect(model).toBeGreaterThan(order.indexOf(strings.newSession.agent));
    expect(order.indexOf(strings.newSession.effort)).toBe(model + 1);
    expect(order.indexOf(strings.newSession.permissions)).toBe(model + 2);
    expect(order.indexOf(strings.newSession.workingDirectory)).toBeGreaterThan(model + 2);
  });

  it("starts at the agent's own defaults", () => {
    renderDrawer();

    expect(screen.getByRole('button', { name: 'Model, Sonnet 4.5' })).toHaveTextContent('Sonnet 4.5');
    expect(screen.getByRole('button', { name: 'Permissions, Auto-accept edits' })).toHaveTextContent(
      'Auto-accept edits',
    );
  });

  it('offers no speed switch for an agent that lists no tiers', () => {
    renderDrawer();

    expect(claudeAgent.speeds).toBeUndefined();
    expect(screen.queryByRole('switch', { name: strings.newSession.speed })).not.toBeInTheDocument();
  });

  it('puts the speed switch after the three lists for Codex, and sends the tier', async () => {
    renderDrawer();
    await userEvent.click(screen.getByRole('button', { name: /Codex/ }));

    const order = labels();
    expect(order.indexOf(strings.newSession.speed)).toBe(
      order.indexOf(strings.newSession.permissions) + 1,
    );

    const speed = screen.getByRole('switch', { name: strings.newSession.speed });
    expect(speed).toHaveAttribute('aria-checked', 'false');
    await userEvent.click(speed);
    await userEvent.click(screen.getByRole('button', { name: new RegExp(strings.newSession.start) }));

    expect(vi.mocked(rpc)).toHaveBeenCalledWith(
      'session.create',
      expect.objectContaining({
        agent: 'codex',
        model: codexAgent.default_model,
        effort: codexAgent.default_effort,
        permission_mode: codexAgent.default_permission_mode,
        speed: 'priority',
      }),
    );
  });

  it('omits the tier when the switch is off, because null is the standard speed', async () => {
    renderDrawer();
    await userEvent.click(screen.getByRole('button', { name: /Codex/ }));
    await userEvent.click(screen.getByRole('button', { name: new RegExp(strings.newSession.start) }));

    const call = vi.mocked(rpc).mock.calls.find(([method]) => method === 'session.create');
    expect(call?.[1]).not.toHaveProperty('speed');
  });
});

/**
 * The working directory at 390 px once showed its path cut off at the end, and its "checking…"
 * over the path. The status now takes its own room in the field, beside the path, and the path keeps
 * its end in view while it is not being edited. jsdom lays nothing out, so the room is read from the
 * stylesheet and the scroll from what the field is told.
 */
describe('NewSessionDrawer working directory', () => {
  const css = readFileSync(join(process.cwd(), 'src', 'features', 'sessions', 'sessions.css'), 'utf8').replace(
    /\/\*[\s\S]*?\*\//g,
    '',
  );
  const rule = (selector: string): string => {
    const at = css.search(new RegExp(`(^|})\\s*${selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\s*\\{`));
    expect(at, `${selector} has no rule`).toBeGreaterThan(-1);
    return css.slice(at, css.indexOf('}', css.indexOf('{', at)));
  };

  const scrollWidth = 480;
  let scrolled: MockInstance<(value: number) => void>;

  beforeEach(() => {
    vi.spyOn(Element.prototype, 'scrollWidth', 'get').mockReturnValue(scrollWidth);
    scrolled = vi.spyOn(Element.prototype, 'scrollLeft', 'set');
  });

  afterEach(() => vi.restoreAllMocks());

  /** How many times the path was scrolled to its end. */
  const toEnd = (path: HTMLElement) =>
    scrolled.mock.calls.filter((call, index) => scrolled.mock.contexts[index] === path && call[0] === scrollWidth)
      .length;

  it('draws the path and whether it exists in one field, the status beside the path and not over it', async () => {
    renderDrawer();
    const path = screen.getByRole('textbox', { name: strings.newSession.workingDirectory });
    await waitFor(() => expect(path).toHaveValue('/Users/me'));

    const field = path.parentElement as HTMLElement;
    // A label, so a click on the status or the field's edge is the path's.
    expect(field.tagName).toBe('LABEL');
    expect(field).toHaveClass('field', 'dir-field');
    expect(path.nextElementSibling).toHaveClass('dir-status');
    await waitFor(() => expect(path.nextElementSibling).toHaveTextContent(strings.newSession.dirExists));

    expect(rule('.dir-status')).not.toMatch(/position/);
    expect(rule('.dir-status')).toMatch(/flex: none/);
    expect(rule('.dir-field input')).toMatch(/flex: 1/);
    expect(rule('.dir-field input')).toMatch(/min-width: 0/);
    expect(rule('.field.dir-field')).toMatch(/display: flex/);
    // The field shows the path's focus.
    expect(rule('.dir-field:focus-within')).toMatch(/border-color: var\(--ink\)/);
  });

  it('puts the status under the path, giving the path the whole width, where the field is too narrow for both', () => {
    const field = rule('.field.dir-field');
    expect(field).toMatch(/container: dir-field \/ inline-size/);
    expect(field).toMatch(/flex-wrap: wrap/);
    // A floor, not a height, so a second line makes the field taller; one line is the height it was.
    expect(field).toMatch(/min-height: 46px/);
    expect(field).toMatch(/height: auto/);
    expect(rule('.dir-field input')).toMatch(/flex: 1 1 0/);
    // The query's em is the field's own type, so it is met only with large text.
    const query = css.slice(css.indexOf('@container dir-field'));
    expect(query).toMatch(/^@container dir-field \(max-width: 17em\) \{\s*\.dir-status \{[^}]*flex-basis: 100%;/);
    expect(query.slice(0, query.indexOf('}'))).toMatch(/text-align: right/);
  });

  it('keeps the end of the path in view while it is not being edited', async () => {
    renderDrawer();
    const path = screen.getByRole('textbox', { name: strings.newSession.workingDirectory });
    await waitFor(() => expect(path).toHaveValue('/Users/me'));
    // Filled in from the device's listing.
    expect(toEnd(path)).toBeGreaterThan(0);

    // Being edited, the caret decides what shows.
    await userEvent.click(path);
    scrolled.mockClear();
    await userEvent.type(path, '/dev');
    expect(toEnd(path)).toBe(0);

    // Left, its end comes back into view.
    await userEvent.tab();
    expect(path).not.toHaveFocus();
    expect(toEnd(path)).toBeGreaterThan(0);

    // Filled in from a recent path or the browser while it is not focused.
    scrolled.mockClear();
    fireEvent.change(path, { target: { value: '/Users/me/dev/remote-control' } });
    expect(toEnd(path)).toBeGreaterThan(0);
  });
});
