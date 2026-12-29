/** A request for approval, as little of one as a device sends, for the tests of what is read out of it. */
import type { ApprovalEvent } from '../src/protocol/types';

export const asksFor = (fields: Partial<ApprovalEvent>): ApprovalEvent => ({
  seq: 1,
  ts: 1,
  kind: 'approval',
  block_id: 'b',
  request_id: 'r',
  tool: 'Bash',
  title: '',
  options: [],
  status: 'pending',
  ...fields,
});
