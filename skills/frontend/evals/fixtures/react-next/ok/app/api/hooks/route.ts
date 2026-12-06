import { verifySignature } from '@/lib/payments'

export async function GET(): Promise<Response> {
  return Response.json({ ok: true })
}

// react-next-check-ok: 外の決済の通知を受ける公開の口。署名は verifySignature で確かめる
export async function POST(request: Request): Promise<Response> {
  const isValid = await verifySignature(request)
  return new Response(null, { status: isValid ? 204 : 400 })
}
