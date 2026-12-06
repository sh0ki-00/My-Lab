import DOMPurify from 'isomorphic-dompurify'

// 本文は利用者が書いた HTML。同じ式で消毒してから入れる
export function PostBody({ html }: { readonly html: string }) {
  return <div dangerouslySetInnerHTML={{ __html: DOMPurify.sanitize(html) }} />
}
