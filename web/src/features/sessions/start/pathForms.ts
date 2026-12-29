/**
 * A path and its shorter forms, the longest first: "~/dev/orbit/web",
 * "~/dev/…/web", "~/…/web". Whole folders give way, from the one above the last
 * upwards, so every form still says where the path begins and what it ends in.
 */
export function pathForms(path: string): string[] {
  const parts = path.replace(/(.)\/+$/, '$1').split('/');
  const last = parts.length - 1;
  const forms = [parts.join('/')];
  for (let kept = last - 1; kept > 0; kept -= 1) {
    forms.push([...parts.slice(0, kept), '…', parts[last]].join('/'));
  }
  return forms;
}
