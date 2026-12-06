// 負例: introspection を閉じず、深さと重さの上限が無く、まとめての問い合わせの件数を既定に頼る。
import { createSchema, createYoga } from 'graphql-yoga';

import { resolvers, typeDefs } from './schema';

export const yoga = createYoga({
  schema: createSchema({ typeDefs, resolvers }),
  batching: true,
});
