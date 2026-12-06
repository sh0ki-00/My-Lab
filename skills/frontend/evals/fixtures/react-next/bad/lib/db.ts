import { Pool } from 'pg'

// 負例: データベースの接続を作るのに、server-only が無い
export const db = new Pool({ connectionString: process.env.DATABASE_URL })
export const listPosts = () => db.query('select id, title from posts')
