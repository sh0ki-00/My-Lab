// 完成例: 注文の API の GraphQL のサーバー（GraphQL Yoga）。
// 本番では introspection と GraphiQL を閉じ、深さ・費用・別名の数に上限を入れ、まとめての問い合わせは 5 件までにする。
// 値の出どころは examples/graphql-grpc/graphql-grpc-example.md の 2 節にある。
import { createServer } from 'node:http';
import { readFileSync } from 'node:fs';

import { EnvelopArmorPlugin } from '@escape.tech/graphql-armor';
import { useDisableIntrospection } from '@graphql-yoga/plugin-disable-introspection';
import { createSchema, createYoga } from 'graphql-yoga';

import { resolvers } from './resolvers';

const MAX_DEPTH = 8;
const MAX_COST = 3000;
const MAX_ALIASES = 15;
const MAX_BATCH_OPERATIONS = 5;
const PORT = 4000;
const IS_PRODUCTION = process.env.NODE_ENV === 'production';

const schema = createSchema({
  typeDefs: readFileSync(new URL('./schema.graphql', import.meta.url), 'utf8'),
  resolvers,
});

export const yoga = createYoga({
  schema,
  graphiql: !IS_PRODUCTION,
  maskedErrors: true,
  batching: { limit: MAX_BATCH_OPERATIONS },
  plugins: [
    EnvelopArmorPlugin({
      maxDepth: { n: MAX_DEPTH },
      costLimit: { maxCost: MAX_COST },
      maxAliases: { n: MAX_ALIASES },
    }),
    useDisableIntrospection({ isDisabled: () => IS_PRODUCTION }),
  ],
});

createServer(yoga).listen(PORT);
