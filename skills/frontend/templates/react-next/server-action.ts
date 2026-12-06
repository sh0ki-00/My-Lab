'use server'
// Server Action の雛形。名前（renameItem、items、db.item など）を、作る機能の名前に書き換えて使う。
// 本体は、認可 → 検証 → 持ち主の条件でデータ → 画面に要る値だけを返す、の順に書く。
// 決まりは skills/frontend/references/react-next.md の 2 節と 3 節にある。

import { revalidatePath } from 'next/cache'
import { z } from 'zod'

import { requireUser } from '@/lib/auth'
import { db } from '@/lib/db'

// 上限は画面仕様の値にそろえる
const NAME_MAX_CHARS = 80

const RenameItemInput = z.object({
  itemId: z.string().uuid(),
  name: z.string().trim().min(1).max(NAME_MAX_CHARS),
})

export type RenameItemResult = { readonly ok: true } | { readonly ok: false; readonly message: string }

export async function renameItem(_previous: RenameItemResult, formData: FormData): Promise<RenameItemResult> {
  // 1. 認可: 呼んだ人を session から決める。ページでの確かめは、このアクションには及ばない
  const user = await requireUser()

  // 2. 検証: FormData は外から来た値なので、形を確かめてから使う
  const parsed = RenameItemInput.safeParse({ itemId: formData.get('itemId'), name: formData.get('name') })
  if (!parsed.success) {
    return { ok: false, message: '名前は 1〜80 字で入力してください' }
  }

  // 3. 持ち主の条件で書く: 形の正しい ID でも、他人の行を指せる
  const isRenamed = await db.item.renameOwned(parsed.data.itemId, user.id, parsed.data.name)
  if (!isRenamed) {
    return { ok: false, message: '項目が見つかりません。一覧を読み込み直してください' }
  }
  revalidatePath('/items')

  // 4. 返り値: データの行を返さず、画面に要る値だけを返す
  return { ok: true }
}
