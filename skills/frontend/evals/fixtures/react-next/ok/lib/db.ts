import 'server-only'

import { Pool } from 'pg'

export type PostRow = { readonly id: string; readonly title: string }

export const db = new Pool({ connectionString: process.env.DATABASE_URL })
