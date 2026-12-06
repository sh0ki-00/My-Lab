import { db } from '@/lib/db'

// 負例: 書き込みの口で、呼んだ人を確かめない
export async function POST(request: Request) {
  const body: unknown = await request.json()
  return Response.json(await db.post.create({ data: body }))
}
