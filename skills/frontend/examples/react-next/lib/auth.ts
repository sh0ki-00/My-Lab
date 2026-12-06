import 'server-only'

import { cookies } from 'next/headers'

export type SessionUser = { readonly id: string; readonly name: string }

const SESSION_COOKIE = 'session'

export async function currentUser(): Promise<SessionUser | null> {
  const store = await cookies()
  const token = store.get(SESSION_COOKIE)?.value
  return token === undefined ? null : verifySessionToken(token)
}

export async function requireUser(): Promise<SessionUser> {
  const user = await currentUser()
  if (user === null) {
    throw new Error('Unauthorized')
  }
  return user
}

// 見本は署名を確かめる部品を持たないので、どの token も通さない（閉じた側に倒す）。
// 本物では、認証の部品（Auth.js など）の session を読む関数に替える。
function verifySessionToken(_token: string): SessionUser | null {
  return null
}
