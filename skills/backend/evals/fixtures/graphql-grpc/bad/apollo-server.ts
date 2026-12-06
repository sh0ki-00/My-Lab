// 負例: introspection を本番でも開き、深さと重さの上限が無く、まとめての問い合わせを件数の上限なしで受ける。
import { ApolloServer } from '@apollo/server';

import { resolvers, typeDefs } from './schema';

export const server = new ApolloServer({
  typeDefs,
  resolvers,
  introspection: true,
  allowBatchedHttpRequests: true,
});
