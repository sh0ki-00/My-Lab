// 期待: FAIL ヘッダー
// 負例: helmet で CSP と HSTS を切っている。
const express = require('express');
const helmet = require('helmet');

const app = express();
app.use(helmet({ contentSecurityPolicy: false, strictTransportSecurity: false }));
module.exports = { app };
