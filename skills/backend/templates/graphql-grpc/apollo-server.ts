// GraphQL のサーバー（Apollo Server 4）の雛形。introspection は本番で閉じ、深さと重さの上限を入れ、まとめての問い合わせは受けない。
// 上限の値は、計画の問い合わせの表で決めた数にそろえる。決まりは skills/backend/references/graphql-grpc.md にある。
import { readFileSync } from 'node:fs';

import { ApolloServer } from '@apollo/server';
import { ApolloArmor } from '@escape.tech/graphql-armor';

import { resolvers } from './resolvers';

const MAX_DEPTH = 8;
const MAX_COST = 3000;
const MAX_ALIASES = 15;
const IS_PRODUCTION = process.env.NODE_ENV === 'production';

const typeDefs = readFileSync(new URL('./schema.graphql', import.meta.url), 'utf8');

// GraphQL Armor が、深さ・費用・別名の数の上限を、検証の規則として足す
const armor = new ApolloArmor({
  maxDepth: { n: MAX_DEPTH },
  costLimit: { maxCost: MAX_COST },
  maxAliases: { n: MAX_ALIASES },
});

export const server = new ApolloServer({
  typeDefs,
  resolvers,
  ...armor.protect(),
  introspection: !IS_PRODUCTION,
  hideSchemaDetailsFromClientErrors: IS_PRODUCTION,
  includeStacktraceInErrorResponses: !IS_PRODUCTION,
  allowBatchedHttpRequests: false,
});
