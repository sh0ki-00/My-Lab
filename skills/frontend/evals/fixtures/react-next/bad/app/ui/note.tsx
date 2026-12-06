// 負例: 消毒しないまま HTML を入れる
export function Note({ html }: { readonly html: string }) {
  return <div dangerouslySetInnerHTML={{ __html: html }} />
}
