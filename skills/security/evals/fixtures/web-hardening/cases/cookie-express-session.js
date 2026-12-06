// 期待: FAIL Cookie
// 負例: express-session の Cookie に Secure と SameSite が無い。
const session = require('express-session');

const ONE_HOUR_MS = 3600000;
const sessionMiddleware = session({
  secret: process.env.SESSION_SECRET,
  resave: false,
  saveUninitialized: false,
  cookie: { maxAge: ONE_HOUR_MS },
});
module.exports = { sessionMiddleware };
