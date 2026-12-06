// 雛形: Next.js の Route Handler で、Cookie の属性と、受け取るファイルの種類と大きさを決める。
// 決まりは skills/security/references/web-hardening.md にある。<> の所を、プロジェクトの値に替える。
import { cookies } from 'next/headers';

const MAX_UPLOAD_BYTES = 5242880;
const FORM_OVERHEAD_BYTES = 65536; // 欄の名前と区切りの分の余り
const MAX_REQUEST_BYTES = MAX_UPLOAD_BYTES + FORM_OVERHEAD_BYTES;
const ALLOWED_TYPES = new Map([
  ['image/png', [0x89, 0x50, 0x4e, 0x47]],
  ['image/jpeg', [0xff, 0xd8, 0xff]],
]);
const SESSION_COOKIE = { secure: true, httpOnly: true, sameSite: 'strict' as const, path: '/' };

export async function startSession(sessionId: string): Promise<void> {
  (await cookies()).set('__Host-sid', sessionId, SESSION_COOKIE);
}

function hasHead(bytes: Uint8Array, head: number[]): boolean {
  return head.every((byte, index) => bytes[index] === byte);
}

export async function POST(request: Request): Promise<Response> {
  // formData() は本文を全部読むので、その前に Content-Length で断る。
  // 長さの無い要求（chunked）は、配信の層かプロキシの本文の上限で止める。
  const length = Number(request.headers.get('content-length') ?? Number.NaN);
  if (!Number.isInteger(length) || length > MAX_REQUEST_BYTES) {
    return new Response(null, { status: 413 });
  }
  const form = await request.formData();
  const file = form.get('<欄の名前>');
  if (!(file instanceof File) || file.size > MAX_UPLOAD_BYTES) {
    return new Response(null, { status: 413 });
  }
  const head = ALLOWED_TYPES.get(file.type);
  const bytes = new Uint8Array(await file.arrayBuffer());
  if (!head || !hasHead(bytes, head)) {
    return new Response(null, { status: 415 });
  }
  return new Response(null, { status: 201 });
}
