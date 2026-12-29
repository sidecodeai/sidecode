import { strings } from '../strings';

/**
 * The name of a choice a device offers, in the interface's language: an approval
 * button, a permission mode, an effort, a speed. The device writes those itself,
 * always the same ones in English, and they are the table's keys, beside the few
 * an agent has for its own buttons (Grok's Yes and No). What else it passes on —
 * a model's name, an option in an agent's own words — is not in the table and is
 * drawn as it was sent. This is for the eye alone: what goes back to the device is
 * the choice's id.
 */
export function optionLabel(label: string): string {
  const table = strings.labels.option;
  return (Object.hasOwn(table, label) ? table[label] : undefined) ?? label;
}

/**
 * The name of the model an agent runs where nobody chooses: the device's own word,
 * with the model it stands for behind it where the device knows that, "Default (Opus
 * 5.6)". The word is in the interface's language, the model as its maker names it.
 */
export function defaultModelLabel(label: string): string {
  const model = label.indexOf(' (');
  return model < 0 ? optionLabel(label) : optionLabel(label.slice(0, model)) + label.slice(model);
}
