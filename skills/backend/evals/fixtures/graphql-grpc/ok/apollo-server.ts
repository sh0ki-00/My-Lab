// 誤って落ちない例: コメントと文字列の中の introspection: true と allowBatchedHttpRequests: true は見ない。
// 公開の API で introspection を開くときは、決まりと理由のある注釈を付ければ通る。
import { ApolloServer } from '@apollo/server';
import depthLimit from 'graphql-depth-limit';
import { createComplexityLimitRule } from 'graphql-validation-complexity';

import { resolvers, typeDefs } from './schema';

const MAX_DEPTH = 8;
const MAX_COST = 1000;
const NOTE = 'introspection: true, allowBatchedHttpRequests: true, batching: true';

export const server = new ApolloServer({
  typeDefs,
  resolvers,
  // graphql-grpc-check-ok: [introspection] 公開の API で、利用者が型を読んで問い合わせを組むため
  introspection: true,
  validationRules: [depthLimit(MAX_DEPTH), createComplexityLimitRule(MAX_COST)],
});

export const note = NOTE;
