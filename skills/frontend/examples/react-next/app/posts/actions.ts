'use server'

import { revalidatePath } from 'next/cache'
import { z } from 'zod'

import { requireUser } from '@/lib/auth'
import { db } from '@/lib/db'

const TITLE_MAX_CHARS = 80
const BODY_MAX_CHARS = 2000

const NewPost = z.object({
  title: z.string().trim().min(1).max(TITLE_MAX_CHARS),
  body: z.string().max(BODY_MAX_CHARS),
})
const PostId = z.string().uuid()

export type ActionResult = { readonly ok: true } | { readonly ok: false; readonly message: string }

export async function createPost(_previous: ActionResult, formData: FormData): Promise<ActionResult> {
  const user = await requireUser()
  const parsed = NewPost.safeParse({ title: formData.get('title'), body: formData.get('body') })
  if (!parsed.success) {
    return { ok: false, message: '題は 1〜80 字、本文は 2000 字までで書いてください' }
  }
  await db.post.create({ ...parsed.data, authorId: user.id })
  revalidatePath('/posts')
  return { ok: true }
}

export async function deletePost(postId: string): Promise<void> {
  const user = await requireUser()
  const id = PostId.parse(postId)
  // 他人の投稿と無い投稿は、どちらも黙って何もしない。存在を教えない
  const isDeleted = await db.post.deleteOwned(id, user.id)
  if (isDeleted) {
    revalidatePath('/posts')
  }
}
