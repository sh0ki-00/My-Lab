'use server'

import { z } from 'zod'

import { requireUser } from '@/lib/auth'
import { db } from '@/lib/db'
import { removePost } from '@/lib/posts'

const Title = z.string().min(1)

// 書き出さない手伝いの関数は、アクションではない
async function countRows(): Promise<number> {
  return db.post.count()
}

export async function renamePost(postId: string, title: string): Promise<{ ok: boolean }> {
  const user = await requireUser()
  const checked = z.object({ postId: z.string().uuid(), title: Title }).safeParse({ postId, title })
  if (!checked.success) {
    return { ok: false }
  }
  await db.post.updateMany({ where: { id: checked.data.postId, authorId: user.id }, data: { title: checked.data.title } })
  await countRows()
  return { ok: true }
}

export async function signOut(): Promise<void> {
  await requireUser()
}

// react-next-check-ok: 認可と検証は lib/posts.ts の removePost の中で行う（データの層に任せる書き方）
export async function removePostAction(postId: string): Promise<void> {
  await removePost(postId)
}
