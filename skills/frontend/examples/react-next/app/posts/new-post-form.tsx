'use client'

import { useActionState } from 'react'

import { createPost, type ActionResult } from './actions'

const INITIAL_RESULT: ActionResult = { ok: true }

export function NewPostForm() {
  const [result, formAction, isPending] = useActionState(createPost, INITIAL_RESULT)
  return (
    <form action={formAction}>
      <label>
        題 <input name="title" required />
      </label>
      <label>
        本文 <textarea name="body" />
      </label>
      <button type="submit" disabled={isPending}>
        投稿する
      </button>
      {result.ok ? null : <p role="alert">{result.message}</p>}
      <p>問い合わせ先: {process.env.NEXT_PUBLIC_SUPPORT_EMAIL}</p>
    </form>
  )
}
