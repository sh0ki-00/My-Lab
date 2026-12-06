import { listMyPosts } from '@/lib/dal'

import { deletePost } from './actions'
import { NewPostForm } from './new-post-form'
import { PostBody } from './post-body'

export default async function PostsPage() {
  const posts = await listMyPosts()
  return (
    <main>
      <h1>自分の投稿</h1>
      <NewPostForm />
      <ul>
        {posts.map((post) => (
          <li key={post.id}>
            <h2>{post.title}</h2>
            <PostBody html={post.bodyHtml} />
            <form action={deletePost.bind(null, post.id)}>
              <button type="submit">消す</button>
            </form>
          </li>
        ))}
      </ul>
    </main>
  )
}
