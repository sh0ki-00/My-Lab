import 'server-only'

import { currentUser } from './auth'
import { db } from './db'

// 画面に渡す形（DTO）。authorId と createdAt は画面で使わないので写さない
export type PostView = { readonly id: string; readonly title: string; readonly bodyHtml: string }

export async function listMyPosts(): Promise<readonly PostView[]> {
  const user = await currentUser()
  if (user === null) {
    return []
  }
  const rows = await db.post.listByAuthor(user.id)
  return rows.map((row) => ({ id: row.id, title: row.title, bodyHtml: row.body }))
}
