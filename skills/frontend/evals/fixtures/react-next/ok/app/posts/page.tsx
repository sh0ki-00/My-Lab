import DOMPurify from 'isomorphic-dompurify'

// 'use client' と process.env.SECRET と dangerouslySetInnerHTML は、このコメントの中では語にすぎない
const NOTE = "dangerouslySetInnerHTML={{ __html: raw }} と process.env.SECRET は文字列の中"

export default function Page({ html, product }: { readonly html: string; readonly product: object }) {
  return (
    <section title={NOTE}>
      <div dangerouslySetInnerHTML={{ __html: DOMPurify.sanitize(html) }} />
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{
          __html: JSON.stringify(product).replace(/</g, '\\u003c'),
        }}
      />
    </section>
  )
}
