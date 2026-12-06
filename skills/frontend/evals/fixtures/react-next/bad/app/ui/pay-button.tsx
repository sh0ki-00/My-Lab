'use client'

import { PrismaClient } from '@prisma/client'

import { listPosts } from '@/lib/db'

// 負例: ブラウザの部品で、秘密の変数とデータベースの部品を読む
export function PayButton() {
  const client = new PrismaClient()
  return <button data-key={process.env.STRIPE_SECRET_KEY}>{String(client)}{String(listPosts)}</button>
}
