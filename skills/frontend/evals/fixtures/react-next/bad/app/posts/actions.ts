'use server'

import { auth } from '@/lib/auth'
import { db } from '@/lib/db'

// 負例: 認可も検証も無く、データの行をそのまま返す
export async function createPost(formData: FormData) {
  return db.post.create({ data: { title: String(formData.get('title')) } })
}

// 負例: データに触ったあとで認可を確かめる
export async function deletePost(postId: string) {
  await db.post.delete({ where: { id: postId } })
  await auth()
}
