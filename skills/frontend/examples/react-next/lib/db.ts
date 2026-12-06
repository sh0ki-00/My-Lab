import 'server-only'

export type PostRow = {
  readonly id: string
  readonly title: string
  readonly body: string
  readonly authorId: string
  readonly createdAt: Date
}

export type NewPostRow = Pick<PostRow, 'title' | 'body' | 'authorId'>

// 見本は依存を入れないので、データベースの代わりに配列に置く。本物では、この db だけをデータベースの部品に替える
const rows: PostRow[] = []

export const db = {
  post: {
    async create(input: NewPostRow): Promise<void> {
      rows.push({ ...input, id: crypto.randomUUID(), createdAt: new Date() })
    },
    async listByAuthor(authorId: string): Promise<readonly PostRow[]> {
      return rows.filter((row) => row.authorId === authorId)
    },
    async deleteOwned(id: string, authorId: string): Promise<boolean> {
      const index = rows.findIndex((row) => row.id === id && row.authorId === authorId)
      if (index < 0) {
        return false
      }
      rows.splice(index, 1)
      return true
    },
  },
}
