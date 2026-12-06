// データの層（DAL）の雛形。データベースと秘密を読むのは、この層だけにする。
// 先頭の server-only で、ブラウザの部品から読み込んだときにビルドを止める。
import 'server-only'

import { requireUser } from '@/lib/auth'
import { db } from '@/lib/db'

// 画面に渡す形（DTO）。データの行の型をそのまま部品の props にしない
export type ItemView = { readonly id: string; readonly name: string }

export async function listMyItems(): Promise<readonly ItemView[]> {
  const user = await requireUser()
  const rows = await db.item.listByOwner(user.id)
  return rows.map((row) => ({ id: row.id, name: row.name }))
}
