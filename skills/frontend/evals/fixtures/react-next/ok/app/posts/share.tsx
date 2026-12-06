'use client'

import type { PostRow } from '@/lib/db'

import { signOut } from './actions'

export function Share({ post }: { readonly post: Pick<PostRow, 'id'> }) {
  const mode = process.env.NODE_ENV
  return (
    <form action={signOut}>
      <a href={`${process.env.NEXT_PUBLIC_SITE_URL}/posts/${post.id}`}>{mode}</a>
    </form>
  )
}
