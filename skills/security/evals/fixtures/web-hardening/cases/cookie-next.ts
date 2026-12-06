// 期待: FAIL Cookie
// 負例: Next.js の Route Handler で、Cookie に HttpOnly と SameSite が無い。
import { cookies } from 'next/headers';

export async function POST(): Promise<Response> {
  (await cookies()).set('sid', crypto.randomUUID(), { secure: true });
  return new Response(null, { status: 204 });
}
