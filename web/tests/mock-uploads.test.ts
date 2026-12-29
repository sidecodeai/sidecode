/** A78: the mock computers take a file the way a real one does. */
import { describe, expect, it } from 'vitest';
import { Uploads, type Piece } from '../mock/uploads';

const ID = 'a'.repeat(32);
const data = (text: string): string => Buffer.from(text).toString('base64');
const piece = (over: Partial<Piece>): Piece => ({
  device_id: 'dev-mac',
  upload_id: ID,
  offset: 0,
  size: 5,
  data: data('he'),
  ...over,
});
const named = [{ name: 'a.txt', mime: 'text/plain', upload_id: ID }];

describe('a file in pieces', () => {
  it('grows by the piece that begins where it ends, and says how much is there to any other', () => {
    const uploads = new Uploads();
    expect(uploads.take(piece({}))).toEqual({ received: 2 });
    expect(uploads.take(piece({}))).toEqual({ received: 2 });
    expect(uploads.take(piece({ data: '' }))).toEqual({ received: 2 });
    expect(uploads.claim('dev-mac', named)).toBeNull();
    expect(uploads.take(piece({ offset: 2, data: data('llo') }))).toEqual({ received: 5 });
    expect(uploads.claim('dev-ci', named)).toBeNull();
    expect(uploads.claim('dev-mac', named)).toEqual([{ name: 'a.txt', mime: 'text/plain', size: 5 }]);
    expect(uploads.claim('dev-mac', named)).toBeNull();
  });

  it('is gone once it is cancelled', () => {
    const uploads = new Uploads();
    uploads.take(piece({ size: 2 }));
    uploads.cancel(piece({}));
    expect(uploads.claim('dev-mac', named)).toBeNull();
  });

  it('is refused where it is none', () => {
    const uploads = new Uploads();
    uploads.take(piece({}));
    expect(uploads.take(piece({ size: 6 }))).toMatchObject({ error: { code: 'conflict' } });
    expect(uploads.take(piece({ offset: 4 }))).toMatchObject({ error: { code: 'bad_request' } });
    expect(uploads.take(piece({ upload_id: 'film' }))).toMatchObject({ error: { code: 'bad_request' } });
  });
});

describe('the files of a message', () => {
  it('are told by name, type and size, and not by what is in them', () => {
    const sent = [{ name: 'a.png', mime: 'image/png', data_base64: data('hello') }];
    expect(new Uploads().claim('dev-mac', sent)).toEqual([{ name: 'a.png', mime: 'image/png', size: 5 }]);
    expect(new Uploads().claim('dev-mac', undefined)).toEqual([]);
  });
});
